from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from typing import Any

import pytest

from grana_mcp import context
from grana_mcp.workout import score
from grana_mcp.workout.store import WorkoutError
from tests.workout_helpers import MON_WED_FRI, TODAY, day, seed_people, wt

SUNDAY = date(2026, 11, 22)


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    c = seed_people()
    yield c
    c.close()


def person(week: dict[str, Any], name: str) -> dict[str, Any]:
    return next(p for p in week["people"] if p["person"] == name)


def points(lines: list[dict[str, Any]]) -> dict[str, int]:
    return {b["what"]: b["points"] for b in lines}


def train(who: str, *days: str) -> None:
    for d in days:
        wt(date.fromisoformat(d)).log_workout(person=who)


def test_grade_is_points_over_the_maximum_so_far(conn: sqlite3.Connection) -> None:
    w = wt()
    w.set_workout_plan("ana", MON_WED_FRI)
    ana = person(w.workout_week(), "Ana")
    # Wednesday: Monday and today are due; Friday and the bonus aren't yet
    assert (ana["points"], ana["max_so_far"], ana["grade"]) == (0, 6, 0)

    train("ana", "2026-11-16")
    ana = person(w.workout_week(), "Ana")
    assert (ana["points"], ana["max_so_far"], ana["grade"]) == (3, 6, 50)
    assert (ana["done"], ana["due"], ana["planned"]) == (1, 2, 3)

    out = w.log_workout()
    assert out["planned"] and out["summary"] == "Treino de ana em 18/11 registrado."
    week = w.workout_week()
    ana = person(week, "Ana")
    assert (ana["points"], ana["max_so_far"], ana["grade"]) == (6, 6, 100)
    assert points(ana["breakdown"]) == {"treinos feitos": 6, "semana completa": 0}
    assert ana["done_days"] == ["2026-11-16", "2026-11-18"]
    assert week["summary"] == "Treino na semana: 6 de 6 pontos possíveis até hoje."
    assert "id" not in ana


def test_days_outside_the_plan_are_kept_but_worth_nothing(conn: sqlite3.Connection) -> None:
    w = wt()
    w.set_workout_plan("ana", MON_WED_FRI)
    train("ana", "2026-11-16", "2026-11-18")
    before = w.workout_week()
    out = wt(date(2026, 11, 17)).log_workout()  # Tuesday: a rest day
    assert not out["planned"] and "não soma pontos" in out["summary"]
    after = w.workout_week()
    assert after["week_score"] == before["week_score"]
    ana = person(after, "Ana")
    assert (ana["points"], ana["max_so_far"], ana["grade"]) == (6, 6, 100)
    assert "2026-11-17" in ana["done_days"]  # written down all the same
    # someone without a plan: training never adds points either
    train("bia", "2026-11-18")
    assert w.workout_week()["week_score"] == before["week_score"]


def test_full_week_bonus_and_the_week_that_missed_a_day(conn: sqlite3.Connection) -> None:
    w = wt(SUNDAY)
    w.set_workout_plan("ana", MON_WED_FRI)
    train("ana", "2026-11-16", "2026-11-18")
    ana = person(w.workout_week(), "Ana")
    assert (ana["points"], ana["max_so_far"], ana["grade"]) == (6, 14, 43)  # bonus is now due
    assert not ana["complete"]

    train("ana", "2026-11-20")
    week = w.workout_week()
    ana = person(week, "Ana")
    assert (ana["points"], ana["max_so_far"], ana["grade"]) == (14, 14, 100)
    assert points(ana["breakdown"]) == {"treinos feitos": 9, "semana completa": 5}
    assert ana["complete"] and ana["streak_weeks"] == 1
    assert week["week_score"]["points"] == 14 == week["week_score"]["max_so_far"]


def test_household_score_adds_everyone_and_matches_the_people(conn: sqlite3.Connection) -> None:
    w = wt(SUNDAY)
    w.set_workout_plan("ana", MON_WED_FRI)
    w.set_workout_plan("bia", [day(1, "Flexão"), day(3, "Corrida")])
    train("ana", "2026-11-16", "2026-11-18", "2026-11-20")
    train("bia", "2026-11-17")
    train("bia", "2026-11-10", "2026-11-12")  # last week, complete
    week = w.workout_week()
    s = week["week_score"]
    assert (s["from"], s["until"]) == ("2026-11-16", "2026-11-22")
    assert points(s["breakdown"]) == {
        "treinos feitos": 12,
        "semana completa": 5,
        "séries filmadas (bônus)": 0,
    }
    assert [b["count"] for b in s["breakdown"]] == [4, 1, 0] and s["bonus"] == 0
    assert s["points"] == 17 == sum(p["points"] for p in week["people"])
    assert s["max_so_far"] == 14 + 11 == sum(p["max_so_far"] for p in week["people"])
    assert week["last_week_points"] == 2 * score.PTS_SESSION + score.PTS_FULL_WEEK
    assert [p["person"] for p in week["people"]] == ["Ana", "Bia"]  # sign-up order, never by score


def test_streak_counts_weeks_and_the_week_in_progress_does_not_break_it(
    conn: sqlite3.Connection,
) -> None:
    w = wt()
    w.set_workout_plan("ana", MON_WED_FRI)
    train("ana", "2026-11-02", "2026-11-04", "2026-11-06")
    train("ana", "2026-11-09", "2026-11-11", "2026-11-13")
    ana = person(w.workout_week(), "Ana")  # Wednesday, nothing done yet this week
    assert (ana["streak_weeks"], ana["streak_best"]) == (2, 2)

    train("ana", "2026-11-16", "2026-11-18", "2026-11-20")
    assert person(wt(SUNDAY).workout_week(), "Ana")["streak_weeks"] == 3

    # the next week had a planned day missed: back to zero once it's over, best stays
    later = person(wt(date(2026, 12, 2)).workout_week(), "Ana")
    assert (later["streak_weeks"], later["streak_best"]) == (0, 3)
    # rest days in between never mattered: only planned days were trained


def test_person_without_a_plan_has_no_grade(conn: sqlite3.Connection) -> None:
    w = wt()
    w.set_workout_plan("ana", MON_WED_FRI)
    bia = person(w.workout_week(), "Bia")
    assert bia["grade"] is None and bia["note"] == "combine um plano no chat"
    assert (bia["points"], bia["max_so_far"], bia["streak_weeks"], bia["plan"]) == (0, 0, 0, None)
    # a plan whose first day hasn't come yet: nothing possible so far, so no grade either
    w.set_workout_plan("bia", [day(5, "Corrida")])
    bia = person(w.workout_week(), "Bia")
    assert bia["grade"] is None and bia["note"] is None and bia["max_so_far"] == 0


def test_plan_changed_mid_week_uses_the_current_plan(conn: sqlite3.Connection) -> None:
    w = wt()
    w.set_workout_plan("ana", MON_WED_FRI)
    train("ana", "2026-11-09", "2026-11-11", "2026-11-13")
    train("ana", "2026-11-16", "2026-11-18")
    assert person(w.workout_week(), "Ana")["streak_weeks"] == 1

    w.set_workout_plan("ana", [day(1, "Flexão"), day(3, "Corrida")])  # now Tuesday and Thursday
    ana = person(w.workout_week(), "Ana")
    # Monday and Wednesday stopped counting; Tuesday is due and wasn't done
    assert (ana["points"], ana["max_so_far"], ana["grade"]) == (0, 3, 0)
    assert ana["streak_weeks"] == 0  # past weeks are also read with today's plan


def test_marking_and_unmarking_a_day(conn: sqlite3.Connection) -> None:
    w = wt()
    w.set_workout_plan("ana", MON_WED_FRI)
    w.log_workout()
    w.log_workout()  # twice is the same as once
    rows = conn.execute("SELECT person_id, day, source, by FROM workout_session").fetchall()
    assert [tuple(r) for r in rows] == [("ana", "2026-11-18", "chat", "ana")]
    wt(actor="bia").log_workout(person="Ana", day="2026-11-16", source="botao")
    assert person(w.workout_week(), "Ana")["points"] == 6
    assert w.log_workout(done=False)["summary"] == "Treino de ana em 18/11 desmarcado."
    assert person(w.workout_week(), "Ana")["points"] == 3

    week_ago = (TODAY - timedelta(days=7)).isoformat()
    assert w.log_workout(day=week_ago)["ok"]
    bad: tuple[Callable[[], object], ...] = (
        lambda: w.log_workout(day="2026-11-19"),  # tomorrow
        lambda: w.log_workout(day="2026-11-10"),  # more than 7 days ago
        lambda: w.log_workout(day="ontem"),
        lambda: w.log_workout(source="relogio"),
        lambda: wt(actor=None).log_workout(),
    )
    for call in bad:
        with pytest.raises(WorkoutError):
            call()


def test_snapshot_lines_have_the_plan_and_the_score(conn: sqlite3.Connection) -> None:
    w = wt()
    assert context.workout_lines(w.workout_week()) == ["Treino: plano ainda não combinado."]
    w.set_workout_plan("ana", MON_WED_FRI)
    train("ana", "2026-11-09", "2026-11-11", "2026-11-13")
    train("ana", "2026-11-16")
    assert context.workout_lines(w.workout_week()) == [
        "Treino (plano semanal): Ana: seg Treino A (2 ex.), qua treino (1 ex.), "
        "sex treino (1 ex.); Bia: sem plano.",
        "Treino na semana: placar 3 de 6 possíveis até hoje; Ana 1 de 3 treinos "
        "(1 semana(s) seguida(s)).",
    ]
