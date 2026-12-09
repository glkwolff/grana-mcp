from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult
from starlette.testclient import TestClient

from grana_mcp import config
from grana_mcp.server import GranaTools, build_server
from grana_mcp.sync import today_sp
from grana_mcp.web import auth
from grana_mcp.web import claude_runner as cr
from grana_mcp.web.app import create_app
from tests.workout_helpers import MON_WED_FRI, TODAY, day, seed_people, wt


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    c = seed_people()
    yield c
    c.close()


def test_mcp_tools(conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GRANA_ACTOR", "bia")
    server = build_server(config.db_path(), lambda: TODAY)

    def call(name: str, args: dict[str, object]) -> dict[str, object]:
        result = asyncio.run(server.call_tool(name, args))
        assert isinstance(result, CallToolResult) and not result.is_error
        assert isinstance(result.structured_content, dict)
        return result.structured_content

    saved = call("set_workout_plan", {"person": "Bia", "days": MON_WED_FRI})
    assert saved["summary"] == "Plano de treino de bia salvo: 3 dia(s), 4 exercício(s)."
    assert conn.execute("SELECT DISTINCT updated_by FROM workout_plan").fetchone()[0] == "bia"
    assert call("workout_plan", {"person": "bia"})["summary"] == "Plano de treino: Bia."
    # no person: who is chatting
    assert call("log_workout", {})["summary"] == "Treino de bia em 18/11 registrado."
    week = call("workout_week", {})
    assert week["summary"] == "Treino na semana: 3 de 6 pontos possíveis até hoje."
    assert str(call("log_workout", {"done": False})["summary"]).endswith("desmarcado.")

    with pytest.raises(ToolError, match="não encontrada"):
        asyncio.run(server.call_tool("set_workout_plan", {"person": "Zé", "days": []}))
    with pytest.raises(ToolError, match="weekday"):
        asyncio.run(server.call_tool("set_workout_plan", {"person": "bia", "days": [{}]}))
    with pytest.raises(ToolError, match="7 dias atrás"):
        asyncio.run(server.call_tool("log_workout", {"day": "2026-01-01"}))


def test_mcp_profile_catalog_and_check_tools(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GRANA_ACTOR", "ana")
    server = build_server(config.db_path(), lambda: TODAY)

    def call(name: str, args: dict[str, object]) -> dict[str, object]:
        result = asyncio.run(server.call_tool(name, args))
        assert isinstance(result, CallToolResult) and not result.is_error
        assert isinstance(result.structured_content, dict)
        return result.structured_content

    call("set_training_profile", {"person": "ana", "goal": "saude", "days": [1, 4],
                                  "minutes": 30, "equipment": ["elasticos"],
                                  "level": "iniciante", "restrictions": "joelho"})  # fmt: skip
    assert call("training_profile", {})["summary"] == "Perfil de treino de ana."
    assert call("exercise_catalog", {"equipment": ["elasticos"], "muscle": "costas"})["exercises"]
    assert "ACSM" in str(call("training_guidelines", {})["text"])
    days = [{"weekday": 1, "exercises": [{"key": "agachamento_elastico", "sets": 2}]}]
    checked = call("check_workout_plan", {"person": "ana", "days": days})
    assert checked["ok"] is True and checked["warnings"]
    with pytest.raises(ToolError, match="Plano não salvo"):
        asyncio.run(server.call_tool("set_workout_plan", {"person": "ana", "days": [
            {"weekday": 0, "exercises": [{"key": "leg_press", "sets": 3}]}]}))  # fmt: skip
    with pytest.raises(ToolError, match="goal"):
        asyncio.run(server.call_tool("set_training_profile", {"person": "ana", "goal": "x"}))


def test_snapshot_carries_plan_and_score(conn: sqlite3.Connection) -> None:
    wt().set_workout_plan("ana", MON_WED_FRI)
    wt().log_workout()
    text = GranaTools(config.db_path(), lambda: TODAY).household_context()["text"]
    lines = text.splitlines()
    assert lines[-1].startswith("Valores arredondados")
    assert lines[-3].startswith("Treino (plano semanal): Ana: seg Treino A (2 ex.)")
    assert lines[-2] == "Treino na semana: placar 3 de 6 possíveis até hoje; Ana 1 de 3 treinos."


def test_workout_web_api(conn: sqlite3.Connection, tmp_path: Path) -> None:
    client = TestClient(create_app(cr.RunnerConfig(claude_bin="/bin/false", workdir=tmp_path)))
    assert client.get("/api/workout").status_code == 401
    assert client.post("/api/workout/done", json={"done": True}).status_code == 401
    h = {"Authorization": f"Bearer {auth.add_user('ana')}"}

    page = client.get("/api/workout", headers=h).json()
    assert [(p["person"], p["me"], p["grade"], p["note"]) for p in page["people"]] == [
        ("Ana", True, None, "combine um plano no chat"),
        ("Bia", False, None, "combine um plano no chat"),
    ]
    assert page["week_score"]["points"] == 0 and page["people"][0]["today"] is None

    # The routes use the real clock: plan every weekday, so today is always a planned day.
    now: date = today_sp()
    wt(now).set_workout_plan("ana", [day(i, "Supino", name="Todo dia") for i in range(7)])
    page = client.post("/api/workout/done", json={"done": True}, headers=h).json()
    ana, bia = page["people"]
    assert ana["done_today"] and ana["today"]["name"] == "Todo dia"
    assert [d["day"] for d in ana["week"]] == ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
    assert sum(d["today"] for d in ana["week"]) == 1 and all(d["planned"] for d in ana["week"])
    assert ana["points"] >= 3 and page["week_score"]["points"] == ana["points"]
    assert not bia["done_today"] and bia["days"] == []
    row = conn.execute("SELECT person_id, day, source, by FROM workout_session").fetchone()
    assert tuple(row) == ("ana", now.isoformat(), "botao", "ana")

    page = client.post("/api/workout/done", json={"done": False}, headers=h).json()
    assert not page["people"][0]["done_today"]
    assert conn.execute("SELECT COUNT(*) FROM workout_session").fetchone()[0] == 0

    for body in ({"done": "sim"}, {}, ["done"]):
        bad = client.post("/api/workout/done", json=body, headers=h)
        assert bad.status_code == 400 and bad.json()["error"]
    assert client.post("/api/workout/apagar", json={"done": True}, headers=h).status_code == 404

    # A web user who isn't a person of the house sees the page but has nothing to mark.
    guest = {"Authorization": f"Bearer {auth.add_user('visita')}"}
    page = client.get("/api/workout", headers=guest).json()
    assert not any(p["me"] for p in page["people"])
    bad = client.post("/api/workout/done", json={"done": True}, headers=guest)
    assert bad.status_code == 400 and "não encontrada" in bad.json()["error"]
