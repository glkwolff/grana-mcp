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
_RULE_KEYS = {"key", "metric", "above", "text"}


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


def load(text: str) -> dict[str, dict[str, Any]]:
    """Parse and check exercises.toml."""
    data = tomllib.loads(text)
    for key, ex in data.items():
        _check_base(key, ex)
    return data


@cache
def exercises() -> dict[str, dict[str, Any]]:
    return load(resources.files("grana_mcp.workout").joinpath("exercises.toml").read_text("utf-8"))


def get(key: str) -> dict[str, Any] | None:
    return exercises().get(key)


def flags(metrics: dict[str, float | None], rules: list[dict[str, Any]]) -> list[str]:
    """Keys of the rules whose metric is above the threshold (missing metrics never flag)."""
    out = []
    for rule in rules:
        value = metrics.get(rule["metric"])
        if value is not None and value > rule["above"]:
            out.append(rule["key"])
    return out


def text(exercise: str, key: str) -> str:
    for rule in exercises()[exercise]["rules"]:
        if rule["key"] == key:
            return str(rule["text"])
    return key


def filming(exercise: str) -> dict[str, str]:
    """Where to put the phone for ``exercise``: {view, hint} for the filming screen."""
    view = str(exercises()[exercise]["view"])
    return {"view": view, "hint": VIEW_HINTS[view]}
