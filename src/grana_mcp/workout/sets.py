"""Filmed sets (Treino): what the analysis kept of each one. Visible only to the person who
filmed it: every read and write here takes that person's id and never crosses it. No
landmarks: only per-rep metrics and flags, which the calibration needs."""

from __future__ import annotations

import json
import sqlite3
import statistics
from datetime import UTC, date, datetime, timedelta
from typing import Any

from grana_mcp.store.db import now_utc
from grana_mcp.workout import analysis, rules
from grana_mcp.workout.store import WorkoutError

LABELS = ("boa", "ruim", "roubei", "nao_sei")
RECENT = 10  # sets shown on the page
REF_SETS = 10  # labelled sets looked at for the person's own extension reference
# Per-rep phases (analysis.phases), informative only; null for sets filmed before v24.
PHASES = ("base_s", "ascent_s", "top_s", "descent_s", "ascent_deg", "descent_deg")
# Per-rep ruler (cm and m/s), informative only; null before v25 or when the video doesn't
# allow it (no height, legs cut off, camera not from the side).
RULER = analysis.RULER
# The curl's metric columns (before v26 the only ones); every exercise's own metrics also go,
# from v26, in workout_rep.metrics (JSON).
LEGACY = ("extension_gap", "shoulder_swing", "trunk_swing")


def save(
    conn: sqlite3.Connection, pid: str, day: date, result: dict[str, Any], planned: bool
) -> int:
    cur = conn.execute(
        "INSERT INTO workout_set (person_id, day, at, exercise, rules_version, side, fps, frames, "
        "missing, extension_ref, planned) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            pid,
            day.isoformat(),
            now_utc(),
            result["exercise"],
            result["rules_version"],
            result["side"],
            result["fps"],
            result["frames"],
            result["missing"],
            result["extension_ref"],
            int(planned),
        ),
    )
    set_id = int(cur.lastrowid or 0)
    conn.executemany(
        "INSERT INTO workout_rep (set_id, n, start_s, end_s, extension, flexion, extension_gap, "
        "shoulder_swing, trunk_swing, flags, base_s, ascent_s, top_s, descent_s, ascent_deg, "
        "descent_deg, wrist_travel_cm, peak_velocity_ms, metrics) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                set_id,
                r["n"],
                r["start"],
                r["end"],
                r["extension"],
                r["flexion"],
                *(r.get(k) for k in LEGACY),
                json.dumps(r["flags"]),
                *(r.get(k) for k in PHASES),
                *(r.get(k) for k in RULER),
                json.dumps({k: r[k] for k in _metric_keys(result["exercise"]) if k in r}),
            )
            for r in result["reps"]
        ],
    )
    conn.commit()
    return set_id


def extension_ref(conn: sqlite3.Connection, pid: str, exercise: str, min_sets: int) -> float | None:
    """The person's own full extension: per set labelled "boa", the best rep extensions (90th
    percentile); the median over the last sets. None until there are ``min_sets`` of them."""
    rows = conn.execute(
        "SELECT id FROM workout_set WHERE person_id = ? AND exercise = ? AND label = 'boa' "
        "ORDER BY id DESC LIMIT ?",
        (pid, exercise, REF_SETS),
    ).fetchall()
    per_set = []
    for (set_id,) in rows:
        ext = sorted(
            float(e)
            for (e,) in conn.execute(
                "SELECT extension FROM workout_rep WHERE set_id = ? AND extension IS NOT NULL",
                (set_id,),
            )
        )
        if ext:
            per_set.append(ext[min(len(ext) - 1, int(0.9 * len(ext)))])
    return statistics.median(per_set) if len(per_set) >= min_sets else None


def _own(conn: sqlite3.Connection, pid: str, set_id: int) -> None:
    row = conn.execute(
        "SELECT 1 FROM workout_set WHERE id = ? AND person_id = ?", (set_id, pid)
    ).fetchone()
    if row is None:  # someone else's set looks exactly like a missing one
        raise WorkoutError("série não encontrada")


def delete(conn: sqlite3.Connection, pid: str, set_id: int) -> None:
    _own(conn, pid, set_id)
    conn.execute("DELETE FROM workout_set WHERE id = ? AND person_id = ?", (set_id, pid))
    conn.commit()


def label(conn: sqlite3.Connection, pid: str, set_id: int, value: str | None) -> None:
    if value is not None and value not in LABELS:
        raise WorkoutError("label: boa, ruim, roubei ou nao_sei")
    _own(conn, pid, set_id)
    conn.execute(
        "UPDATE workout_set SET label = ?, labeled_at = ? WHERE id = ? AND person_id = ?",
        (value, now_utc() if value else None, set_id, pid),
    )
    conn.commit()


def _metric_keys(exercise: str) -> list[str]:
    ex = rules.get(exercise)
    return list(ex["metrics"]) if ex else list(LEGACY)


def reps(conn: sqlite3.Connection, set_id: int) -> list[dict[str, Any]]:
    """The set's reps: extension, flexion, the exercise's metrics (from the JSON since v26;
    the curl's columns before), phases, ruler and flags."""
    head = ("n", "start", "end", "extension", "flexion")
    cols = (*head, *LEGACY, *PHASES, *RULER)
    out = []
    for row in conn.execute(
        "SELECT n, start_s, end_s, extension, flexion, extension_gap, shoulder_swing, "
        "trunk_swing, base_s, ascent_s, top_s, descent_s, ascent_deg, descent_deg, "
        "wrist_travel_cm, peak_velocity_ms, metrics, flags "
        "FROM workout_rep WHERE set_id = ? ORDER BY n",
        (set_id,),
    ):
        values = dict(zip(cols, row[:-2], strict=True))
        metrics = json.loads(row[-2]) if row[-2] else {k: values[k] for k in LEGACY}
        out.append(
            {
                **{k: values[k] for k in head},
                **metrics,
                **{k: values[k] for k in (*PHASES, *RULER)},
                "flags": json.loads(row[-1]),
            }
        )
    return out


REPORT_STALE = timedelta(minutes=10)  # a report still "gerando" after this was lost
MAX_REPORT = 4000  # characters kept of a written report


def _report_state(state: str | None, at: str | None, now: datetime) -> str | None:
    """'gerando' that never finished (server restarted mid-report) reads as 'erro'."""
    if state == "gerando" and at:
        try:
            started = datetime.fromisoformat(at)
        except ValueError:
            return "erro"
        if started.tzinfo is None:
            started = started.replace(tzinfo=UTC)
        if now - started > REPORT_STALE:
            return "erro"
    return state


def mine(conn: sqlite3.Connection, pid: str, set_id: int | None = None) -> list[dict[str, Any]]:
    """The person's latest sets, newest first, with their reps (or just ``set_id``)."""
    sql = (
        "SELECT id, day, exercise, side, planned, label, rules_version, extension_ref, "
        "report, report_state, report_at FROM workout_set WHERE person_id = ? "
    )
    if set_id is None:
        rows = conn.execute(sql + "ORDER BY id DESC LIMIT ?", (pid, RECENT)).fetchall()
    else:
        rows = conn.execute(sql + "AND id = ?", (pid, set_id)).fetchall()
    now = datetime.now(UTC)
    return [
        {
            "id": r[0],
            "day": r[1],
            "exercise": r[2],
            "side": r[3],
            "planned": bool(r[4]),
            "label": r[5],
            "rules_version": r[6],
            "extension_ref": r[7],
            "report": r[8],
            "report_state": _report_state(r[9], r[10], now),
            "reps": reps(conn, int(r[0])),
        }
        for r in rows
    ]


def start_report(conn: sqlite3.Connection, pid: str, set_id: int) -> None:
    """Mark the person's own set as having its report written now; refuses a second one
    while the first is still being written."""
    found = mine(conn, pid, set_id)
    if not found:
        raise WorkoutError("série não encontrada")
    if found[0]["report_state"] == "gerando":
        raise WorkoutError("o relatório desta série já está sendo escrito")
    conn.execute(
        "UPDATE workout_set SET report = NULL, report_state = 'gerando', report_at = ? "
        "WHERE id = ? AND person_id = ?",
        (now_utc(), set_id, pid),
    )
    conn.commit()


def finish_report(conn: sqlite3.Connection, pid: str, set_id: int, text: str | None) -> None:
    """The written report (None: it failed). A set deleted meanwhile is simply skipped."""
    conn.execute(
        "UPDATE workout_set SET report = ?, report_state = ?, report_at = ? "
        "WHERE id = ? AND person_id = ?",
        (
            text[:MAX_REPORT] if text else None,
            "pronto" if text else "erro",
            now_utc(),
            set_id,
            pid,
        ),
    )
    conn.commit()


def last_set(conn: sqlite3.Connection, pid: str, exercises: list[str]) -> dict[str, Any] | None:
    """The person's latest set of any of ``exercises`` (an exercise and its variants)."""
    if not exercises:
        return None
    marks = ", ".join("?" * len(exercises))
    row = conn.execute(
        f"SELECT id, day, exercise FROM workout_set WHERE person_id = ? "  # noqa: S608 - marks
        f"AND exercise IN ({marks}) ORDER BY id DESC LIMIT 1",
        (pid, *exercises),
    ).fetchone()
    if row is None:
        return None
    return {"id": row[0], "day": row[1], "exercise": row[2], "reps": reps(conn, int(row[0]))}


def filmed(conn: sqlite3.Connection, since: date, until: date) -> dict[str, dict[str, list[bool]]]:
    """person id -> day -> for each set filmed of a planned exercise (in order): no flags?"""
    out: dict[str, dict[str, list[bool]]] = {}
    for pid, day, flagged in conn.execute(
        "SELECT s.person_id, s.day, "
        "(SELECT COUNT(*) FROM workout_rep r WHERE r.set_id = s.id AND r.flags != '[]') "
        "FROM workout_set s WHERE s.planned = 1 AND s.day BETWEEN ? AND ? ORDER BY s.id",
        (since.isoformat(), until.isoformat()),
    ):
        out.setdefault(str(pid), {}).setdefault(str(day), []).append(flagged == 0)
    return out
