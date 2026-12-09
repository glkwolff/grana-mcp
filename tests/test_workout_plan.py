from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from grana_mcp.kitchen.store import KitchenError
from grana_mcp.workout.store import WorkoutError
from tests.workout_helpers import MON_WED_FRI, day, seed_people, wt


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    c = seed_people()
    yield c
    c.close()


def test_plan_is_saved_per_person_and_read_back(conn: sqlite3.Connection) -> None:
    w = wt()
    out = w.set_workout_plan("Ana", MON_WED_FRI)
    assert out == {"ok": True, "summary": "Plano de treino de ana salvo: 3 dia(s), 4 exercício(s)."}
    by = conn.execute("SELECT DISTINCT updated_by FROM workout_plan").fetchall()
    assert [r[0] for r in by] == ["ana"]

    plan = w.workout_plan()
    ana, bia = plan["people"]
    assert (ana["person"], bia) == ("Ana", {"person": "Bia", "days": []})
    assert [d["day"] for d in ana["days"]] == ["seg", "qua", "sex"]
    assert ana["days"][0]["name"] == "Treino A"
    extra = {"note": None, "key": None, "superset": None, "analysis": None}
    assert ana["days"][0]["exercises"] == [
        {"exercise": "Supino", "sets": 3, "reps": "8-12", **extra},
        {"exercise": "Remada", "sets": 3, "reps": "8-12", **extra},
    ]
    assert plan["summary"] == "Plano de treino: Ana."
    # one person's plan: the other one's is untouched and not shown
    assert [p["person"] for p in w.workout_plan("bia")["people"]] == ["Bia"]
    assert wt().workout_plan("Bia")["summary"] == "Sem plano de treino."


def test_plan_is_replaced_whole_and_an_empty_list_removes_it(conn: sqlite3.Connection) -> None:
    w = wt()
    w.set_workout_plan("ana", MON_WED_FRI)
    w.set_workout_plan("bia", [day(1, "Flexão")])
    w.set_workout_plan("ana", [day(5, "Corrida")])
    assert [d["day"] for d in w.workout_plan("ana")["people"][0]["days"]] == ["sáb"]
    assert [d["day"] for d in w.workout_plan("bia")["people"][0]["days"]] == ["ter"]
    assert w.set_workout_plan("ana", [])["summary"] == "Plano de treino de ana apagado."
    assert w.workout_plan("ana")["people"][0]["days"] == []


def test_reps_and_free_text_are_normalized(conn: sqlite3.Connection) -> None:
    w = wt()
    exercises: list[dict[str, Any]] = [
        {"exercise": "Rosca\x00 com\n halter " + "x" * 80, "sets": "4", "reps_max": 10},
        {"exercise": "Prancha", "sets": 2, "note": "30 s\tcada " + "y" * 200},
        {"exercise": "Remada", "sets": 3, "reps_min": 12, "reps_max": 12},
    ]
    w.set_workout_plan("ana", [{"weekday": 0, "name": "A" * 60, "exercises": exercises}])
    (d,) = w.workout_plan("ana")["people"][0]["days"]
    rosca, prancha, remada = d["exercises"]
    assert rosca["exercise"].startswith("Rosca com halter x") and len(rosca["exercise"]) == 60
    assert (rosca["sets"], rosca["reps"]) == (4, "10")
    assert prancha["reps"] is None and len(prancha["note"]) == 140 and "\t" not in prancha["note"]
    assert remada["reps"] == "12"
    assert len(d["name"]) == 40


def test_invalid_plans_are_refused_and_nothing_is_saved(conn: sqlite3.Connection) -> None:
    w = wt()
    w.set_workout_plan("ana", [day(0, "Supino")])
    ex = {"exercise": "Supino", "sets": 3}
    bad: tuple[Callable[[], object], ...] = (
        lambda: w.set_workout_plan("ana", "segunda"),
        lambda: w.set_workout_plan("ana", [day(i % 7, "x") for i in range(8)]),
        lambda: w.set_workout_plan("ana", ["segunda"]),
        lambda: w.set_workout_plan("ana", [day(7, "x")]),
        lambda: w.set_workout_plan("ana", [{"weekday": True, "exercises": [ex]}]),
        lambda: w.set_workout_plan("ana", [{"weekday": "seg", "exercises": [ex]}]),
        lambda: w.set_workout_plan("ana", [day(1, "x"), day(1, "y")]),
        lambda: w.set_workout_plan("ana", [{"weekday": 1, "exercises": []}]),
        lambda: w.set_workout_plan("ana", [day(1, *["x"] * 13)]),
        lambda: w.set_workout_plan("ana", [{"weekday": 1, "exercises": ["supino"]}]),
        lambda: w.set_workout_plan("ana", [{"weekday": 1, "exercises": [{"sets": 3}]}]),
        lambda: w.set_workout_plan("ana", [{"weekday": 1, "exercises": [{**ex, "sets": 0}]}]),
        lambda: w.set_workout_plan("ana", [{"weekday": 1, "exercises": [{**ex, "sets": 13}]}]),
        lambda: w.set_workout_plan("ana", [{"weekday": 1, "exercises": [{**ex, "sets": 2.5}]}]),
        lambda: w.set_workout_plan("ana", [{"weekday": 1, "exercises": [{**ex, "sets": None}]}]),
        lambda: w.set_workout_plan(
            "ana", [{"weekday": 1, "exercises": [{**ex, "reps_min": 12, "reps_max": 8}]}]
        ),
        lambda: w.set_workout_plan("ana", [{"weekday": 1, "exercises": [{**ex, "reps_max": 101}]}]),
    )
    for call in bad:
        with pytest.raises(WorkoutError):
            call()
    with pytest.raises(KitchenError, match="não encontrada"):
        w.set_workout_plan("Zé", [day(0, "Supino")])
    assert [d["day"] for d in w.workout_plan("ana")["people"][0]["days"]] == ["seg"]
