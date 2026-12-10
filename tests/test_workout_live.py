"""The live counter of the phone (web-ui/src/workout/livecount.js), run in node on the same
synthetic sets the server analyses: during the set it speaks the same number of reps the
server then finds. Skipped where node isn't installed."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from grana_mcp.workout import analysis, rules
from tests.workout_moves import POSES, Move
from tests.workout_moves import frames as move_frames
from tests.workout_synth import Curl
from tests.workout_synth import frames as curl_frames

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "web-ui" / "src" / "workout" / "livecount.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node não instalado")

SCRIPT = """
import { countFrames } from %s;
let raw = "";
process.stdin.on("data", (d) => (raw += d));
process.stdin.on("end", () => {
  const cases = JSON.parse(raw);
  console.log(JSON.stringify(cases.map((c) => countFrames(c.cfg, c.frames, c.fps, c.w, c.h))));
});
"""


def live_counts(cases: list[dict[str, Any]]) -> list[int]:
    assert NODE is not None
    out = subprocess.run(  # noqa: S603 - fixed node binary and our own module
        [NODE, "--input-type=module", "-e", SCRIPT % json.dumps(LIVE.as_uri())],
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return [int(n) for n in json.loads(out.stdout)]


def _case(exercise: str, frames: list[Any], fps: float, w: int, h: int) -> dict[str, Any]:
    return {"cfg": rules.live(exercise), "frames": frames, "fps": fps, "w": w, "h": h}


def test_the_live_count_matches_the_server() -> None:
    cases, expected = [], []
    for c in (Curl(), Curl(period=1.4), Curl(fps=30), Curl(reps=3, noise=0.004)):
        f = curl_frames(c)
        cases.append(_case("rosca_halter", f, c.fps, c.width, c.height))
        expected.append(len(analysis.analyze("rosca_halter", f, c.fps, c.width, c.height)["reps"]))
    for key in sorted(POSES):
        m = Move(key)
        f = move_frames(m)
        cases.append(_case(key, f, m.fps, m.width, m.height))
        expected.append(len(analysis.analyze(key, f, m.fps, m.width, m.height)["reps"]))
    assert live_counts(cases) == expected


def test_jitter_and_a_still_person_count_nothing() -> None:
    still = Curl(extension=160, flexion=150, noise=0.003)  # only 10 degrees: not a rep
    f = curl_frames(still)
    assert live_counts([_case("rosca_halter", f, still.fps, still.width, still.height)]) == [0]


def test_the_phone_gets_the_servers_thresholds() -> None:
    for key, ex in rules.exercises().items():
        cfg = rules.live(key)
        assert cfg == {
            "joint": ex["joint"],
            "starts": ex["starts"],
            "min_travel": ex["min_travel"],
            "min_rep_seconds": ex["min_rep_seconds"],
        }
