"""Rules per exercise (workout/exercises.toml): a flag is a metric above its threshold.
Flags are advice for the person only; they never take points away."""

from __future__ import annotations

import tomllib
from functools import cache
from importlib import resources
from typing import Any


@cache
def exercises() -> dict[str, dict[str, Any]]:
    text = resources.files("grana_mcp.workout").joinpath("exercises.toml").read_text("utf-8")
    return tomllib.loads(text)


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
