from __future__ import annotations

import base64
import hashlib
import io
import tarfile
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from typer.testing import CliRunner

from grana_mcp import cli
from grana_mcp.web import claude_runner as cr
from grana_mcp.web.app import create_app
from grana_mcp.workout import model


def _tarball(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    """Pin the downloads to small synthetic files instead of the real ones."""
    js, wasm, lite, full = b"// loader", b"\0asm fake", b"lite model", b"full model"
    tgz = _tarball({"package/wasm/vision_wasm_internal.js": js,
                    "package/wasm/vision_wasm_internal.wasm": wasm,
                    "package/other.txt": b"x"})  # fmt: skip

    def sha(b: bytes) -> str:
        return hashlib.sha256(b).hexdigest()

    runtime = (
        model.File("loader-t.js", sha(js), member="package/wasm/vision_wasm_internal.js"),
        model.File("wasm-t.wasm", sha(wasm), member="package/wasm/vision_wasm_internal.wasm"),
    )
    models = {"lite": model.File("lite-t.task", sha(lite), url="https://models/lite"),
              "full": model.File("full-t.task", sha(full), url="https://models/full")}  # fmt: skip
    monkeypatch.setattr(model, "RUNTIME", runtime)
    monkeypatch.setattr(model, "MODELS", models)
    monkeypatch.setattr(model, "SERVED", {f.served: f for f in (*runtime, *models.values())})
    digest = base64.b64encode(hashlib.sha512(tgz).digest()).decode()
    monkeypatch.setattr(model, "TARBALL_SHA512", f"sha512-{digest}")
    return {model.TARBALL: tgz, "https://models/lite": lite, "https://models/full": full}


def test_download_checks_hashes_and_is_idempotent(fake: dict[str, bytes]) -> None:
    calls: list[str] = []

    def fetch(url: str) -> bytes:
        calls.append(url)
        return fake[url]

    assert model.status() == {"available": False, "models": []}
    kept = model.download(fetch)
    assert kept == [("loader-t.js", 9), ("wasm-t.wasm", 9), ("lite-t.task", 10)]
    assert model.status() == {
        "available": True,
        "loader": "/workout-model/loader-t.js",
        "wasm": "/workout-model/wasm-t.wasm",
        "models": {"lite": "/workout-model/lite-t.task"},
    }
    assert sorted(p.name for p in model.model_dir().iterdir()) == [
        "lite-t.task", "loader-t.js", "wasm-t.wasm"]  # fmt: skip
    assert model.download(fetch, ("lite", "full")) == [("full-t.task", 10)]  # only what's missing
    assert calls == [model.TARBALL, "https://models/lite", "https://models/full"]
    assert model.path("../grana.db") is None and model.path("lite-t.task") is not None


def test_a_tampered_download_is_never_kept(fake: dict[str, bytes]) -> None:
    with pytest.raises(model.ModelError, match="pacote do MediaPipe"):
        model.download(lambda url: b"not the tarball")
    assert not model.model_dir().exists() or not any(model.model_dir().iterdir())

    def wrong_model(url: str) -> bytes:
        return b"evil" if url.startswith("https://models") else fake[url]

    with pytest.raises(model.ModelError, match=r"lite-t\.task"):
        model.download(wrong_model)
    assert model.path("lite-t.task") is None and model.path("loader-t.js") is not None
    assert model.status()["available"] is False


def test_route_serves_only_downloaded_files_with_long_cache(
    fake: dict[str, bytes], tmp_path: Path
) -> None:
    client = TestClient(create_app(cr.RunnerConfig(claude_bin="/bin/false", workdir=tmp_path)))
    missing = client.get("/workout-model/lite-t.task")
    assert missing.status_code == 404 and "modelo-treino" in missing.json()["error"]
    model.download(lambda url: fake[url])
    # public files: no login needed, like /assets/
    wasm = client.get("/workout-model/wasm-t.wasm")
    assert wasm.status_code == 200 and wasm.content == b"\0asm fake"
    assert wasm.headers["content-type"] == "application/wasm"
    assert "immutable" in wasm.headers["cache-control"]
    assert (
        client.get("/workout-model/loader-t.js")
        .headers["content-type"]
        .startswith("text/javascript")
    )
    assert client.get("/workout-model/lite-t.task").content == b"lite model"
    for bad in ("grana.db", "..%2Fgrana.db", "lite-t.task.tmp"):
        assert client.get(f"/workout-model/{bad}").status_code == 404


def test_cli_command(fake: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    class Resp:
        def __init__(self, url: str) -> None:
            self.content = fake[url]

        def raise_for_status(self) -> None:
            pass

    monkeypatch.setattr("httpx.get", lambda url, **kw: Resp(url))
    runner = CliRunner()
    out = runner.invoke(cli.app, ["web", "modelo-treino", "--full"])
    assert out.exit_code == 0 and "full-t.task" in out.output and "Pronto em" in out.output
    assert "Já estava tudo baixado" in runner.invoke(cli.app, ["web", "modelo-treino"]).output
    monkeypatch.setattr(model, "path", lambda served: None)
    monkeypatch.setattr("httpx.get", lambda url, **kw: type("R", (), {
        "content": b"x", "raise_for_status": lambda self: None})())  # fmt: skip
    bad = runner.invoke(cli.app, ["web", "modelo-treino"])
    assert bad.exit_code == 1 and "Não consegui baixar" in bad.output


def test_csp_lets_a_local_video_play_but_blocks_mediapipe_telemetry() -> None:
    # tasks-vision 1.3.0 posts usage logs to odml.pa.googleapis.com (seen in the browser);
    # connect-src must keep blocking it: the phone talks only to this app.
    from grana_mcp.web.app import SECURITY_HEADERS

    csp = SECURITY_HEADERS["Content-Security-Policy"]
    directives = {d.split()[0]: d.split()[1:] for d in csp.split("; ")}
    assert directives["media-src"] == ["'self'", "blob:"]
    assert not any("google" in src for src in directives["connect-src"])
    assert "worker-src" not in directives
