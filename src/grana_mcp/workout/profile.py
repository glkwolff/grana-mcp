"""Training profile per person: goal, available days and time, equipment, level,
preferences and restrictions. Restrictions are health data: they stay out of the household
snapshot and only reach the model through the training_profile tool."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from grana_mcp.kitchen.store import person_id
from grana_mcp.privacy.redact import sanitize_text
from grana_mcp.store.db import now_utc
from grana_mcp.workout import catalog
from grana_mcp.workout.store import WorkoutError

GOALS = ("hipertrofia", "forca", "saude")
LEVELS = ("iniciante", "intermediario", "avancado")
_FOLD = str.maketrans("çáãâéêíóôõú", "caaaeeiooou")


def _word(value: Any, allowed: tuple[str, ...], what: str) -> str:
    w = str(value).strip().lower().translate(_FOLD)
    if w not in allowed:
        raise WorkoutError(f"{what}: {', '.join(allowed)}")
    return w


def _keys(value: Any, allowed: set[str], what: str) -> list[str]:
    if not isinstance(value, list):
        raise WorkoutError(f"{what}: lista")
    out = []
    for v in value:
        k = str(v).strip().lower()
        if k not in allowed:
            raise WorkoutError(f"{what}: '{sanitize_text(str(v), 40)}' não existe")
        if k not in out:
            out.append(k)
    return out


def _days(value: Any) -> list[int]:
    if not isinstance(value, list) or not value:
        raise WorkoutError("days: lista de dias da semana (0 = segunda a 6 = domingo)")
    out = set()
    for v in value:
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 6:
            raise WorkoutError("days: lista de dias da semana (0 = segunda a 6 = domingo)")
        out.add(v)
    return sorted(out)


def set_profile(conn: sqlite3.Connection, person: str, by: str | None, **fields: Any) -> str:
    """Create or update the profile; only the fields given change."""
    pid = person_id(conn, person)
    clean: dict[str, Any] = {}
    if fields.get("goal") is not None:
        clean["goal"] = _word(fields["goal"], GOALS, "goal")
    if fields.get("level") is not None:
        clean["level"] = _word(fields["level"], LEVELS, "level")
    if fields.get("days") is not None:
        clean["days"] = json.dumps(_days(fields["days"]))
    if fields.get("minutes") is not None:
        m = fields["minutes"]
        if isinstance(m, bool) or not isinstance(m, int) or not 10 <= m <= 240:
            raise WorkoutError("minutes: de 10 a 240 por sessão")
        clean["minutes"] = m
    if fields.get("equipment") is not None:
        eq = _keys(fields["equipment"], {*catalog.EQUIPMENT, catalog.GYM}, "equipment")
        clean["equipment"] = json.dumps(eq)
    for key in ("likes", "avoid"):
        if fields.get(key) is not None:
            clean[key] = json.dumps(_keys(fields[key], set(catalog.exercises()), key))
    if fields.get("priorities") is not None:
        clean["priorities"] = json.dumps(
            _keys(fields["priorities"], set(catalog.groups()), "priorities")
        )
    if fields.get("restrictions") is not None:
        clean["restrictions"] = sanitize_text(str(fields["restrictions"]), 200) or None
    if not clean:
        raise WorkoutError("nada para atualizar")
    conn.execute(
        "INSERT INTO workout_profile (person_id, updated_at, updated_by) VALUES (?, ?, ?) "
        "ON CONFLICT (person_id) DO NOTHING",
        (pid, now_utc(), by),
    )
    sets = ", ".join(f"{k} = ?" for k in clean)
    conn.execute(
        f"UPDATE workout_profile SET {sets}, updated_at = ?, updated_by = ? WHERE person_id = ?",  # noqa: S608
        (*clean.values(), now_utc(), by, pid),
    )
    conn.commit()
    return f"Perfil de treino de {pid} atualizado: {', '.join(clean)}."


FIELDS = ("goal", "days", "minutes", "equipment", "level")


def get(conn: sqlite3.Connection, pid: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT goal, days, minutes, equipment, level, likes, avoid, priorities, restrictions "
        "FROM workout_profile WHERE person_id = ?",
        (pid,),
    ).fetchone()
    if not row:
        return None
    goal, days, minutes, equipment, level, likes, avoid, priorities, restrictions = row
    out = {
        "goal": goal,
        "days": json.loads(days) if days else None,
        "minutes": minutes,
        "equipment": json.loads(equipment) if equipment else None,
        "level": level,
        "likes": json.loads(likes) if likes else [],
        "avoid": json.loads(avoid) if avoid else [],
        "priorities": json.loads(priorities) if priorities else [],
        "restrictions": restrictions,
    }
    out["missing"] = [f for f in FIELDS if out[f] is None]
    return out
