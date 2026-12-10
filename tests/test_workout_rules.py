"""The rules in workout/exercises.toml: what may and may not become an alert."""

from __future__ import annotations

import re

import pytest

from grana_mcp.workout import catalog, rules

# Evidence guard (guidelines.md, "O que não vira alerta"): rep tempo and grip width are
# information at most, never an alert condition.
FORBIDDEN = re.compile(
    r"duration|tempo|second|ascent|descent|eccentric|concentric|speed|velocity|grip|pegada|"
    r"largura|width|cadenc",
    re.IGNORECASE,
)


def test_no_rule_flags_tempo_or_grip_width() -> None:
    for key, ex in rules.exercises().items():
        for rule in ex.get("rules", []):
            assert not FORBIDDEN.search(rule["metric"]), f"{key}.{rule['key']}: {rule['metric']}"
            assert not FORBIDDEN.search(rule["key"]), f"{key}.{rule['key']}"


def test_the_guard_catches_what_it_should() -> None:
    for metric in ("ascent_seconds", "descent_duration", "grip_width", "tempo_ratio"):
        assert FORBIDDEN.search(metric)
    for metric in ("extension_gap", "shoulder_swing", "trunk_swing"):
        assert not FORBIDDEN.search(metric)


def test_guidelines_say_why() -> None:
    text = catalog.guidelines_text()
    assert "O que não vira alerta" in text
    assert "25601394" in text and "20543740" in text


BASE = """
[ex]
name = "Ex"
rules_version = 1
view = "lateral"
[ex.camera]
side_max = 0.25
front_min = 0.7
[[ex.rules]]
key = "a"
metric = "trunk_swing"
above = 1
text = "t"
priority = 1
tip = "faça assim"
"""


def test_exercises_toml_is_checked_on_load() -> None:
    assert rules.load(BASE)["ex"]["view"] == "lateral"
    bad = {
        'view = "lateral"': 'view = "cima"',
        "side_max = 0.25": "side_max = 0.9",
        'key = "a"': 'chave = "a"',
        "rules_version = 1\n": "",
    }
    for old, new in bad.items():
        with pytest.raises(ValueError, match=r"exercises\.toml"):
            rules.load(BASE.replace(old, new))
    twice = BASE + BASE[BASE.index("[[ex.rules]]") :]
    with pytest.raises(ValueError, match="repetida"):
        rules.load(twice)
    assert set(rules.exercises()) >= {"rosca_halter"}


VARIANT = """
[ex_roubada]
inherits = "ex"
name = "Ex roubada"
ignores = ["a"]
"""


def test_variants_inherit_and_switch_rules_off() -> None:
    got = rules.load(BASE + VARIANT)
    assert got["ex_roubada"]["rules"] == [] and got["ex_roubada"]["view"] == "lateral"
    assert got["ex_roubada"]["base"] == "ex" and got["ex"]["base"] == "ex"
    assert got["ex"]["rules"][0]["key"] == "a"  # the base is untouched
    real = rules.get("rosca_halter_roubada")
    assert real is not None
    assert [r["key"] for r in real["rules"]] == ["extensao_incompleta"]
    assert real["camera"] == rules.exercises()["rosca_halter"]["camera"]
    assert rules.variants("rosca_halter") == ["rosca_halter_roubada"]
    assert rules.base_of("rosca_halter_roubada") == "rosca_halter"
    assert rules.base_of("rosca_halter") == "rosca_halter"
    assert rules.base_of("prancha") == "prancha"  # unknown: its own base


@pytest.mark.parametrize(
    ("variant", "message"),
    [
        (VARIANT.replace('inherits = "ex"', 'inherits = "nada"'), "não existe"),
        (VARIANT.replace('["a"]', '["b"]'), "regra inexistente: b"),
        (VARIANT + '\n[ex_dupla]\ninherits = "ex_roubada"\n', "um nível só"),
        (VARIANT.replace('name = "Ex roubada"', "rules_version = 2"), "não pode ter"),
    ],
)
def test_bad_variants_fail_on_load(variant: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        rules.load(BASE + variant)


def rule(key: str, priority: int) -> dict[str, object]:
    return {
        "key": key,
        "metric": key,
        "above": 1,
        "text": key,
        "priority": priority,
        "tip": f"dica {key}",
    }


def reps_with(*flag_lists: list[str]) -> list[dict[str, object]]:
    return [{"flags": f} for f in flag_lists]


def test_next_session_tips() -> None:
    rs = [rule("a", 1), rule("b", 3), rule("c", 2), rule("d", 1)]
    # a: 4 reps x 1 = 4; b: 1 x 3 = 3; c: 2 x 2 = 4 (tie with a: file order); d: 1 x 1 = 1
    reps = reps_with(["a", "c"], ["a", "c"], ["a"], ["a", "b", "d"], [])
    assert rules.next_session_tips(reps, rs) == ["dica a", "dica c", "dica b"]  # at most 3
    assert rules.next_session_tips(reps_with([], []), rs) == []
    assert rules.next_session_tips([], rs) == []
    # A rule left out of the list (ignored by a variant) never becomes a tip.
    assert rules.next_session_tips(reps_with(["a"], ["b"]), [rule("b", 1)]) == ["dica b"]
