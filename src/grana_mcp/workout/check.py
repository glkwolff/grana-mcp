"""Deterministic checks of a proposed plan against the person's training profile and the
guidelines (guidelines.toml). The model proposes; this code checks.

Errors block saving; warnings are for the model to explain to the person.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from grana_mcp.workout import catalog
from grana_mcp.workout.plan import DAYS, Day, Exercise


def _reps(e: Exercise, default: int) -> float:
    if e.reps_min is None or e.reps_max is None:
        return float(default)
    return (e.reps_min + e.reps_max) / 2


def day_minutes(day: Day, goal: str | None) -> float:
    """Estimated session time. Our assumption, numbers in guidelines.toml: every set takes
    reps x seconds_per_rep plus the rest; a superset shares one rest per round."""
    t = catalog.guidelines()["time"]
    rest = t["rest_seconds"][goal or "hipertrofia"]
    seconds = t["warmup_min"] * 60.0
    groups: dict[str, list[Exercise]] = defaultdict(list)
    for e in day.exercises:
        work = e.sets * _reps(e, t["default_reps"]) * t["seconds_per_rep"]
        seconds += work
        if e.superset:
            groups[e.superset].append(e)
        else:
            seconds += e.sets * rest
    for members in groups.values():
        seconds += max(e.sets for e in members) * rest
    return float(seconds / 60)


def group_sets(days: list[Day]) -> tuple[dict[str, float], dict[str, int]]:
    """Weekly sets per major group (fractional: 1 primary, 0.5 secondary) and on how many
    days each group was trained."""
    g = catalog.guidelines()
    w_primary, w_secondary = g["volume"]["primary"], g["volume"]["secondary"]
    sets: dict[str, float] = dict.fromkeys(catalog.groups(), 0.0)
    trained: dict[str, set[int]] = defaultdict(set)
    for d in days:
        for e in d.exercises:
            item = catalog.exercises().get(e.key or "")
            if not item:
                continue
            for group, muscles in catalog.groups().items():
                if set(item["primary"]) & set(muscles):
                    weight = w_primary
                elif set(item["secondary"]) & set(muscles):
                    weight = w_secondary
                else:
                    continue
                sets[group] += e.sets * weight
                trained[group].add(d.weekday)
    return sets, {k: len(trained[k]) for k in sets}


def _n(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def check_plan(days: list[Day], profile: dict[str, Any]) -> dict[str, Any]:
    g = catalog.guidelines()
    errors: list[str] = []
    warnings: list[str] = []
    if profile.get("missing"):
        warnings.append("perfil sem " + ", ".join(profile["missing"]) + ": confira com a pessoa")
    goal, level = profile.get("goal"), profile.get("level")
    have = catalog.available(profile["equipment"]) if profile.get("equipment") else None
    avoid = set(profile.get("avoid") or [])
    allowed_days = profile.get("days")
    minutes = profile.get("minutes")
    by_day = {}
    for d in days:
        label = DAYS[d.weekday]
        if allowed_days is not None and d.weekday not in allowed_days:
            errors.append(f"{label} não está entre os dias disponíveis da pessoa")
        for e in d.exercises:
            item = catalog.exercises().get(e.key or "")
            if not item:
                errors.append(f"'{e.name}' não está no catálogo: use uma key de exercise_catalog")
                continue
            if have is not None and not catalog.can_do(item, have):
                need = " ou ".join("+".join(o) for o in item["equipment"])
                errors.append(f"'{e.name}' precisa de {need}, que a pessoa não tem")
            if item["key"] in avoid:
                warnings.append(f"'{e.name}' está na lista de exercícios que a pessoa evita")
        est = day_minutes(d, goal)
        by_day[label] = round(est)
        if minutes and est > minutes * (1 + g["time"]["tolerance"]):
            errors.append(
                f"{label}: ~{round(est)} min estimados, acima dos {minutes} min combinados"
            )
    sets, freq = group_sets(days)
    target = g["volume"]["target"].get(goal or "", g["volume"]["min_sets"])
    for group, n in sets.items():
        name = group.replace("_", " ")
        if n < g["volume"]["min_sets"]:
            warnings.append(
                f"{name}: {_n(n)} séries/semana, abaixo do mínimo de {g['volume']['min_sets']}"
            )
        elif n < target:
            warnings.append(
                f"{name}: {_n(n)} séries/semana, abaixo do alvo de ~{target} para {goal}"
            )
        if n > 0 and freq[group] < g["frequency"]["min_per_week"]:
            warnings.append(f"{name}: treinado só {freq[group]}x por semana (diretriz: 2x ou mais)")
        if level == "iniciante" and n > g["volume"]["beginner_max_sets"]:
            warnings.append(
                f"{name}: {_n(n)} séries/semana é volume alto para iniciante "
                f"(limite de {g['volume']['beginner_max_sets']} é chute nosso)"
            )
    ok = "sem erros" if not errors else f"{len(errors)} erro(s)"
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "minutes_by_day": by_day,
        "sets_by_group": {k: round(v, 1) for k, v in sets.items()},
        "summary": f"Plano conferido: {ok}, {len(warnings)} aviso(s).",
    }
