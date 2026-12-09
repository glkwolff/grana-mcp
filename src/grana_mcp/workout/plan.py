"""Weekly workout plan per person: a template of weekdays, exercises, sets and rep range.

Agreed in the chat, like the kitchen's menu. Days without exercises are rest days.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from grana_mcp.kitchen.store import person_id
from grana_mcp.privacy.redact import sanitize_text
from grana_mcp.store.db import now_utc
from grana_mcp.workout.store import WorkoutError

DAYS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MAX_EXERCISES = 12
MAX_SETS = 12
MAX_REPS = 100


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


def _exercise(raw: Any) -> tuple[str, int, int | None, int | None, str | None]:
    if not isinstance(raw, dict):
        raise WorkoutError("cada exercício é um objeto {exercise, sets, reps_min, reps_max, note}")
    name = sanitize_text(str(raw.get("exercise") or ""), 60)
    if not name:
        raise WorkoutError("cada exercício precisa de um nome (exercise)")
    sets = _int(raw.get("sets"), f"sets de '{name}'", 1, MAX_SETS)
    lo, hi = raw.get("reps_min"), raw.get("reps_max")
    if lo is None and hi is None:
        return name, sets, None, None, _note(raw)
    reps_min = _int(lo if lo is not None else hi, f"reps de '{name}'", 1, MAX_REPS)
    reps_max = _int(hi if hi is not None else lo, f"reps de '{name}'", 1, MAX_REPS)
    if reps_min > reps_max:
        raise WorkoutError(f"reps de '{name}': reps_min não pode passar de reps_max")
    return name, sets, reps_min, reps_max, _note(raw)


def _note(raw: dict[str, Any]) -> str | None:
    return sanitize_text(str(raw["note"]), 140) if raw.get("note") else None


def set_plan(conn: sqlite3.Connection, person: str, days: Any, by: str | None) -> str:
    """Replace the person's whole plan; an empty list removes it."""
    pid = person_id(conn, person)
    if not isinstance(days, list) or len(days) > 7:
        raise WorkoutError("days: lista com até 7 dias da semana")
    rows: list[tuple[Any, ...]] = []
    seen: set[int] = set()
    now = now_utc()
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
        for pos, raw in enumerate(exercises):
            ex, sets, lo, hi, note = _exercise(raw)
            rows.append((pid, weekday, name, pos, ex, sets, lo, hi, note, now, by))
    conn.execute("DELETE FROM workout_plan WHERE person_id = ?", (pid,))
    conn.executemany(
        "INSERT INTO workout_plan (person_id, weekday, day_name, position, exercise, sets, "
        "reps_min, reps_max, note, updated_at, updated_by) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    if not rows:
        return f"Plano de treino de {pid} apagado."
    return f"Plano de treino de {pid} salvo: {len(seen)} dia(s), {len(rows)} exercício(s)."


def _reps(lo: int | None, hi: int | None) -> str | None:
    if lo is None or hi is None:
        return None
    return str(lo) if lo == hi else f"{lo}-{hi}"


def plans(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    """person id -> planned days in week order, each with its exercises."""
    out: dict[str, list[dict[str, Any]]] = {}
    for pid, weekday, name, ex, sets, lo, hi, note in conn.execute(
        "SELECT person_id, weekday, day_name, exercise, sets, reps_min, reps_max, note "
        "FROM workout_plan ORDER BY person_id, weekday, position"
    ):
        days = out.setdefault(str(pid), [])
        if not days or days[-1]["weekday"] != weekday:
            days.append(
                {"weekday": int(weekday), "day": DAYS[weekday], "name": name, "exercises": []}
            )
        days[-1]["exercises"].append(
            {"exercise": ex, "sets": int(sets), "reps": _reps(lo, hi), "note": note}
        )
    return out
