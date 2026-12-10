"""Every analysed exercise on synthetic sets (tests/workout_moves.py): a clean set raises no
alert and counts every rep; each fault raises exactly its own alert."""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

from grana_mcp.workout import analysis, catalog, plan, rules
from tests.workout_helpers import seed_people, wt
from tests.workout_moves import POSES, Move, frames

FAULTS: list[tuple[str, dict[str, float], set[str]]] = [
    ("flexao", {"bottom": 125}, {"descida_curta"}),
    ("flexao", {"top": 140}, {"extensao_incompleta"}),
    ("flexao", {"sag": 0.35}, {"quadril_fora_da_linha"}),
    ("agachamento", {"thigh1": 55}, {"agachou_pouco"}),
    ("agachamento", {"lean1": 65}, {"tronco_inclinado"}),
    ("agachamento", {"thigh0": 25, "shin0": 10}, {"extensao_incompleta"}),
    ("terra_romeno", {"thigh1": 60, "shin1": 20}, {"joelho_dobrando"}),
    ("terra_romeno", {"lean0": 30}, {"extensao_incompleta"}),
    ("elevacao_pelvica", {"rise1": 18}, {"subiu_pouco"}),
    ("desenvolvimento", {"top": 140}, {"extensao_incompleta"}),
    ("desenvolvimento", {"lean1": -15}, {"tronco_balancando"}),
    ("remada", {"lean1": 70}, {"tronco_balancando"}),
    ("remada", {"start": 130}, {"extensao_incompleta"}),
    ("supino", {"bottom": 125}, {"descida_curta"}),
    ("supino", {"top": 140}, {"extensao_incompleta"}),
    ("triceps_polia", {"bottom": 140}, {"extensao_incompleta"}),
    ("triceps_polia", {"swing": 35}, {"ombro_ajudando"}),
]


def run(m: Move, person_cm: float | None = None) -> dict[str, Any]:
    return analysis.analyze(m.exercise, frames(m), m.fps, m.width, m.height, None, person_cm)


def flags(out: dict[str, Any]) -> set[str]:
    return {f for r in out["reps"] for f in r["flags"]}


@pytest.mark.parametrize("exercise", sorted(POSES))
def test_a_clean_set_counts_every_rep_without_alerts(exercise: str) -> None:
    out = run(Move(exercise))
    assert len(out["reps"]) == 6
    assert flags(out) == set()
    ex = rules.get(exercise)
    assert ex is not None
    for r in out["reps"]:
        assert set(ex["metrics"]) <= set(r)  # each exercise measures what its rules read
        assert r["extension"] > r["flexion"]


@pytest.mark.parametrize(("exercise", "knobs", "expected"), FAULTS)
def test_each_fault_raises_exactly_its_alert(
    exercise: str, knobs: dict[str, float], expected: set[str]
) -> None:
    out = run(Move(exercise, knobs=knobs))
    assert len(out["reps"]) == 6
    assert flags(out) == expected


def test_every_rule_has_a_fault_test() -> None:
    covered = {(ex, f) for ex, _, exp in FAULTS for f in exp}
    for key in POSES:
        ex = rules.get(key)
        assert ex is not None
        for rule in ex["rules"]:
            assert (key, rule["key"]) in covered, f"{key}.{rule['key']} sem teste"


@pytest.mark.parametrize("exercise", sorted(POSES))
def test_the_ruler_measures_the_effort_half(exercise: str) -> None:
    out = run(Move(exercise), person_cm=175)
    for r in out["reps"]:
        assert r["wrist_travel_cm"] is not None and 3 < r["wrist_travel_cm"] < 120
        assert r["peak_velocity_ms"] is not None and 0.05 < r["peak_velocity_ms"] < 3
    # Without the legs there is no scale. An upper-body exercise is still analysed; a knee or
    # hip one can't be (its joint is in the legs) and says so.
    m = Move(exercise)
    legless = frames(m, legs_visibility=0.2)
    ex = rules.get(exercise)
    assert ex is not None
    if ex["joint"] == "elbow":
        cut = analysis.analyze(exercise, legless, m.fps, m.width, m.height, None, 175)
        assert all(r["wrist_travel_cm"] is None for r in cut["reps"])
    else:
        with pytest.raises(analysis.AnalysisError):
            analysis.analyze(exercise, legless, m.fps, m.width, m.height, None, 175)


def test_a_bent_start_is_read_upside_down() -> None:
    # The press starts with the elbow bent: the effort (going up) is the first half, and the
    # extension is measured at the turn, overhead.
    out = run(Move("desenvolvimento"))
    r = out["reps"][2]
    assert r["extension"] > 160 and r["flexion"] < 70
    assert r["ascent_deg"] > 90  # first half: from bent to straight


def test_words_follow_the_exercise() -> None:
    assert rules.words("flexao") == {
        "phases": ["descida", "embaixo", "subida"],
        "lift": 2,
        "track": "ombro",
        "angle": "Ângulo do cotovelo",
    }
    assert rules.words("rosca_halter")["phases"] == ["subida", "topo", "descida"]
    assert rules.words("agachamento")["angle"] == "Ângulo do joelho"
    assert "setup" in rules.filming("flexao") and "setup" not in rules.filming("rosca_halter")


def test_missing_joint_message_names_it() -> None:
    m = Move("agachamento")
    hidden = [[[p[0], p[1], 0.2] for p in f] for f in frames(m) if f]
    with pytest.raises(analysis.AnalysisError, match="Não deu para ver o joelho"):
        analysis.analyze("agachamento", list(hidden), m.fps, m.width, m.height)


def test_the_catalog_points_to_existing_analyses() -> None:
    by_analysis: dict[str, list[str]] = {}
    for key, item in catalog.exercises().items():
        if item.get("analysis"):
            assert rules.get(item["analysis"]) is not None, key
            by_analysis.setdefault(item["analysis"], []).append(key)
    bases = {k for k, ex in rules.exercises().items() if ex["base"] == k}
    assert bases == set(by_analysis)  # every analysis is reachable from the catalog
    assert {"flexao", "flexao_fechada", "flexao_inclinada", "flexao_pes_elevados"} <= set(
        by_analysis["flexao"]
    )


def test_a_plan_saved_before_an_analysis_existed_gets_it() -> None:
    conn: sqlite3.Connection = seed_people()
    try:
        conn.execute(
            "INSERT INTO workout_plan (person_id, weekday, day_name, position, exercise, "
            "analysis, sets, reps_min, reps_max, note, updated_at, updated_by, catalog_key) "
            "VALUES ('ana', 0, 'Push', 0, 'Flexão fechada', NULL, 3, 8, 12, NULL, 'x', 'ana', "
            "'flexao_fechada')"
        )
        days = plan.plans(conn)["ana"]
        assert days[0]["exercises"][0]["analysis"] == "flexao"
    finally:
        conn.close()


def test_a_filmed_pushup_is_stored_with_its_own_metrics() -> None:
    conn = seed_people()
    try:
        m = Move("flexao", knobs={"sag": 0.35})
        sent = [[[round(v, 4) for v in p] for p in f] for f in frames(m) if f]
        body = {"exercise": "flexao", "fps": m.fps, "width": m.width, "height": m.height,
                "frames": sent}  # fmt: skip
        out = wt().analyze_set(body)
        assert out["words"]["phases"] == ["descida", "embaixo", "subida"]
        assert {f["key"] for r in out["reps"] for f in r["flags"]} == {"quadril_fora_da_linha"}
        again = wt().workout_set_detail(out["id"])
        assert again["reps"][0]["body_line"] == out["reps"][0]["body_line"] > 15
        assert "body_line" in again["units"] and "shoulder_swing" not in again["units"]
        assert "shoulder_swing" not in again["reps"][0]  # not a push-up metric
        # Not on today's plan: no bonus, and the rosca's columns stay empty for a push-up.
        assert out["points"] == 0
        row = conn.execute(
            "SELECT shoulder_swing, metrics FROM workout_rep WHERE set_id = ? AND n = 1",
            (out["id"],),
        ).fetchone()
        assert row[0] is None and '"body_line"' in row[1]
    finally:
        conn.close()
