"""Shared setup for the workout tests: two people and a service with a fixed "today"."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from grana_mcp import config
from grana_mcp.store import db
from grana_mcp.workout.service import WorkoutTools

TODAY = date(2026, 11, 18)  # a Wednesday; the week starts on Monday the 16th


def seed_people() -> sqlite3.Connection:
    conn = db.connect(config.db_path())
    conn.executescript(
        "INSERT INTO people (id, display_name, created_at) VALUES "
        "('ana', 'Ana', '1'), ('bia', 'Bia', '2');"
    )
    return conn


def wt(today: date = TODAY, actor: str | None = "ana") -> WorkoutTools:
    return WorkoutTools(config.db_path(), lambda: today, lambda: actor)


def day(weekday: int, *exercises: str, name: str | None = None) -> dict[str, Any]:
    return {
        "weekday": weekday,
        "name": name,
        "exercises": [{"exercise": e, "sets": 3, "reps_min": 8, "reps_max": 12} for e in exercises],
    }


MON_WED_FRI = [day(0, "Supino", "Remada", name="Treino A"), day(2, "Agachamento"), day(4, "Rosca")]
