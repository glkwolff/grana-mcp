from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from typing import Any

import pytest

from grana_mcp import config
from grana_mcp.server import GranaTools
from grana_mcp.workout import check, plan
from grana_mcp.workout.store import WorkoutError
from tests.workout_helpers import TODAY, seed_people, wt


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    c = seed_people()
    yield c
    c.close()


def ex(
    key: str, sets: int = 3, lo: int | None = 8, hi: int | None = 12, **kw: Any
) -> dict[str, Any]:
    return {"key": key, "sets": sets, "reps_min": lo, "reps_max": hi, **kw}


# Scenario 1 of the handoff: hipertrofia, iniciante, 3x/week, 60 min, full gym.
FULL_BODY_A = [ex("leg_press"), ex("supino_reto_halteres"), ex("puxada_frente"),
               ex("terra_romeno_barra"), ex("desenvolvimento_halteres", 2),
               ex("rosca_halter", 2)]  # fmt: skip
FULL_BODY_B = [ex("agachamento_goblet"), ex("supino_inclinado_maquina"), ex("remada_baixa_polia"),
               ex("mesa_flexora"), ex("elevacao_pelvica_barra", 2),
               ex("triceps_corda", 2)]  # fmt: skip
GYM_3X = [
    {"weekday": 0, "name": "A", "exercises": FULL_BODY_A},
    {"weekday": 2, "name": "B", "exercises": FULL_BODY_B},
    {"weekday": 4, "name": "A", "exercises": FULL_BODY_A},
]
# Scenario 2: saude, 2x/week, 30 min, only bands and body weight.
HOME = [ex("agachamento_elastico", 2), ex("flexao_inclinada", 2), ex("remada_baixa_polia", 2),
        ex("ponte_gluteo_unilateral", 2), ex("flexora_elastico", 2),
        ex("desenvolvimento_elastico", 2)]  # fmt: skip
HOME_2X = [
    {"weekday": 1, "name": "Casa", "exercises": HOME},
    {"weekday": 4, "name": "Casa", "exercises": HOME},
]


def profile(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"goal": "hipertrofia", "days": [0, 2, 4], "minutes": 60,
                            "equipment": ["academia"], "level": "iniciante", "avoid": [],
                            "missing": []}  # fmt: skip
    return {**base, **kw}


def test_handoff_scenarios_pass_without_errors() -> None:
    gym = check.check_plan(plan.parse(GYM_3X), profile())
    assert gym["ok"] and gym["errors"] == []
    assert all(40 <= m <= 66 for m in gym["minutes_by_day"].values()), gym["minutes_by_day"]
    home = check.check_plan(
        plan.parse(HOME_2X),
        profile(goal="saude", days=[1, 4], minutes=30, equipment=["elasticos", "peso_corporal"]),
    )
    assert home["ok"] and home["errors"] == [], home
    assert all(m <= 33 for m in home["minutes_by_day"].values()), home["minutes_by_day"]


def test_each_error() -> None:
    days = [
        {"weekday": 1, "exercises": [ex("supino_reto_barra")]},  # Tuesday is not available
        {"weekday": 2, "exercises": [{"exercise": "Supino do meu jeito", "sets": 3}]},
    ]
    out = check.check_plan(plan.parse(days), profile(equipment=["halteres", "banco"]))
    assert out["errors"] == [
        "ter não está entre os dias disponíveis da pessoa",
        "'Supino reto com barra' precisa de banco+barra, que a pessoa não tem",
        "'Supino do meu jeito' não está no catálogo: use uma key de exercise_catalog",
    ]
    keys = ("leg_press", "supino_maquina", "puxada_frente", "mesa_flexora", "remada_maquina",
            "cadeira_extensora")  # fmt: skip
    long_day = [{"weekday": 0, "exercises": [ex(k, 5) for k in keys]}]
    out = check.check_plan(plan.parse(long_day), profile(minutes=30))
    # 6 x 5 sets: 30 x (10 reps x 3.5 s + 105 s rest) + 5 min warm-up = 75 min
    assert out["errors"] == ["seg: ~75 min estimados, acima dos 30 min combinados"]
    within = check.check_plan(plan.parse(long_day), profile(minutes=70))
    assert within["errors"] == []  # 75 <= 70 + 10%


def test_each_warning() -> None:
    days = [{"weekday": 0, "exercises": [ex("levantamento_terra"), ex("supino_reto_barra", 12),
                                          ex("supino_maquina", 12)]}]  # fmt: skip
    out = check.check_plan(plan.parse(days), profile(avoid=["levantamento_terra"]))
    w = out["warnings"]
    assert "'Levantamento terra' está na lista de exercícios que a pessoa evita" in w
    assert "biceps: 0 séries/semana, abaixo do mínimo de 4" in w
    assert "peito: treinado só 1x por semana (diretriz: 2x ou mais)" in w
    assert any(x.startswith("peito: 24 séries/semana é volume alto para iniciante") for x in w)
    assert not any(x.startswith("peito: 24") for x in check.check_plan(
        plan.parse(days), profile(level="avancado"))["warnings"])  # fmt: skip
    # below the hypertrophy target, above the minimum
    six = [{"weekday": d, "exercises": [ex("leg_press")]} for d in (0, 2)]
    w = check.check_plan(plan.parse(six), profile())["warnings"]
    assert "quadriceps: 6 séries/semana, abaixo do alvo de ~10 para hipertrofia" in w
    assert "quadriceps: 6 séries/semana, abaixo do alvo de ~4 para saude" not in w
    missing = check.check_plan(plan.parse(six), {"missing": ["goal", "days"], "avoid": []})
    assert missing["errors"] == [] and missing["warnings"][0].startswith("perfil sem goal, days")


def test_fractional_sets_and_time() -> None:
    days = plan.parse([{"weekday": 0, "exercises": [ex("supino_reto_barra", 4)]}])
    sets, freq = check.group_sets(days)
    # chest primary (1 per set), shoulders and triceps secondary (0.5 per set)
    assert (sets["peito"], sets["ombros"], sets["triceps"], sets["costas"]) == (4, 2, 2, 0)
    assert freq["peito"] == 1 and freq["costas"] == 0

    # 3 sets x 10 reps x 3.5 s = 105 s of work each; rest 105 s per set for hipertrofia
    one = plan.parse([{"weekday": 0, "exercises": [ex("leg_press", 3, 10, 10)]}])[0]
    assert check.day_minutes(one, "hipertrofia") == pytest.approx(5 + (105 + 3 * 105) / 60)
    pair = [ex("supino_maquina", 3, 10, 10), ex("remada_maquina", 3, 10, 10)]
    straight = plan.parse([{"weekday": 0, "exercises": pair}])[0]
    superset = plan.parse([{"weekday": 0, "exercises": [{**e, "superset": "A"} for e in pair]}])[0]
    assert check.day_minutes(straight, "hipertrofia") == pytest.approx(5 + (210 + 630) / 60)
    assert check.day_minutes(superset, "hipertrofia") == pytest.approx(5 + (210 + 315) / 60)
    assert check.day_minutes(one, "forca") > check.day_minutes(one, "saude")
    no_reps = plan.parse([{"weekday": 0, "exercises": [ex("prancha", 3, None, None)]}])[0]
    assert check.day_minutes(no_reps, "saude") == pytest.approx(5 + (105 + 270) / 60)


def test_save_runs_the_validator_when_there_is_a_profile(conn: sqlite3.Connection) -> None:
    w = wt()
    # no profile: free names are fine, as in phase 1
    assert w.set_workout_plan(
        "ana", [{"weekday": 3, "exercises": [{"exercise": "Yoga", "sets": 1}]}]
    )
    with pytest.raises(WorkoutError, match="sem perfil"):
        w.check_workout_plan("ana", GYM_3X)

    w.set_training_profile("ana", goal="hipertrofia", days=[0, 2, 4], minutes=60,
                           equipment=["academia"], level="iniciante")  # fmt: skip
    out = w.set_workout_plan("ana", GYM_3X)
    assert out["ok"] and "warnings" in out and set(out["minutes_by_day"]) == {"seg", "qua", "sex"}
    day = w.workout_plan("ana")["people"][0]["days"][0]
    assert day["exercises"][0] == {"exercise": "Leg press", "key": "leg_press", "sets": 3,
                                   "reps": "8-12", "note": None, "superset": None,
                                   "analysis": None}  # fmt: skip
    assert day["exercises"][-1]["analysis"] == "rosca_halter"

    with pytest.raises(WorkoutError, match=r"Plano não salvo: ter não está entre os dias"):
        w.set_workout_plan("ana", [{"weekday": 1, "exercises": [ex("leg_press")]}])
    assert len(w.workout_plan("ana")["people"][0]["days"]) == 3  # the old plan stays
    assert w.check_workout_plan("ana", HOME_2X)["errors"]  # Tuesday again

    with pytest.raises(WorkoutError, match="não está no catálogo"):
        plan.parse([{"weekday": 0, "exercises": [{"key": "supino_voador", "sets": 3}]}])
    # a free name equal to a catalog name is linked to it
    (d,) = plan.parse([{"weekday": 0, "exercises": [{"exercise": "leg press", "sets": 3}]}])
    assert d.exercises[0].key == "leg_press" and d.exercises[0].name == "leg press"


def test_catalog_and_guidelines_tools_and_the_snapshot_keeps_the_profile_out(
    conn: sqlite3.Connection,
) -> None:
    w = wt()
    home = w.exercise_catalog(["elasticos"], "costas")
    keys = {e["key"] for e in home["exercises"]}
    assert keys == {"remada_baixa_polia"}  # bands only: the low row is the back exercise
    assert all(e["equipment"] for e in home["exercises"])
    assert len(w.exercise_catalog()["exercises"]) >= 100
    assert w.exercise_catalog(muscle="biceps")["summary"].endswith("exercício(s).")
    with pytest.raises(WorkoutError, match="muscle"):
        w.exercise_catalog(muscle="asa")
    g = w.training_guidelines()
    assert "Pelland" in g["text"] and g["numbers"]["frequency"]["min_per_week"] == 2

    w.set_training_profile("ana", goal="saude", restrictions="hérnia de disco")
    w.set_workout_plan("ana", [{"weekday": 0, "exercises": [ex("prancha")]}])
    text = GranaTools(config.db_path(), lambda: TODAY).household_context()["text"]
    assert "hérnia" not in text and "saude" not in text and "Treino (plano semanal)" in text
