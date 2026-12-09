"""Workout score: the household's weekly points (cooperative: everyone adds to the same
total), each person's grade and the streak, counted in weeks.

Rules that must hold: training beyond the plan is worth nothing (hitting the plan counts,
overdoing it doesn't); streaks are in weeks, so a rest day never breaks one; the grade is
"% of the points possible so far", always shown with its breakdown. Filming a set is a
bonus: it adds to the household's points but never to the maximum or to anyone's grade, and a
flag never takes a point away.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from grana_mcp.kitchen.diary import _run
from grana_mcp.workout import sets, store

PTS_SESSION = 3  # per person per planned day marked done; unplanned days: 0
PTS_FULL_WEEK = 5  # per person who did every planned day of the week
STREAK_WEEKS = 26  # how far back streaks look
PTS_FILMED = 1  # bonus per set filmed of an exercise in that day's plan, flags or not
FILMED_CAP = 2  # filmed sets counted per person per day
PTS_CLEAN = 1  # bonus per counted set without flags...
CLEAN_POINTS = False  # ...only once the thresholds are calibrated and Gabriel says ok


def filmed_bonus(days: dict[str, list[bool]]) -> dict[str, int]:
    """Bonus of one person from their filmed sets: day -> [no flags?] per set, in order."""
    counted = [clean for per_day in days.values() for clean in per_day[:FILMED_CAP]]
    clean = sum(counted) if CLEAN_POINTS else 0
    return {
        "filmed": len(counted),
        "clean": clean,
        "points": len(counted) * PTS_FILMED + clean * PTS_CLEAN,
    }


def person_week(weekdays: set[int], done: set[str], monday: date, until: date) -> dict[str, Any]:
    """One person's week from ``monday`` to ``until`` (inclusive) against their plan.

    The full-week bonus only enters the maximum once the last planned day has arrived:
    before that nobody could reach it, and the grade would be capped for no reason.
    """
    planned = [monday + timedelta(days=i) for i in sorted(weekdays)]
    due = [d for d in planned if d <= until]
    made = [d for d in due if d.isoformat() in done]
    complete = bool(planned) and len(made) == len(planned)
    bonus_due = bool(planned) and planned[-1] <= until
    points = len(made) * PTS_SESSION + (PTS_FULL_WEEK if complete else 0)
    best = len(due) * PTS_SESSION + (PTS_FULL_WEEK if bonus_due else 0)
    return {
        "planned": len(planned),
        "due": len(due),
        "done": len(made),
        "complete": complete,
        "points": points,
        "max_so_far": best,
        "grade": round(100 * points / best) if best else None,
        "breakdown": [
            {"what": "treinos feitos", "count": len(made), "points": len(made) * PTS_SESSION},
            {
                "what": "semana completa",
                "count": int(complete),
                "points": PTS_FULL_WEEK if complete else 0,
            },
        ],
    }


def week_score(
    conn: sqlite3.Connection, people: list[dict[str, Any]], monday: date, until: date
) -> dict[str, Any]:
    """Points of the household from ``monday`` to ``until`` (inclusive), with the breakdown.
    ``people``: dicts with ``id`` and ``weekdays`` (the planned weekdays, today's plan)."""
    done = store.sessions(conn, monday, until)
    weeks = [person_week(p["weekdays"], done.get(p["id"], set()), monday, until) for p in people]
    film = sets.filmed(conn, monday, until)
    bonus = [filmed_bonus(film.get(p["id"], {})) for p in people]
    lines = [
        ("treinos feitos", sum(w["done"] for w in weeks), PTS_SESSION),
        ("semana completa", sum(w["complete"] for w in weeks), PTS_FULL_WEEK),
        ("séries filmadas (bônus)", sum(b["filmed"] for b in bonus), PTS_FILMED),
    ]
    if CLEAN_POINTS:
        lines.append(("séries sem alerta (bônus)", sum(b["clean"] for b in bonus), PTS_CLEAN))
    breakdown = [{"what": w, "count": n, "points": n * pts} for w, n, pts in lines]
    return {
        "from": monday.isoformat(),
        "until": until.isoformat(),
        "points": sum(b["points"] for b in breakdown),
        "max_so_far": sum(w["max_so_far"] for w in weeks),
        "bonus": sum(b["points"] for b in bonus),
        "breakdown": breakdown,
    }


def streaks(
    conn: sqlite3.Connection, people: list[dict[str, Any]], today: date
) -> dict[str, tuple[int, int]]:
    """person id -> (weeks in a row with every planned day done, best run). The week in
    progress counts only when it is already complete: it doesn't break the streak."""
    this_monday = today - timedelta(days=today.weekday())
    mondays = [this_monday - timedelta(weeks=i) for i in range(STREAK_WEEKS, -1, -1)]
    done = store.sessions(conn, mondays[0], today)
    out = {}
    for p in people:
        mine = done.get(p["id"], set())
        ok = [person_week(p["weekdays"], mine, m, today)["complete"] for m in mondays]
        out[p["id"]] = _run(ok)
    return out
