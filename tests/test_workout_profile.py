from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator

import pytest

from grana_mcp.kitchen.store import KitchenError
from grana_mcp.workout.store import WorkoutError
from tests.workout_helpers import seed_people, wt


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    c = seed_people()
    yield c
    c.close()


def test_profile_is_partial_per_person_and_sanitized(conn: sqlite3.Connection) -> None:
    w = wt()
    assert w.training_profile()["profile"] is None
    out = w.set_training_profile("Ana", goal="Força", days=[4, 0, 2, 2], minutes=60)
    assert out["summary"] == "Perfil de treino de ana atualizado: goal, days, minutes."
    p = w.training_profile()["profile"]
    assert (p["goal"], p["days"], p["minutes"]) == ("forca", [0, 2, 4], 60)
    assert p["missing"] == ["equipment", "level"]
    assert w.training_profile()["summary"] == "Perfil de treino de ana; falta equipment, level."

    w.set_training_profile(
        "ana",
        equipment=["Academia"],
        level="intermediário",
        likes=["leg_press"],
        avoid=["levantamento_terra", "levantamento_terra"],
        priorities=["gluteos"],
        restrictions="dor no\njoelho esquerdo\x00 " + "x" * 300,
    )
    p = w.training_profile("ANA")["profile"]
    assert p["goal"] == "forca" and p["minutes"] == 60  # untouched
    assert (p["equipment"], p["level"], p["missing"]) == (["academia"], "intermediario", [])
    assert (p["likes"], p["avoid"], p["priorities"]) == (
        ["leg_press"],
        ["levantamento_terra"],
        ["gluteos"],
    )
    assert (
        p["restrictions"].startswith("dor no joelho esquerdo x") and len(p["restrictions"]) == 200
    )
    assert wt(actor="bia").training_profile()["profile"] is None  # each person has their own
    by = conn.execute("SELECT updated_by FROM workout_profile").fetchone()[0]
    assert by == "ana"


def test_invalid_profiles_are_refused(conn: sqlite3.Connection) -> None:
    w = wt()
    bad: tuple[Callable[[], object], ...] = (
        lambda: w.set_training_profile("ana"),
        lambda: w.set_training_profile("ana", goal="emagrecer"),
        lambda: w.set_training_profile("ana", level="profissional"),
        lambda: w.set_training_profile("ana", days=[]),
        lambda: w.set_training_profile("ana", days=[7]),
        lambda: w.set_training_profile("ana", days=[True]),
        lambda: w.set_training_profile("ana", days="seg"),
        lambda: w.set_training_profile("ana", minutes=5),
        lambda: w.set_training_profile("ana", minutes=True),
        lambda: w.set_training_profile("ana", equipment=["esteira"]),
        lambda: w.set_training_profile("ana", equipment="halteres"),
        lambda: w.set_training_profile("ana", likes=["supino"]),
        lambda: w.set_training_profile("ana", priorities=["pescoco"]),
        lambda: wt(actor=None).training_profile(),
    )
    for call in bad:
        with pytest.raises(WorkoutError):
            call()
    with pytest.raises(KitchenError, match="não encontrada"):
        w.set_training_profile("Zé", goal="saude")
