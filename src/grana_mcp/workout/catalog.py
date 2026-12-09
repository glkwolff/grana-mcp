"""The exercise catalog (curated from free-exercise-db) and the guidelines, read once from
the package."""

from __future__ import annotations

import json
import tomllib
from functools import cache
from importlib import resources
from typing import Any

EQUIPMENT = ("halteres", "barra", "banco", "polia", "maquinas", "kettlebell", "elasticos",
             "barra_fixa", "paralelas", "peso_corporal")  # fmt: skip
GYM = "academia"  # profile shorthand: everything above


def _read(name: str) -> str:
    return resources.files("grana_mcp.workout").joinpath(name).read_text("utf-8")


@cache
def exercises() -> dict[str, dict[str, Any]]:
    data = json.loads(_read("catalog.json"))
    return {e["key"]: e for e in data["exercises"]}


@cache
def guidelines() -> dict[str, Any]:
    return tomllib.loads(_read("guidelines.toml"))


@cache
def guidelines_text() -> str:
    return _read("guidelines.md")


def muscles() -> list[str]:
    return sorted({m for e in exercises().values() for m in (*e["primary"], *e["secondary"])})


def groups() -> dict[str, list[str]]:
    out: dict[str, list[str]] = guidelines()["groups"]
    return out


def available(equipment: list[str]) -> set[str]:
    have = set(EQUIPMENT) if GYM in equipment else set(equipment)
    return have | {"peso_corporal"}


def can_do(exercise: dict[str, Any], have: set[str]) -> bool:
    return any(set(option) <= have for option in exercise["equipment"])


def find(ref: str) -> dict[str, Any] | None:
    """A catalog exercise by key or by its pt-BR name (case-insensitive)."""
    ref = ref.strip()
    by_key = exercises().get(ref.lower())
    if by_key:
        return by_key
    low = ref.lower()
    return next((e for e in exercises().values() if e["name"].lower() == low), None)
