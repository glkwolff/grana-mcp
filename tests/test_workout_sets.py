from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from grana_mcp import config
from grana_mcp.sync import today_sp
from grana_mcp.web import auth
from grana_mcp.web import claude_runner as cr
from grana_mcp.web.app import create_app
from grana_mcp.workout import score
from grana_mcp.workout.store import WorkoutError
from tests.workout_helpers import seed_people, wt
from tests.workout_synth import Curl, payload

SENTINEL = 0.31415  # put on a knee, which the analysis never reads: must never be stored


def curl_day(weekday: int, *extra: str) -> dict[str, Any]:
    return {
        "weekday": weekday,
        "name": "Braço",
        "exercises": [
            {"key": "rosca_halter", "sets": 3, "reps_min": 8, "reps_max": 12},
            *({"exercise": e, "sets": 3} for e in extra),
        ],
    }


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    c = seed_people()
    yield c
    c.close()


@pytest.fixture
def client(conn: sqlite3.Connection, tmp_path: Path) -> TestClient:
    return TestClient(create_app(cr.RunnerConfig(claude_bin="/bin/false", workdir=tmp_path)))


def headers(user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {auth.add_user(user)}"}


def body(c: Curl | None = None) -> dict[str, Any]:
    data = payload(c or Curl())
    frames = data["frames"]
    assert isinstance(frames, list)
    frames[3][8][0] = SENTINEL
    return data


def test_filming_a_planned_set(
    conn: sqlite3.Connection, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    now: date = today_sp()  # the routes use the real clock
    wt(now).set_workout_plan("ana", [curl_day(i) for i in range(7)])
    h = headers("ana")
    assert client.post("/api/workout/analyze", json=body()).status_code == 401

    with caplog.at_level(logging.DEBUG):
        r = client.post("/api/workout/analyze", json=body(Curl(shoulder_forward=40)), headers=h)
    assert r.status_code == 200, r.text
    got = r.json()
    s = got["set"]
    assert s["name"] == "Rosca com halteres" and len(s["reps"]) == 8 and s["flagged"] == 8
    assert s["points"] == score.PTS_FILMED  # flags never take the filming point away
    assert s["reps"][0]["flags"][0]["key"] == "ombro_ajudando"
    assert "cotovelo" in s["reps"][0]["flags"][0]["text"]
    row = conn.execute("SELECT source FROM workout_session WHERE person_id = 'ana'").fetchone()
    assert row[0] == "video"  # filming a planned exercise marks the day as trained

    page = got["page"]
    ana = page["people"][0]
    assert page["my_sets"][0]["id"] == s["id"] and page["clean_points"] is False
    assert page["analyses"]["rosca_halter"]["view"] == "lateral"
    assert ana["bonus"] == 1 and page["week_score"]["bonus"] == 1
    lines = {b["what"]: b for b in page["week_score"]["breakdown"]}
    assert lines["séries filmadas (bônus)"]["points"] == 1
    assert "séries sem alerta (bônus)" not in lines  # CLEAN_POINTS is off
    # The bonus is outside the maximum and the grade.
    assert ana["max_so_far"] == page["week_score"]["max_so_far"]
    assert ana["points"] == score.PTS_SESSION  # the day filmed, without the bonus
    assert ana["grade"] == round(100 * ana["points"] / ana["max_so_far"])
    assert page["week_score"]["points"] == ana["points"] + 1

    # Two filmed sets count per day; the third is kept but scores nothing.
    client.post("/api/workout/analyze", json=body(), headers=h)
    third = client.post("/api/workout/analyze", json=body(), headers=h).json()
    assert third["set"]["points"] == 0 and "já contaram 2" in third["set"]["points_why"]
    assert third["page"]["week_score"]["bonus"] == 2

    # Nothing of the landmarks is stored or logged.
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        for line in conn.execute(f"SELECT * FROM {table}"):  # noqa: S608 - names from sqlite
            assert "0.3141" not in json.dumps(line, default=str)
    assert "0.3141" not in config.db_path().read_bytes().decode("latin-1")
    assert not any("0.3141" in rec.getMessage() for rec in caplog.records)
    cols = {
        r[1]
        for t in ("workout_set", "workout_rep")
        for r in conn.execute(f"PRAGMA table_info({t})")
    }
    assert not cols & {"landmarks", "points", "frames_json", "x", "y"}


def test_a_set_outside_the_plan_scores_nothing(
    conn: sqlite3.Connection, client: TestClient
) -> None:
    now: date = today_sp()
    other = [d for d in range(7) if d != now.weekday()]
    wt(now).set_workout_plan("ana", [curl_day(i) for i in other])
    got = client.post("/api/workout/analyze", json=body(), headers=headers("ana")).json()
    assert got["set"]["points"] == 0 and got["set"]["planned"] is False
    assert "não está no plano" in got["set"]["points_why"]
    assert conn.execute("SELECT COUNT(*) FROM workout_session").fetchone()[0] == 0
    assert got["page"]["week_score"]["bonus"] == 0


def test_bad_requests(client: TestClient) -> None:
    h = headers("ana")
    big = b'{"frames": [' + b"0," * 600_000 + b"0]}"
    r = client.post(
        "/api/workout/analyze", content=big, headers={**h, "Content-Type": "application/json"}
    )
    assert r.status_code == 413 and "uma série" in r.json()["error"]

    def chunks() -> Iterator[bytes]:  # no Content-Length: the limit holds while streaming
        for _ in range(20):
            yield b" " * 100_000

    r = client.post("/api/workout/analyze", content=chunks(), headers=h)
    assert r.status_code == 413
    r = client.post("/api/workout/analyze", content=b"{nope", headers=h)
    assert r.status_code == 400 and r.json()["error"] == "corpo inválido"
    r = client.post("/api/workout/analyze", json={**body(), "fps": 99}, headers=h)
    assert r.status_code == 400 and "fps" in r.json()["error"]
    r = client.post("/api/workout/analyze", json=body(Curl(turn=90)), headers=h)
    assert r.status_code == 400 and "Filme de lado" in r.json()["error"]
    # A web user who isn't a person of the house can't film.
    r = client.post("/api/workout/analyze", json=body(), headers=headers("visita"))
    assert r.status_code == 400 and "não encontrada" in r.json()["error"]


def test_sets_are_private_to_their_person(conn: sqlite3.Connection, client: TestClient) -> None:
    ana, bia = headers("ana"), headers("bia")
    set_id = client.post("/api/workout/analyze", json=body(), headers=ana).json()["set"]["id"]
    assert client.get("/api/workout", headers=bia).json()["my_sets"] == []
    assert [s["id"] for s in client.get("/api/workout", headers=ana).json()["my_sets"]] == [set_id]
    for action, extra in (("delete", {}), ("label", {"label": "boa"})):
        r = client.post(f"/api/workout/set/{action}", json={"id": set_id, **extra}, headers=bia)
        assert r.status_code == 400 and r.json()["error"] == "série não encontrada"
    r = client.post("/api/workout/set/label", json={"id": 999, "label": "boa"}, headers=ana)
    assert r.json()["error"] == "série não encontrada"
    assert conn.execute("SELECT label FROM workout_set").fetchone()[0] is None

    # The snapshot and the MCP output never carry flags or metrics.
    week = json.dumps(wt(today_sp()).workout_week(), ensure_ascii=False)
    for word in ("ombro", "tronco", "extens", "flag", "rosca"):
        assert word not in week

    r = client.post("/api/workout/set/delete", json={"id": set_id}, headers=ana)
    assert r.status_code == 200 and r.json()["my_sets"] == []
    assert conn.execute("SELECT COUNT(*) FROM workout_rep").fetchone()[0] == 0  # cascade


def test_labels(conn: sqlite3.Connection, client: TestClient) -> None:
    h = headers("ana")
    set_id = client.post("/api/workout/analyze", json=body(), headers=h).json()["set"]["id"]
    page = client.post(
        "/api/workout/set/label", json={"id": set_id, "label": "roubei"}, headers=h
    ).json()
    assert page["my_sets"][0]["label"] == "roubei"
    row = conn.execute("SELECT label, labeled_at FROM workout_set").fetchone()
    assert row[0] == "roubei" and row[1]
    page = client.post(
        "/api/workout/set/label", json={"id": set_id, "label": None}, headers=h
    ).json()
    assert page["my_sets"][0]["label"] is None
    for bad in (
        {"id": set_id, "label": "ótima"},
        {"id": set_id, "label": 3},
        {"id": "1"},
        {"id": True},
        [1],
    ):
        r = client.post("/api/workout/set/label", json=bad, headers=h)
        assert r.status_code == 400 and r.json()["error"]
    assert client.post("/api/workout/set/apagar", json={"id": set_id}, headers=h).status_code == 404
    r = client.post("/api/workout/set/label", content=b"x" * 5000, headers=h)
    assert r.status_code == 413


def test_good_sets_become_the_persons_reference(conn: sqlite3.Connection) -> None:
    w = wt(actor="ana")
    short = payload(Curl(extension=132))
    first = w.analyze_set(short)
    assert first["extension_ref"] == 160 and first["flagged"] == first["reps"].__len__()
    for _ in range(2):
        w.label_set(w.analyze_set(short)["id"], "boa")
    w.label_set(first["id"], "boa")
    again = w.analyze_set(short)  # three sets labelled "boa": her own extension is the reference
    assert again["extension_ref"] < 140 and again["flagged"] == 0


def test_clean_points_once_switched_on(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(score, "CLEAN_POINTS", True)
    w = wt(actor="ana")
    today = w.today()
    w.set_workout_plan("ana", [curl_day(today.weekday())])
    assert w.analyze_set(payload(Curl()))["points"] == score.PTS_FILMED + score.PTS_CLEAN
    assert w.analyze_set(payload(Curl(trunk_lean=18)))["points"] == score.PTS_FILMED
    lines = {b["what"]: b["points"] for b in w.page()["week_score"]["breakdown"]}
    assert lines["séries filmadas (bônus)"] == 2 and lines["séries sem alerta (bônus)"] == 1
    assert score.filmed_bonus({"d": [True, True, True]}) == {"filmed": 2, "clean": 2, "points": 4}


def test_only_the_person_using_the_app_films(conn: sqlite3.Connection) -> None:
    with pytest.raises(WorkoutError, match="só quem"):
        wt(actor=None).analyze_set(payload(Curl()))
    last_week = wt(actor="ana", today=date(2026, 11, 18) + timedelta(days=7))
    assert last_week.page()["my_sets"] == []


def test_a_variant_scores_as_the_planned_exercise(conn: sqlite3.Connection) -> None:
    w = wt(actor="ana")
    w.set_workout_plan("ana", [curl_day(w.today().weekday())])
    got = w.analyze_set(payload(Curl(shoulder_forward=40), exercise="rosca_halter_roubada"))
    assert got["planned"] is True and got["points"] == score.PTS_FILMED
    assert got["flagged"] == 0 and got["name"] == "Rosca com halteres (roubada de propósito)"
    page = w.page()
    assert page["analyses"]["rosca_halter"]["variants"] == [
        {"key": "rosca_halter_roubada", "name": "Rosca com halteres (roubada de propósito)"}
    ]
    assert "rosca_halter_roubada" not in page["analyses"]
    assert page["week_score"]["bonus"] == 1


def test_next_session_card(conn: sqlite3.Connection) -> None:
    ana, bia = wt(actor="ana"), wt(actor="bia")
    today = ana.today()
    tomorrow = (today.weekday() + 1) % 7
    ana.set_workout_plan("ana", [curl_day(today.weekday()), curl_day(tomorrow)])
    bia.set_workout_plan("bia", [curl_day(tomorrow)])
    upcoming = ana.page()["next_session"]
    assert (upcoming["in_days"], upcoming["name"], upcoming["items"]) == (1, "Braço", [])

    got = ana.analyze_set(payload(Curl(extension=130, trunk_lean=18)))
    assert got["next_session"] == [
        "Estique o cotovelo até o fim na descida.",
        "Fique com o tronco parado; se precisar, use menos peso.",
    ]
    item = ana.page()["next_session"]["items"][0]
    assert item["exercise"] == "Rosca com halteres" and item["tips"] == got["next_session"]
    # Bia never sees Ana's tips, and has none of her own.
    assert bia.page()["next_session"]["items"] == []

    # The latest set counts, variants included; ignored rules don't become tips.
    cheat = ana.analyze_set(payload(Curl(trunk_lean=18), exercise="rosca_halter_roubada"))
    assert cheat["next_session"] == []
    item = ana.page()["next_session"]["items"][0]
    assert item["tips"] == [] and item["set_name"].endswith("(roubada de propósito)")


def test_no_plan_no_next_session(conn: sqlite3.Connection) -> None:
    assert wt(actor="ana").page()["next_session"] is None
    assert wt(actor=None).page()["next_session"] is None


def test_the_chart_series_is_returned_but_never_stored(conn: sqlite3.Connection) -> None:
    got = wt(actor="ana").analyze_set(payload(Curl()))
    series = got["series"]
    assert len(series["t_ms"]) == len(series["angle"]) > 100
    # Values in the middle of a movement (2 decimals, not 0) can't match the stored per-rep
    # metrics (1 decimal): none of them may show up anywhere in the database.
    probes = [f"{a:.2f}" for a in series["angle"][20:80] if f"{a:.2f}"[-1] != "0"][:20]
    assert probes
    dump = config.db_path().read_bytes().decode("latin-1")
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        for line in conn.execute(f"SELECT * FROM {table}"):  # noqa: S608 - names from sqlite
            text = json.dumps(line, default=str)
            assert not any(p in text for p in probes), table
    assert not any(p in dump for p in probes)


def test_phases_are_stored_with_each_rep(conn: sqlite3.Connection) -> None:
    out = wt().analyze_set(body())
    stored = conn.execute(
        "SELECT ascent_s, descent_s, ascent_deg FROM workout_rep WHERE set_id = ? ORDER BY n",
        (out["id"],),
    ).fetchall()
    assert len(stored) == len(out["reps"]) and all(v is not None for row in stored for v in row)
    assert out["reps"][0]["ascent_s"] == stored[0][0]


def test_the_ruler_uses_the_persons_height_and_is_stored(conn: sqlite3.Connection) -> None:
    c = Curl(body_cm=170, shoulder_forward=0, trunk_lean=0)
    # Without a height in the diet profile: no cm, no m/s, and the set still counts.
    plain = wt().analyze_set(body(c))
    assert plain["reps"] and all(r["wrist_travel_cm"] is None for r in plain["reps"])
    assert plain["velocity_loss_pct"] is None
    conn.execute(
        "INSERT INTO diet_people (person_id, height_cm, updated_at) VALUES ('ana', 170, '1')"
    )
    conn.commit()
    out = wt().analyze_set(body(c))
    assert all(30 < r["wrist_travel_cm"] < 60 and 0.4 < r["peak_velocity_ms"] < 1.4
               for r in out["reps"])  # fmt: skip
    assert out["velocity_loss_pct"] is not None
    stored = conn.execute(
        "SELECT wrist_travel_cm, peak_velocity_ms FROM workout_rep WHERE set_id = ? ORDER BY n",
        (out["id"],),
    ).fetchall()
    assert [tuple(r) for r in stored] == [
        (r["wrist_travel_cm"], r["peak_velocity_ms"]) for r in out["reps"]
    ]
    # The ruler never changes the alerts: same flags as without a height.
    assert [r["flags"] for r in out["reps"]] == [r["flags"] for r in plain["reps"]]
    # Bia's height is never used for Ana's set (each set is scaled by its own person).
    conn.execute(
        "INSERT INTO diet_people (person_id, height_cm, updated_at) VALUES ('bia', 240, '1')"
    )
    conn.commit()
    again = wt().analyze_set(body(c))
    assert again["reps"][2]["wrist_travel_cm"] == out["reps"][2]["wrist_travel_cm"]


def test_a_live_preview_shows_the_reps_but_stores_nothing(
    conn: sqlite3.Connection, client: TestClient
) -> None:
    wt(today_sp()).set_workout_plan("ana", [curl_day(i) for i in range(7)])
    data = {**body(Curl(trunk_lean=18)), "preview": True}
    r = client.post("/api/workout/analyze", json=data, headers=headers("ana"))
    assert r.status_code == 200, r.text
    live = r.json()["preview"]
    assert len(live["reps"]) == 8 and live["flagged"] == 8
    assert live["reps"][0]["flags"][0]["key"] == "tronco_balancando"
    assert live["reps"][0]["flags"][0]["text"].startswith("O tronco balançou")
    assert live["words"]["phases"] == ["subida", "topo", "descida"]
    assert "page" not in r.json() and "points" not in live
    for table in ("workout_set", "workout_rep", "workout_session"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608
    assert str(SENTINEL) not in r.text  # landmarks never come back
    bad = client.post(
        "/api/workout/analyze", json={**data, "preview": "sim"}, headers=headers("ana")
    )
    assert bad.status_code == 400 and "preview" in bad.json()["error"]
