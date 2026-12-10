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


POSE = ROOT / "web-ui" / "src" / "workout" / "pose.js"
PICK = """
import { pick } from %s;
const p = (x, y, v) => ({ x, y, visibility: v });
const all = Array.from({ length: 33 }, () => p(0.5, 0.5, 0.9));
all[27] = p(0.4, 3.7, 0.2);    // left ankle far below the picture (body cut off)
all[28] = p(-5, NaN, 0.8);     // right ankle: nonsense
all[25] = p(0.45, 1.6, 0.7);   // left knee a bit below: still a valid guess
all[11] = p(0.3, 0.2, undefined);
console.log(JSON.stringify(pick({ landmarks: [all] })));
"""


def test_points_outside_the_picture_go_as_not_seen() -> None:
    # Live, with the feet out of the picture, the detector returned y = 3.7 and the server
    # refused the whole set (frames[236]). The phone now sends such a point as not seen.
    assert NODE is not None
    out = subprocess.run(  # noqa: S603 - fixed node binary and our own module
        [NODE, "--input-type=module", "-e", PICK % json.dumps(POSE.as_uri())],
        capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    frame = json.loads(out.stdout)
    assert frame[10] == [0.4, 2, 0]  # left ankle: clamped, not seen
    assert frame[11] == [-1, 0, 0]  # right ankle: clamped, not seen
    assert frame[8] == [0.45, 1.6, 0.7]  # a guess just outside is kept as it is
    assert frame[0][2] == 0  # no visibility from the detector: not seen
    body = {"exercise": "flexao", "fps": 15, "width": 720, "height": 1280, "frames": [frame]}
    assert analysis.validate(body)[1] == [frame]  # the server takes it


STARS = """
import { stars } from %s;
const cases = [[0, 0], [10, 0], [10, 1], [10, 2], [10, 4], [10, 5], [3, 3]];
console.log(JSON.stringify(cases.map(([n, f]) => stars(n, f))));
"""


def test_stars_follow_the_share_of_clean_reps() -> None:
    assert NODE is not None
    out = subprocess.run(  # noqa: S603 - fixed node binary and our own module
        [NODE, "--input-type=module", "-e", STARS % json.dumps(LIVE.as_uri())],
        capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    # none, all clean, 90% clean, 80%, 60%, 50%, all with alerts
    assert json.loads(out.stdout) == [0, 3, 3, 2, 2, 1, 1]
