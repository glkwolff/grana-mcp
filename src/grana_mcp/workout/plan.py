"""Weekly workout plan per person: a template of weekdays, exercises, sets and rep range.

Agreed in the chat, like the kitchen's menu. Days without exercises are rest days. An
exercise may point at the catalog (``key``); then the validator can check it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from grana_mcp.kitchen.store import person_id
from grana_mcp.privacy.redact import sanitize_text
from grana_mcp.store.db import now_utc
from grana_mcp.workout import catalog
from grana_mcp.workout.store import WorkoutError

DAYS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MAX_EXERCISES = 12
MAX_SETS = 12
MAX_REPS = 100


@dataclass(frozen=True, slots=True)
class Exercise:
    name: str
    sets: int
    reps_min: int | None
    reps_max: int | None
    note: str | None
    key: str | None  # catalog key, when the exercise is in the catalog
    superset: str | None

    @property
    def analysis(self) -> str | None:
        item = catalog.exercises().get(self.key or "")
        return item.get("analysis") if item else None


@dataclass(frozen=True, slots=True)
class Day:
    weekday: int
    name: str | None
    exercises: list[Exercise]


def _int(value: Any, what: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise WorkoutError(f"{what}: número de {lo} a {hi}")
    try:
        n = int(value)
    except ValueError:
        raise WorkoutError(f"{what}: número de {lo} a {hi}") from None
    if not lo <= n <= hi or n != float(value):
        raise WorkoutError(f"{what}: número de {lo} a {hi}")
    return n


def _exercise(raw: Any) -> Exercise:
    if not isinstance(raw, dict):
        raise WorkoutError("cada exercício é um objeto {key, exercise, sets, reps_min, reps_max}")
    key = str(raw["key"]).strip().lower() if raw.get("key") else None
    item = catalog.exercises().get(key) if key else None
    if key and not item:
        raise WorkoutError(f"'{sanitize_text(key, 40)}' não está no catálogo (exercise_catalog)")
    name = sanitize_text(str(raw.get("exercise") or ""), 60) or (item["name"] if item else None)
    if not name:
        raise WorkoutError("cada exercício precisa de um nome (exercise) ou de uma key do catálogo")
    if not item:  # a free name that matches the catalog still gets checked
        found = catalog.find(name)
        key = found["key"] if found else None
    sets = _int(raw.get("sets"), f"sets de '{name}'", 1, MAX_SETS)
    lo, hi = raw.get("reps_min"), raw.get("reps_max")
    reps_min = reps_max = None
    if lo is not None or hi is not None:
        reps_min = _int(lo if lo is not None else hi, f"reps de '{name}'", 1, MAX_REPS)
        reps_max = _int(hi if hi is not None else lo, f"reps de '{name}'", 1, MAX_REPS)
        if reps_min > reps_max:
            raise WorkoutError(f"reps de '{name}': reps_min não pode passar de reps_max")
    note = sanitize_text(str(raw["note"]), 140) if raw.get("note") else None
    superset = sanitize_text(str(raw["superset"]), 8) if raw.get("superset") else None
    return Exercise(name, sets, reps_min, reps_max, note, key, superset)


def parse(days: Any) -> list[Day]:
    """Validate a plan as sent by the chat (the shape set_workout_plan documents)."""
    if not isinstance(days, list) or len(days) > 7:
        raise WorkoutError("days: lista com até 7 dias da semana")
    out: list[Day] = []
    seen: set[int] = set()
    for d in days:
        if not isinstance(d, dict):
            raise WorkoutError("cada dia é um objeto {weekday, name, exercises}")
        weekday = _int(d.get("weekday"), "weekday (0 = segunda a 6 = domingo)", 0, 6)
        if weekday in seen:
            raise WorkoutError(f"dia repetido: {DAYS[weekday]}")
        seen.add(weekday)
        exercises = d.get("exercises")
        if not isinstance(exercises, list) or not 1 <= len(exercises) <= MAX_EXERCISES:
            raise WorkoutError(f"{DAYS[weekday]}: de 1 a {MAX_EXERCISES} exercícios")
        name = sanitize_text(str(d["name"]), 40) if d.get("name") else None
        out.append(Day(weekday, name, [_exercise(e) for e in exercises]))
    return sorted(out, key=lambda d: d.weekday)


def save(conn: sqlite3.Connection, pid: str, days: list[Day], by: str | None) -> str:
    """Replace the person's whole plan; an empty list removes it."""
    now = now_utc()
    rows = [
        (
            pid,
            d.weekday,
            d.name,
            pos,
            e.name,
            e.analysis,
            e.sets,
            e.reps_min,
            e.reps_max,
            e.note,
            e.key,
            e.superset,
            now,
            by,
        )
        for d in days
        for pos, e in enumerate(d.exercises)
    ]
    conn.execute("DELETE FROM workout_plan WHERE person_id = ?", (pid,))
    conn.executemany(
        "INSERT INTO workout_plan (person_id, weekday, day_name, position, exercise, analysis, "
        "sets, reps_min, reps_max, note, catalog_key, superset, updated_at, updated_by) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    if not rows:
        return f"Plano de treino de {pid} apagado."
    return f"Plano de treino de {pid} salvo: {len(days)} dia(s), {len(rows)} exercício(s)."


def set_plan(conn: sqlite3.Connection, person: str, days: Any, by: str | None) -> str:
    return save(conn, person_id(conn, person), parse(days), by)


def _reps(lo: int | None, hi: int | None) -> str | None:
    if lo is None or hi is None:
        return None
    return str(lo) if lo == hi else f"{lo}-{hi}"


def plans(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    """person id -> planned days in week order, each with its exercises."""
    out: dict[str, list[dict[str, Any]]] = {}
    for pid, weekday, name, ex, analysis, sets, lo, hi, note, key, superset in conn.execute(
        "SELECT person_id, weekday, day_name, exercise, analysis, sets, reps_min, reps_max, "
        "note, catalog_key, superset FROM workout_plan ORDER BY person_id, weekday, position"
    ):
        days = out.setdefault(str(pid), [])
        if not days or days[-1]["weekday"] != weekday:
            days.append(
                {"weekday": int(weekday), "day": DAYS[weekday], "name": name, "exercises": []}
            )
        # The catalog decides which exercises have a video analysis, read now: a plan saved
        # before an analysis existed gets it too.
        item = catalog.exercises().get(key or "")
        days[-1]["exercises"].append(
            {
                "exercise": ex,
                "key": key,
                "sets": int(sets),
                "reps": _reps(lo, hi),
                "note": note,
                "superset": superset,
                "analysis": item.get("analysis") if item else analysis,
            }
        )
    return out
