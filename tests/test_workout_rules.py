"""The rules in workout/exercises.toml: what may and may not become an alert."""

from __future__ import annotations

import re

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
