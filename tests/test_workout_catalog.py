from __future__ import annotations

import json
import tomllib
from importlib import resources
from pathlib import Path

from grana_mcp.workout import catalog

ROOT = Path(__file__).resolve().parent.parent


def test_catalog_is_complete_and_curated() -> None:
    items = catalog.exercises()
    raw = json.loads(resources.files("grana_mcp.workout").joinpath("catalog.json").read_text())
    keys = [e["key"] for e in raw["exercises"]]
    assert len(keys) == len(set(keys)) >= 100
    curation = tomllib.loads((ROOT / "scripts" / "catalog_curation.toml").read_text("utf-8"))
    assert {c["key"] for c in curation.values()} == set(keys)  # catalog.json is up to date
    for e in items.values():
        assert e["equipment"] and all(set(o) <= set(catalog.EQUIPMENT) for o in e["equipment"])
        assert e["mechanic"] in ("multiarticular", "isolado")
        assert e["level"] in ("iniciante", "intermediario", "avancado")
        assert e["primary"] and set(e["primary"] + e["secondary"]) <= set(catalog.muscles())
        assert e["key"].isascii() and e["key"] == e["key"].lower() and " " not in e["key"]
        assert e["name"][0].isupper() and e["name"] != e["source_id"].replace("_", " ")
    # pt-BR names, not the source's English ones
    assert items["supino_reto_barra"]["name"] == "Supino reto com barra"
    assert items["rosca_halter"]["analysis"] == "rosca_halter"
    assert sum("analysis" in e for e in items.values()) == 46  # tests/test_workout_moves.py
    # every major group in the guidelines has exercises for it
    for muscles in catalog.groups().values():
        assert any(set(muscles) & set(e["primary"]) for e in items.values())


def test_equipment_and_lookup() -> None:
    goblet = catalog.exercises()["agachamento_goblet"]
    assert catalog.can_do(goblet, catalog.available(["halteres"]))
    assert catalog.can_do(goblet, catalog.available(["kettlebell"]))
    assert not catalog.can_do(goblet, catalog.available(["elasticos"]))
    assert catalog.can_do(catalog.exercises()["flexao"], catalog.available([]))  # body weight
    assert catalog.available(["academia"]) == set(catalog.EQUIPMENT)
    assert catalog.find("  supino reto COM barra ") == catalog.exercises()["supino_reto_barra"]
    assert catalog.find("LEG_PRESS") == catalog.exercises()["leg_press"]
    assert catalog.find("supino") is None
    assert "ACSM 2026" in catalog.guidelines_text()
    assert catalog.guidelines()["volume"]["min_sets"] == 4
