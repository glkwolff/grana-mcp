"""The measures registry (workout/measures.py): the single place a signal or metric lives."""

from __future__ import annotations

import pytest

from grana_mcp.workout import measures, rules
from tests.test_workout_rules import BASE


def test_every_metric_and_joint_comes_from_the_registry() -> None:
    assert tuple(measures.METRICS) == rules.METRICS
    assert set(rules.JOINTS) == {"elbow", "knee", "hip"}
    for m in measures.METRICS.values():
        assert m.unit and m.unit[0].islower()  # pt-BR text for the written report
    for s in measures.SIGNALS.values():
        assert set(s.points) <= set(measures.LANDMARKS)


def test_every_registered_metric_is_used_by_some_exercise() -> None:
    used = {m for ex in rules.exercises().values() for m in ex["metrics"]}
    assert used == set(measures.METRICS)


def test_names_cant_repeat() -> None:
    with pytest.raises(ValueError, match="repetida"):
        measures.metric("trunk_swing", "x")(lambda r: None)
    with pytest.raises(ValueError, match="nome repetido"):
        measures.signal("elbow", ("shoulder",))(lambda p: None)
    with pytest.raises(ValueError, match="pontos"):
        measures.signal("nariz", ("nose",))(lambda p: None)


def test_a_metric_says_what_the_exercise_must_declare() -> None:
    toml = BASE.replace(
        'view = "lateral"', 'view = "lateral"\nmetrics = ["flexion_gap", "trunk_swing"]'
    )
    with pytest.raises(ValueError, match="flexion_gap precisa de depth_ref"):
        rules.load(toml)
    ok = toml.replace('"trunk_swing"]', '"trunk_swing"]\ndepth_ref = 90')
    assert rules.load(ok)["ex"]["depth_ref"] == 90


def test_a_new_exercise_is_only_data() -> None:
    # Any joint and any registered metric, declared in TOML: no code of its own.
    toml = BASE.replace(
        'view = "lateral"',
        'view = "lateral"\njoint = "knee"\nstarts = "flexed"\nlift = "second"\n'
        'track = "hip"\nmetrics = ["trunk_lean", "knee_bend"]',
    ).replace('metric = "trunk_swing"', 'metric = "knee_bend"')
    ex = rules.load(toml)["ex"]
    assert (ex["joint"], ex["metrics"]) == ("knee", ["trunk_lean", "knee_bend"])
    with pytest.raises(ValueError, match="joint deve ser"):
        rules.load(toml.replace('joint = "knee"', 'joint = "pescoço"'))
