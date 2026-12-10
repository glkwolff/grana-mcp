"""scripts/workout_eval.py on a synthetic database of labelled sets."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from grana_mcp import config
from tests.workout_helpers import seed_people, wt
from tests.workout_synth import Curl, payload

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("workout_eval", ROOT / "scripts" / "workout_eval.py")
assert _spec and _spec.loader
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)


@pytest.fixture
def labelled() -> None:
    seed_people().close()
    w = wt(actor="ana")
    for curl, label in [
        (Curl(extension=150), "ruim"),  # bad, but within the extension threshold: a miss
        # (first: after three "boa" sets her own reference would take over)
        (Curl(), "boa"),
        (Curl(seed=2), "boa"),
        (Curl(trunk_lean=6), "boa"),
        (Curl(shoulder_forward=40), "roubei"),
        (Curl(trunk_lean=18), "roubei"),
        (Curl(), "nao_sei"),  # left out
    ]:
        w.label_set(w.analyze_set(payload(curl))["id"], label)
    w.analyze_set(payload(Curl()))  # unlabelled: left out


def test_report_on_labelled_sets(labelled: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert ev.main([]) == 0
    out = capsys.readouterr().out
    assert "Séries rotuladas: 6 (ruim/roubei: 3, boa: 3)" in out
    assert "Amostra pequena" in out
    rows = {line.split()[0]: line.split()[1:] for line in out.splitlines()[3:]}
    assert rows["ombro_ajudando"] == ["25", "100%", "33%", "0%"]
    assert rows["tronco_balancando"] == ["10", "100%", "33%", "0%"]
    assert rows["extensao_incompleta"] == ["15", "—", "0%", "0%"]
    assert rows["qualquer"] == ["alerta", "100%", "67%", "0%"]


def test_trying_other_thresholds(labelled: None, capsys: pytest.CaptureFixture[str]) -> None:
    ev.main(["--set", "extensao_incompleta=5", "--db", str(config.db_path())])
    rows = {line.split()[0]: line.split()[1:] for line in capsys.readouterr().out.splitlines()[3:]}
    # A tighter limit catches the "ruim" set now.
    assert rows["extensao_incompleta"][0] == "5" and rows["extensao_incompleta"][3] == "0%"
    assert rows["qualquer"][2] == "100%"
    ev.main(["--set", "tronco_balancando=1"])
    rows = {line.split()[0]: line.split()[1:] for line in capsys.readouterr().out.splitlines()[3:]}
    assert rows["tronco_balancando"][3] != "0%"  # too tight: false alarms on good sets


def test_bad_arguments(labelled: None, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="alerta desconhecido"):
        ev.main(["--set", "joelho=3"])
    with pytest.raises(SystemExit, match="limite inválido"):
        ev.main(["--set", "ombro_ajudando=muito"])
    with pytest.raises(SystemExit, match="sem análise"):
        ev.main(["--exercise", "prancha"])
    with pytest.raises(SystemExit, match="não encontrado"):
        ev.main(["--db", str(tmp_path / "x.sqlite")])


def test_empty_database(capsys: pytest.CaptureFixture[str]) -> None:
    seed_people().close()
    ev.main([])
    assert "—" in capsys.readouterr().out


def test_other_exercises_are_evaluated_from_their_own_metrics(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from tests.workout_moves import Move, frames

    seed_people().close()
    w = wt(actor="ana")
    cases: list[tuple[dict[str, float], str]] = [
        ({}, "boa"),
        ({"sag": 0.35}, "ruim"),
        ({"bottom": 125}, "ruim"),
    ]
    for knobs, label in cases:
        m = Move("flexao", knobs=knobs)
        sent = [[[round(v, 4) for v in p] for p in f] for f in frames(m) if f]
        body = {"exercise": "flexao", "fps": m.fps, "width": m.width, "height": m.height,
                "frames": sent}  # fmt: skip
        w.label_set(w.analyze_set(body)["id"], label)
    assert ev.main(["--exercise", "flexao"]) == 0
    rows = {line.split()[0]: line.split()[1:] for line in capsys.readouterr().out.splitlines()[3:]}
    # body_line and flexion_gap come from the JSON metrics (v26): each catches its bad set.
    assert rows["quadril_fora_da_linha"][1:] == ["100%", "50%", "0%"]
    assert rows["descida_curta"][1:] == ["100%", "50%", "0%"]
    assert rows["qualquer"][1:] == ["100%", "100%", "0%"]
