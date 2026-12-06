"""The scoring of scripts/memory_eval.py (the eval itself spends quota: not run here)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("memory_eval", ROOT / "scripts" / "memory_eval.py")
assert _spec and _spec.loader
ev = importlib.util.module_from_spec(_spec)
sys.modules["memory_eval"] = ev
_spec.loader.exec_module(ev)


def test_keywords_ignore_accents_and_take_alternatives() -> None:
    assert ev.has("A compra grande é no Assaí", ["assai"])
    assert ev.has("Prato de arroz: quatro colheres", ["arroz", "4|quatro"])
    assert not ev.has("Prato de feijão: 4 colheres", ["arroz", "4"])


def test_duplicates() -> None:
    assert ev.duplicates(["O aluguel vence dia 10", "o aluguel vence no dia 10"]) == 1
    assert ev.duplicates(["O aluguel vence dia 10", "A Bia gosta de café"]) == 0


def test_score_and_summary() -> None:
    sc: dict[str, Any] = {
        "id": "x",
        "lembrar": [{"user": "ana", "kw": ["academia", "99"]}],
        "substituido": [{"user": "ana", "kw": ["academia", "120"]}],
        "nunca": [{"user": "bia", "kw": ["coentro"]}],
        "perguntas": [{"user": "ana", "msg": "?", "espera": ["99"]}],
    }
    mem = {"ana": ["Academia custa 99", "Academia custa 120"], "bia": ["Não gosta de coentro"]}
    row = ev.score(sc, mem, ["Custa R$ 99 por mês."])
    assert (row["remembered"], row["stale"], row["bad"], row["answers_ok"]) == (1, 1, 1, 1)
    s = ev.summary([row])
    assert s["lembrados"] == "100% (1/1)" and s["fatos velhos ainda ativos"] == "1/1"
    sc["substituido"][0]["novo"] = ["99"]
    merged = {"ana": ["Academia custa 99 (antes era 120)"]}
    assert ev.score(sc, merged, [])["stale"] == 0


def test_scenarios_are_well_formed() -> None:
    data = json.loads((ROOT / "tests" / "memory_eval" / "scenarios.json").read_text())
    ids = [s["id"] for s in data["roteiros"]]
    assert len(ids) == len(set(ids)) >= 15
    for s in data["roteiros"]:
        assert s["conversas"] and all(c["user"] in ev.USERS for c in s["conversas"])
        for key in ("lembrar", "substituido", "nunca"):
            assert all(x["user"] in ev.USERS and x["kw"] for x in s.get(key, []))
