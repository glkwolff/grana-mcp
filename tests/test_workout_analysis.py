from __future__ import annotations

import math
from typing import Any

import pytest

from grana_mcp.workout import analysis, geometry, reps, rules, smooth
from grana_mcp.workout.analysis import AnalysisError
from tests.workout_synth import Curl, frames, payload


def run(c: Curl, ref: float | None = None) -> dict[str, Any]:
    return analysis.analyze("rosca_halter", frames(c), c.fps, c.width, c.height, ref)


def flags(result: dict[str, Any]) -> set[str]:
    return {f for r in result["reps"] for f in r["flags"]}


def test_geometry() -> None:
    assert geometry.joint_angle((1, 0), (0, 0), (0, 1)) == pytest.approx(90)
    assert geometry.joint_angle((-1, 0), (0, 0), (1, 0)) == pytest.approx(180)
    assert geometry.joint_angle((0, 0), (0, 0), (1, 0)) is None
    assert geometry.tilt((0, 10), (0, 0)) == pytest.approx(0)  # upright (y grows down)
    assert geometry.tilt((0, 10), (10, 0)) == pytest.approx(45)
    assert geometry.tilt((0, 0), (0, 0)) is None


def test_smoothing() -> None:
    assert smooth.fill_gaps([1.0, None, None, 4.0], 2) == [1.0, 2.0, 3.0, 4.0]
    assert smooth.fill_gaps([1.0, None, None, 4.0], 1) == [1.0, None, None, 4.0]
    assert smooth.fill_gaps([None, 2.0, None], 3) == [None, 2.0, None]  # needs both sides
    assert smooth.moving_average([0.0, 3.0, None, 6.0], 3) == [1.5, 1.5, None, 6.0]
    assert smooth.segments([None, 1.0, 2.0, None, 3.0]) == [(1, 3), (4, 5)]


def test_reps_need_real_travel_and_time() -> None:
    wave = [90 + 60 * math.cos(2 * math.pi * i / 20) for i in range(61)]  # 3 full cycles
    assert len(reps.find_reps(wave, 30, 4)) == 3
    assert reps.find_reps(wave, 130, 4) == []  # never travels that far
    assert reps.find_reps(wave, 30, 21) == []  # too quick
    jitter = [150.0 + (5 if i % 2 else -5) for i in range(100)]
    assert reps.find_reps(jitter, 30, 4) == []
    assert reps.turning_points([], 30) == []


@pytest.mark.parametrize(
    ("curl", "expected"),
    [
        (Curl(), set()),
        (Curl(extension=130), {"extensao_incompleta"}),  # (a) not lowering all the way
        (Curl(shoulder_forward=40), {"ombro_ajudando"}),  # (b) the shoulder lifts
        (Curl(trunk_lean=18), {"tronco_balancando"}),  # (c) swinging the trunk
        (Curl(width=720, height=1280), set()),  # (d) portrait video
        (Curl(drop=0.1), set()),  # a few frames without pose
        (Curl(fps=30), set()),
        (Curl(period=1.0), set()),  # fast reps
    ],
)
def test_each_variant_raises_exactly_its_flag(curl: Curl, expected: set[str]) -> None:
    result = run(curl)
    assert len(result["reps"]) == curl.reps
    assert result["side"] == "direito" and result["rules_version"] == 1
    assert flags(result) == expected
    if expected:  # every rep, not just one
        assert all(r["flags"] for r in result["reps"])


def test_personal_reference_replaces_the_default() -> None:
    assert flags(run(Curl(extension=130), ref=135)) == set()
    assert run(Curl(), ref=150)["extension_ref"] == 150


@pytest.mark.parametrize(
    ("curl", "message"),
    [
        (Curl(turn=90), "Filme de lado"),
        (Curl(drop=0.45), "sumiu em"),
        (Curl(drop=1.0), "Não encontrei ninguém"),
        (Curl(extension=60), "Não encontrei repetições"),  # the arm barely moves
    ],
)
def test_videos_that_cannot_be_analysed(curl: Curl, message: str) -> None:
    with pytest.raises(AnalysisError, match=message):
        run(curl)


def test_an_arm_that_cannot_be_seen() -> None:
    hidden = [[[p[0], p[1], 0.2] for p in f] for f in frames(Curl()) if f]
    with pytest.raises(AnalysisError, match="Não deu para ver o braço"):
        analysis.analyze("rosca_halter", list(hidden), 15, 1280, 720)


def test_validate_accepts_what_the_phone_sends() -> None:
    ex, got, fps, w, h = analysis.validate(payload(Curl()))
    assert (ex, fps, w, h) == ("rosca_halter", 15.0, 1280, 720) and len(got) == (8 * 2 + 1) * 15


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"exercise": "prancha"}, "exercise"),
        ({"fps": 60}, "fps"),
        ({"fps": True}, "fps"),
        ({"fps": float("nan")}, "fps"),
        ({"width": 0}, "width"),
        ({"height": 1.5}, "width"),
        ({"frames": []}, "frames"),
        ({"frames": [None] * 1801}, "frames"),
        ({"frames": [[[0.5, 0.5, 1]] * 11]}, r"frames\[0\]"),
        ({"frames": [[[0.5, 0.5, 2]] * 12]}, r"frames\[0\]"),
        ({"frames": [[[0.5, "x", 1]] * 12]}, r"frames\[0\]"),
        ({"frames": [None, [[9, 0.5, 1]] * 12]}, r"frames\[1\]"),
        ({"video": "..."}, "campos desconhecidos"),
    ],
)
def test_validate_is_strict(change: dict[str, Any], message: str) -> None:
    body = {**payload(Curl(reps=1)), **change}
    with pytest.raises(AnalysisError, match=message):
        analysis.validate(body)
    with pytest.raises(AnalysisError, match="corpo"):
        analysis.validate([body])


def test_rules_engine() -> None:
    ex = rules.get("rosca_halter")
    assert ex is not None and rules.get("prancha") is None
    assert rules.flags({"shoulder_swing": 30, "trunk_swing": None}, ex["rules"]) == [
        "ombro_ajudando"
    ]
    assert "cotovelo" in rules.text("rosca_halter", "ombro_ajudando")
    assert rules.text("rosca_halter", "outra") == "outra"


def test_camera_ratio_follows_the_body_turn() -> None:
    def ratio(turn: float) -> float:
        c = Curl(turn=turn)
        got = analysis.camera_ratio(frames(c), c.width, c.height)
        assert got is not None
        return got

    assert ratio(0) < 0.1 < 0.3 < ratio(30) < ratio(45) < 0.7 < ratio(90)
    assert analysis.camera_ratio([None, None], 1280, 720) is None


@pytest.mark.parametrize(
    ("turn", "message"),
    [
        (0, None),
        (10, None),
        (45, "Parece que o celular ficou na diagonal. Deixe bem de lado e grave de novo."),
        (90, "Filme de lado: de frente"),
    ],
)
def test_a_side_view_exercise_refuses_diagonal_and_front(turn: float, message: str | None) -> None:
    if message is None:
        assert len(run(Curl(turn=turn))["reps"]) == 8
    else:
        with pytest.raises(AnalysisError, match=message):
            run(Curl(turn=turn))


def test_a_front_view_exercise_wants_the_opposite() -> None:
    front = {**rules.exercises()["rosca_halter"], "view": "frontal"}
    back = {**front, "view": "costas"}

    def ratio(turn: float) -> float | None:
        c = Curl(turn=turn)
        return analysis.camera_ratio(frames(c), c.width, c.height)

    assert analysis.camera_problem(front, ratio(90)) is None
    assert analysis.camera_problem(front, ratio(0)) == (
        "Filme de frente: de lado não dá para ver esse movimento."
    )
    assert "Deixe bem de frente" in (analysis.camera_problem(front, ratio(45)) or "")
    assert "Filme de costas" in (analysis.camera_problem(back, ratio(0)) or "")
    assert analysis.camera_problem(front, None) is None


def test_filming_hint_comes_from_the_view() -> None:
    assert rules.filming("rosca_halter") == {
        "view": "lateral",
        "hint": "Filme de lado, com o corpo inteiro no quadro e boa luz.",
    }


def test_a_declared_variant_does_not_flag_what_it_ignores() -> None:
    c = Curl(shoulder_forward=40, trunk_lean=18)
    base = analysis.analyze("rosca_halter", frames(c), c.fps, c.width, c.height)
    cheat = analysis.analyze("rosca_halter_roubada", frames(c), c.fps, c.width, c.height)
    assert flags(base) == {"ombro_ajudando", "tronco_balancando"}
    assert flags(cheat) == set() and cheat["exercise"] == "rosca_halter_roubada"
    lazy = Curl(extension=130, shoulder_forward=40)  # what it doesn't ignore still flags
    got = analysis.analyze("rosca_halter_roubada", frames(lazy), 15, lazy.width, lazy.height)
    assert flags(got) == {"extensao_incompleta"}


def test_series_for_the_chart() -> None:
    result = run(Curl())
    s = result["series"]
    assert 0 < len(s["t_ms"]) == len(s["angle"]) <= analysis.MAX_SERIES
    assert all(a < b for a, b in zip(s["t_ms"], s["t_ms"][1:], strict=False))
    assert 40 < min(s["angle"]) < max(s["angle"]) < 175
    long = Curl(reps=25, fps=30)  # 1530 frames: downsampled
    s = run(long)["series"]
    assert len(s["t_ms"]) == analysis.MAX_SERIES
    assert s["t_ms"][0] == 0 and s["t_ms"][-1] == round((long.reps * long.period + 1) * 1000) - 33
    assert all(a < b for a, b in zip(s["t_ms"], s["t_ms"][1:], strict=False))
    gaps = analysis.series([None, 10.0, None, 30.0], 10)
    assert gaps == {"t_ms": [100, 300], "angle": [10.0, 30.0]}


def test_phases_split_a_rep() -> None:
    # 1 frame per second; a phase runs from its first frame to the next phase's first frame.
    # Base: 3 frames before lifting + 1 after lowering; lifting 1; top 2; lowering 3.
    angle = [160, 160, 160, 120, 50, 50, 50, 90, 130, 160, 160]
    p = analysis.phases([float(v) for v in angle], 0, 5, 10, 1)
    assert (p["base_s"], p["ascent_s"], p["top_s"], p["descent_s"]) == (4, 1, 2, 3)
    assert (p["ascent_deg"], p["descent_deg"]) == (110, 110)


def test_phases_of_a_filmed_set() -> None:
    out = run(Curl())
    for r in out["reps"]:
        total = r["base_s"] + r["ascent_s"] + r["top_s"] + r["descent_s"]
        assert total == pytest.approx(r["end"] - r["start"], abs=0.15)
        assert r["ascent_s"] == pytest.approx(r["descent_s"], abs=0.15)  # a symmetric wave
        assert 100 < r["ascent_deg"] <= 125
    # Phases are never a rule metric: they can't raise a flag.
    metrics = {rule["metric"] for ex in rules.exercises().values() for rule in ex["rules"]}
    assert not metrics & {"base_s", "ascent_s", "top_s", "descent_s", "ascent_deg", "descent_deg"}


# --- Ruler (C1): cm and m/s from the person's height, informative only ---

TALL = 175.0  # cm


def ruler_run(c: Curl, person_cm: float | None = TALL) -> dict[str, Any]:
    return analysis.analyze("rosca_halter", frames(c), c.fps, c.width, c.height, None, person_cm)


def test_the_ruler_recovers_a_known_scale() -> None:
    # A clean side view of someone 175 cm tall drawn at 3 px/cm: the forearm (0.146 H) turns
    # 120° about the elbow at a cosine pace, 2 s per rep.
    c = Curl(body_cm=TALL, px_per_cm=3.0, shoulder_forward=0, trunk_lean=0, noise=0.0005)
    out = ruler_run(c)
    fore_cm = 0.146 * TALL
    travel = 2 * fore_cm * math.sin(math.radians(120) / 2)  # chord, ~44 cm
    peak = fore_cm / 100 * math.radians(120) * math.pi / c.period  # m/s, ~0.84
    assert len(out["reps"]) == 8
    for r in out["reps"]:
        assert r["wrist_travel_cm"] == pytest.approx(travel, rel=0.08)
        assert r["peak_velocity_ms"] == pytest.approx(peak, rel=0.1)
    assert out["velocity_loss_pct"] is not None and out["velocity_loss_pct"] < 10
    # Same body drawn at another zoom: same centimetres.
    zoomed = ruler_run(Curl(body_cm=TALL, px_per_cm=2.0, shoulder_forward=0, trunk_lean=0,
                            noise=0.0005))  # fmt: skip
    assert zoomed["reps"][3]["wrist_travel_cm"] == pytest.approx(
        out["reps"][3]["wrist_travel_cm"], rel=0.05
    )


def test_a_wrong_height_scales_the_ruler() -> None:
    c = Curl(body_cm=TALL, shoulder_forward=0, trunk_lean=0)
    right = ruler_run(c)["reps"][2]["wrist_travel_cm"]
    double = ruler_run(c, 2 * TALL)["reps"][2]["wrist_travel_cm"]
    assert double == pytest.approx(right * 2, rel=0.02)


@pytest.mark.parametrize(
    ("curl", "person_cm"),
    [
        (Curl(body_cm=TALL), None),  # no height
        (Curl(body_cm=TALL, legs_visibility=0.2), TALL),  # legs cut off
    ],
)
def test_no_ruler_without_height_or_whole_body(curl: Curl, person_cm: float | None) -> None:
    out = ruler_run(curl, person_cm)
    assert out["reps"], "the analysis itself still works"
    assert all(r["wrist_travel_cm"] is None and r["peak_velocity_ms"] is None for r in out["reps"])
    assert out["velocity_loss_pct"] is None


def test_no_ruler_unless_filmed_from_the_side() -> None:
    # Only the side view keeps the segments at full length; at or above side_max (diagonal,
    # front, back: what a front-view exercise accepts) there is no scale. The rosca itself
    # refuses those videos before the ruler, so the check is called directly.
    f = frames(Curl(body_cm=TALL))
    assert analysis._ruler_scale(f, 1, 1280, 720, TALL, 0.0, 0.25) is not None
    assert analysis._ruler_scale(f, 1, 1280, 720, TALL, 0.3, 0.25) is None
    assert analysis._ruler_scale(f, 1, 1280, 720, TALL, None, 0.25) is None


def test_velocity_loss() -> None:
    def reps(*v: float | None) -> list[dict[str, Any]]:
        return [{"peak_velocity_ms": x} for x in v]

    assert analysis.velocity_loss(reps(0.8, 1.0, 0.9, 0.6)) == 40.0  # best 1.0, last 0.6
    assert analysis.velocity_loss(reps(1.0, 1.0)) == 0.0
    assert analysis.velocity_loss(reps(0.9)) is None  # one rep
    assert analysis.velocity_loss(reps(0.9, None)) is None  # last rep not measured
    assert analysis.velocity_loss(reps(None, None)) is None


def test_the_ruler_is_never_a_rule_metric() -> None:
    metrics = {rule["metric"] for ex in rules.exercises().values() for rule in ex["rules"]}
    assert not metrics & {*analysis.RULER, "velocity_loss_pct"}
