"""Rules per exercise (workout/exercises.toml): a flag is a metric above its threshold.
Flags are advice for the person only; they never take points away.

The file is checked when it is loaded: a typo there fails loudly at the first analysis
instead of silently never flagging."""

from __future__ import annotations

import tomllib
from functools import cache
from importlib import resources
from typing import Any

VIEWS = ("lateral", "frontal", "costas")
# How to place the phone, per view (pt-BR, shown before filming and in camera errors).
VIEW_WORDS = {"lateral": "de lado", "frontal": "de frente", "costas": "de costas"}
VIEW_HINTS = {
    "lateral": "Filme de lado, com o corpo inteiro no quadro e boa luz.",
    "frontal": "Filme de frente, com o corpo inteiro no quadro e boa luz.",
    "costas": "Filme de costas, com o corpo inteiro no quadro e boa luz.",
}
_RULE_KEYS = {"key", "metric", "above", "text", "priority", "tip"}
MAX_TIPS = 3


def _check_base(key: str, ex: dict[str, Any]) -> None:
    for field in ("name", "rules_version", "view", "camera", "rules"):
        if field not in ex:
            raise ValueError(f"exercises.toml [{key}]: falta {field}")
    if ex["view"] not in VIEWS:
        raise ValueError(f"exercises.toml [{key}]: view deve ser {', '.join(VIEWS)}")
    cam = ex["camera"]
    if not 0 < cam.get("side_max", -1) < cam.get("front_min", -1):
        raise ValueError(f"exercises.toml [{key}.camera]: precisa de 0 < side_max < front_min")
    seen = set()
    for rule in ex["rules"]:
        missing = _RULE_KEYS - set(rule)
        if missing:
            raise ValueError(f"exercises.toml [{key}]: regra sem {', '.join(sorted(missing))}")
        if rule["key"] in seen:
            raise ValueError(f"exercises.toml [{key}]: regra repetida {rule['key']}")
        seen.add(rule["key"])


_VARIANT_KEYS = {"inherits", "name", "ignores"}


def _resolve(key: str, ex: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """A declared variant: its base's settings and rules, minus the rules it ignores. One
    level only, and a variant can't change thresholds (only name and ignores)."""
    extra = set(ex) - _VARIANT_KEYS
    if extra:
        raise ValueError(
            f"exercises.toml [{key}]: variante não pode ter {', '.join(sorted(extra))}"
        )
    base_key = ex["inherits"]
    base = data.get(base_key)
    if base is None:
        raise ValueError(f"exercises.toml [{key}]: inherits '{base_key}' não existe")
    if "inherits" in base:
        raise ValueError(
            f"exercises.toml [{key}]: herança de um nível só ('{base_key}' é variante)"
        )
    known = {r["key"] for r in base["rules"]}
    ignores = list(ex.get("ignores", []))
    unknown = [k for k in ignores if k not in known]
    if unknown:
        raise ValueError(
            f"exercises.toml [{key}]: ignores com regra inexistente: {', '.join(unknown)}"
        )
    return {
        **base,
        "name": ex.get("name", base["name"]),
        "base": base_key,
        "ignores": ignores,
        "rules": [r for r in base["rules"] if r["key"] not in ignores],
    }


def load(text: str) -> dict[str, dict[str, Any]]:
    """Parse and check exercises.toml; variants (``inherits``) come out resolved."""
    data = tomllib.loads(text)
    out = {}
    for key, ex in data.items():
        if "inherits" in ex:
            continue
        _check_base(key, ex)
        out[key] = {**ex, "base": key, "ignores": []}
    for key, ex in data.items():
        if "inherits" in ex:
            out[key] = _resolve(key, ex, data)
    return out


@cache
def exercises() -> dict[str, dict[str, Any]]:
    return load(resources.files("grana_mcp.workout").joinpath("exercises.toml").read_text("utf-8"))


def get(key: str) -> dict[str, Any] | None:
    return exercises().get(key)


def base_of(key: str) -> str:
    """The exercise a variant declares it inherits from (an exercise is its own base)."""
    ex = get(key)
    return str(ex["base"]) if ex else key


def variants(base: str) -> list[str]:
    """Declared variants of ``base``, in file order."""
    return [k for k, ex in exercises().items() if k != base and ex["base"] == base]


def flags(metrics: dict[str, float | None], rules: list[dict[str, Any]]) -> list[str]:
    """Keys of the rules whose metric is above the threshold (missing metrics never flag)."""
    out = []
    for rule in rules:
        value = metrics.get(rule["metric"])
        if value is not None and value > rule["above"]:
            out.append(rule["key"])
    return out


def next_session_tips(reps: list[dict[str, Any]], rule_list: list[dict[str, Any]]) -> list[str]:
    """Up to MAX_TIPS things to fix next time: the rules that fired, by reps affected x
    priority (ties keep the file order). Rules not in ``rule_list`` (e.g. ignored by a
    variant) never become a tip. No flags, no tips: nothing is made up."""
    scored = []
    for order, rule in enumerate(rule_list):
        hit = sum(1 for r in reps if rule["key"] in r["flags"])
        if hit:
            scored.append((-hit * int(rule["priority"]), order, str(rule["tip"])))
    return [tip for _, _, tip in sorted(scored)[:MAX_TIPS]]


def text(exercise: str, key: str) -> str:
    for rule in exercises()[exercise]["rules"]:
        if rule["key"] == key:
            return str(rule["text"])
    return key


def filming(exercise: str) -> dict[str, str]:
    """Where to put the phone for ``exercise``: {view, hint} for the filming screen."""
    view = str(exercises()[exercise]["view"])
    return {"view": view, "hint": VIEW_HINTS[view]}
