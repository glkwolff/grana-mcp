"""The pose model and its WebAssembly runtime, downloaded once by the PC and served to the
phone by the app. They stay out of git and of the wheel (~15 MB of WASM plus 6-9 MB per
model). Every file is pinned: versioned URL plus a hash checked before it is kept.

The phone never talks to Google or npm: it loads these files from the house's PC.
"""

from __future__ import annotations

import base64
import hashlib
import io
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from grana_mcp import config

Fetcher = Callable[[str], bytes]

TASKS_VISION = "1.3.0"  # must match web-ui/package.json (@mediapipe/tasks-vision)
TARBALL = f"https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-{TASKS_VISION}.tgz"
TARBALL_SHA512 = (  # the registry's "integrity" for this version
    "sha512-o6WLaHNBATRfbPJxK/gtsE8qpl4FWyyXNnDBERwRWymZ7Ep+/IcDdvj9hq0OYxotTgW1g8c2HCPRJwkFRVD1qA=="
)
_MODELS = "https://storage.googleapis.com/mediapipe-models/pose_landmarker"


@dataclass(frozen=True, slots=True)
class File:
    served: str  # name in /workout-model/<served>; carries the version, so it can be cached
    sha256: str
    url: str | None = None  # direct download; None = taken from the npm tarball
    member: str | None = None  # path inside the tarball


RUNTIME = (
    File(
        f"vision_wasm_internal-{TASKS_VISION}.js",
        "63ccda62678e13d5070d638e067406717c299a6e72936979d7c6efc4ae9c272d",
        member="package/wasm/vision_wasm_internal.js",
    ),
    File(
        f"vision_wasm_internal-{TASKS_VISION}.wasm",
        "c17c385bfc0000852dacf350f92c19a0e4bc353c2e17d96a866259bc9f68fe8e",
        member="package/wasm/vision_wasm_internal.wasm",
    ),
)
MODELS = {  # float16, version 1 (the "latest" URL has already moved on for "full")
    "lite": File(
        "pose_landmarker_lite-1.task",
        "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a",
        url=f"{_MODELS}/pose_landmarker_lite/float16/1/pose_landmarker_lite.task",
    ),
    "full": File(
        "pose_landmarker_full-1.task",
        "5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1",
        url=f"{_MODELS}/pose_landmarker_full/float16/1/pose_landmarker_full.task",
    ),
}
SERVED = {f.served: f for f in (*RUNTIME, *MODELS.values())}


class ModelError(RuntimeError):
    """A download that can't be trusted (message is safe to show)."""


def model_dir() -> Path:
    return config.data_dir() / "workout-model"


def path(served: str) -> Path | None:
    """The local file for a served name, if it is one of ours and is downloaded."""
    if served not in SERVED:
        return None
    p = model_dir() / served
    return p if p.is_file() else None


def status() -> dict[str, object]:
    """What the page needs to load the pose detector (None = not downloaded yet)."""
    runtime = all(path(f.served) for f in RUNTIME)
    models = [name for name, f in MODELS.items() if path(f.served)]
    if not runtime or not models:
        return {"available": False, "models": models}
    base = "/workout-model/"
    return {
        "available": True,
        "loader": base + RUNTIME[0].served,
        "wasm": base + RUNTIME[1].served,
        "models": {name: base + MODELS[name].served for name in models},
    }


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _keep(f: File, data: bytes) -> int:
    if _sha256(data) != f.sha256:
        raise ModelError(f"{f.served}: o arquivo baixado não confere com o hash esperado")
    target = model_dir() / f.served
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(target)
    return len(data)


def download(fetch: Fetcher, models: tuple[str, ...] = ("lite",)) -> list[tuple[str, int]]:
    """Fetch what is missing (runtime + the chosen models); returns (file, bytes) kept."""
    kept: list[tuple[str, int]] = []
    if not all(path(f.served) for f in RUNTIME):
        tgz = fetch(TARBALL)
        digest = base64.b64encode(hashlib.sha512(tgz).digest()).decode()
        if f"sha512-{digest}" != TARBALL_SHA512:
            raise ModelError("o pacote do MediaPipe baixado não confere com o hash esperado")
        with tarfile.open(fileobj=io.BytesIO(tgz), mode="r:gz") as tar:
            for f in RUNTIME:
                member = tar.extractfile(str(f.member))  # read in memory: no path on disk
                if member is None:
                    raise ModelError(f"{f.member} não está no pacote")
                kept.append((f.served, _keep(f, member.read())))
    for name in models:
        f = MODELS[name]
        if not path(f.served):
            kept.append((f.served, _keep(f, fetch(str(f.url)))))
    return kept
