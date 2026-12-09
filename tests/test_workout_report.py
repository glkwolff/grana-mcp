"""C2: the written report of a filmed set (model reads only that person's metrics)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from grana_mcp import config
from grana_mcp.server import REPORT_ENV, build_server
from grana_mcp.web import claude_runner as cr
from grana_mcp.web.app import create_app
from grana_mcp.web.limits import ChatLimits
from grana_mcp.workout import sets
from grana_mcp.workout.store import WorkoutError
from tests.test_workout_sets import SENTINEL, body, headers
from tests.workout_helpers import TODAY, seed_people, wt

FAKE = """#!{python}
import json, sys
args = sys.argv[1:]
sys.stdin.read()
with open(__file__ + ".log", "a") as log:
    log.write(json.dumps(args) + "\\n")
report = {report!r}
if report is None:
    print(json.dumps({{"type": "result", "subtype": "error_during_execution", "is_error": True}}))
else:
    print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": "",
        "structured_output": {{"report": report}}, "usage": {{"input_tokens": 50}}}}))
"""


def fake(tmp_path: Path, report: str | None) -> Path:
    path = tmp_path / "claude"
    path.write_text(FAKE.format(python=sys.executable, report=report))
    path.chmod(0o755)
    return path


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    c = seed_people()
    yield c
    c.close()


def tools(env: str | None, monkeypatch: pytest.MonkeyPatch) -> set[str]:
    if env:
        monkeypatch.setenv(REPORT_ENV, env)
    server = build_server(config.db_path(), lambda: TODAY)
    return {t.name for t in asyncio.run(server.list_tools())}


def test_report_tools_only_in_a_report_run(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert "workout_set_detail" not in tools(None, monkeypatch)  # never in the chat
    assert tools("1", monkeypatch) == {"workout_set_detail", "training_guidelines"}


def test_set_detail_is_the_persons_own(conn: sqlite3.Connection) -> None:
    set_id = wt().analyze_set(body())["id"]
    detail = wt().workout_set_detail(set_id)
    assert detail["exercise"] == "Rosca com halteres" and detail["alerts_calibrating"] is True
    assert {"ascent_s", "descent_s", "ascent_deg"} <= set(detail["reps"][0])
    # C1: the ruler goes with its units (null here: no height in the diet profile).
    assert {"wrist_travel_cm", "peak_velocity_ms"} <= set(detail["reps"][0])
    assert {"wrist_travel_cm", "peak_velocity_ms", "velocity_loss_pct"} <= set(detail["units"])
    assert detail["velocity_loss_pct"] is None
    assert str(SENTINEL) not in json.dumps(detail)  # no landmark ever
    with pytest.raises(WorkoutError, match="série não encontrada"):
        wt(actor="bia").workout_set_detail(set_id)


def test_variant_detail_lists_what_it_ignores(conn: sqlite3.Connection) -> None:
    set_id = wt().analyze_set({**body(), "exercise": "rosca_halter_roubada"})["id"]
    ignored = wt().workout_set_detail(set_id)["ignored_by_variant"]
    assert [i["key"] for i in ignored] == ["ombro_ajudando", "tronco_balancando"]


def test_report_command_is_locked_down(tmp_path: Path) -> None:
    cfg = cr.RunnerConfig(claude_bin="claude", workdir=tmp_path)
    cmd = cr.report_command(cfg, "ana")
    assert cmd[cmd.index("--tools") + 1] == ""
    assert {"--strict-mcp-config", "--no-session-persistence"} <= set(cmd)
    assert cmd[cmd.index("--allowedTools") + 1] == (
        "mcp__grana__workout_set_detail,mcp__grana__training_guidelines"
    )
    conf = json.loads(Path(cmd[cmd.index("--mcp-config") + 1]).read_text())
    env = conf["mcpServers"]["grana"]["env"]
    assert env["GRANA_ACTOR"] == "ana" and env[REPORT_ENV] == "1"
    assert "GRANA_CHAT_DEVICE" not in env


def wait_report(client: TestClient, who: dict[str, str], set_id: int) -> dict[str, Any]:
    for _ in range(100):
        page = client.get("/api/workout", headers=who).json()
        item = next(s for s in page["my_sets"] if s["id"] == set_id)
        if item["report_state"] != "gerando":
            return dict(item)
        time.sleep(0.05)
    raise AssertionError("report never finished")


def test_report_end_to_end(conn: sqlite3.Connection, tmp_path: Path) -> None:
    claude = fake(tmp_path, "Série boa.\n\n**Alertas:** nenhum")
    app = create_app(cr.RunnerConfig(claude_bin=str(claude), workdir=tmp_path / "w"))
    ana, bia = headers("ana"), headers("bia")
    with TestClient(app) as client:
        set_id = client.post("/api/workout/analyze", json=body(), headers=ana).json()["set"]["id"]
        # Someone else's set answers like a missing one, and starts nothing.
        r = client.post("/api/workout/set/report", json={"id": set_id}, headers=bia)
        assert r.status_code == 400 and r.json()["error"] == "série não encontrada"
        r = client.post("/api/workout/set/report", json={"id": set_id}, headers=ana)
        assert r.status_code == 200
        item = wait_report(client, ana, set_id)
    assert item["report_state"] == "pronto" and item["report"].startswith("Série boa.")
    args = json.loads(Path(f"{claude}.log").read_text().splitlines()[-1])
    assert args[args.index("--tools") + 1] == ""
    kinds = [k for (k,) in conn.execute("SELECT kind FROM chat_usage")]
    assert kinds == ["treino"]


def test_a_failed_report_says_so(conn: sqlite3.Connection, tmp_path: Path) -> None:
    app = create_app(cr.RunnerConfig(claude_bin=str(fake(tmp_path, None)), workdir=tmp_path))
    ana = headers("ana")
    with TestClient(app) as client:
        set_id = client.post("/api/workout/analyze", json=body(), headers=ana).json()["set"]["id"]
        client.post("/api/workout/set/report", json={"id": set_id}, headers=ana)
        item = wait_report(client, ana, set_id)
    assert item["report_state"] == "erro" and item["report"] is None


def test_one_report_at_a_time_and_lost_ones_expire(conn: sqlite3.Connection) -> None:
    w = wt()
    set_id = w.analyze_set(body())["id"]
    w.start_report(set_id)
    with pytest.raises(WorkoutError, match="já está sendo escrito"):
        w.start_report(set_id)
    conn.execute(
        "UPDATE workout_set SET report_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (set_id,)
    )
    conn.commit()
    pid = conn.execute("SELECT person_id FROM workout_set WHERE id = ?", (set_id,)).fetchone()[0]
    assert sets.mine(conn, pid, set_id)[0]["report_state"] == "erro"  # the server restarted
    w.start_report(set_id)  # and it can be asked again


def test_report_counts_in_the_limits(conn: sqlite3.Connection, tmp_path: Path) -> None:
    app = create_app(
        cr.RunnerConfig(claude_bin=str(fake(tmp_path, "ok")), workdir=tmp_path),
        ChatLimits(per_hour=1, per_day=10),
    )
    ana = headers("ana")
    with TestClient(app) as client:
        set_id = client.post("/api/workout/analyze", json=body(), headers=ana).json()["set"]["id"]
        first = client.post("/api/workout/set/report", json={"id": set_id}, headers=ana)
        wait_report(client, ana, set_id)
        again = client.post("/api/workout/set/report", json={"id": set_id}, headers=ana)
    assert first.status_code == 200 and again.status_code == 429
