"""Workout data: who trains in the house and the days marked as done."""

from __future__ import annotations

import sqlite3
from datetime import date

from grana_mcp.kitchen.store import person_id
from grana_mcp.store.db import now_utc

SOURCES = ("botao", "chat", "video")


class WorkoutError(ValueError):
    """Invalid workout input (message is safe to show)."""


def people(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """(id, display name) in sign-up order: the page never sorts people by score."""
    rows = conn.execute("SELECT id, display_name FROM people ORDER BY created_at, id").fetchall()
    return [(str(r[0]), str(r[1])) for r in rows]


def set_session(
    conn: sqlite3.Connection, person: str, day: date, done: bool, source: str, by: str | None
) -> str:
    """Mark (or unmark) ``day`` as trained. Returns the person's id."""
    pid = person_id(conn, person)
    if source not in SOURCES:
        raise WorkoutError("source: botao, chat ou video")
    if done:
        conn.execute(
            "INSERT INTO workout_session (person_id, day, source, at, by) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (person_id, day) DO NOTHING",
            (pid, day.isoformat(), source, now_utc(), by),
        )
    else:
        conn.execute(
            "DELETE FROM workout_session WHERE person_id = ? AND day = ?", (pid, day.isoformat())
        )
    conn.commit()
    return pid


def sessions(conn: sqlite3.Connection, since: date, until: date) -> dict[str, set[str]]:
    """person id -> ISO days marked as done in the range."""
    out: dict[str, set[str]] = {}
    for pid, day in conn.execute(
        "SELECT person_id, day FROM workout_session WHERE day BETWEEN ? AND ?",
        (since.isoformat(), until.isoformat()),
    ):
        out.setdefault(str(pid), set()).add(str(day))
    return out
