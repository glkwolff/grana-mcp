"""Synthetic dumbbell curls as the phone would send them: 12 landmarks per frame, normalized
to the video size. A stick figure filmed from the side (the person's right side towards the
camera) with knobs for each kind of cheating the rules look for."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

Frame = list[list[float]] | None


@dataclass
class Curl:
    reps: int = 8
    period: float = 2.0  # seconds per rep
    fps: float = 15
    width: int = 1280
    height: int = 720
    extension: float = 165  # elbow angle at the bottom, degrees
    flexion: float = 45  # elbow angle at the top
    shoulder_forward: float = 4  # how far the upper arm swings forward at the top
    trunk_lean: float = 2  # how far the trunk tilts at the top
    view: str = "side"  # or "front"
    noise: float = 0.002  # normalized units, standard deviation
    drop: float = 0.0  # share of frames with no pose at all
    seed: int = 7


def _wave(t: float, c: Curl) -> float:
    """0 with the arm straight, 1 at the top of the rep (pause of 0.5 s at both ends)."""
    t -= 0.5
    if t <= 0 or t >= c.reps * c.period:
        return 0.0
    return (1 - math.cos(2 * math.pi * t / c.period)) / 2


def frames(c: Curl) -> list[Frame]:
    rnd = random.Random(c.seed)  # noqa: S311 - test data, not security
    h = c.height
    trunk, upper, fore, thigh, shin = 0.25 * h, 0.15 * h, 0.14 * h, 0.2 * h, 0.2 * h
    hip = (0.5 * c.width, 0.55 * h)
    depth = 0.01 * h if c.view == "side" else 0.1 * h  # half the distance between the sides
    out: list[Frame] = []
    n = round((c.reps * c.period + 1.0) * c.fps)
    for i in range(n):
        k = _wave(i / c.fps, c)
        lean = math.radians(c.trunk_lean * k)
        sh = (hip[0] + trunk * math.sin(lean), hip[1] - trunk * math.cos(lean))
        phi = -lean + math.radians(c.shoulder_forward * k)  # 0 = hanging along the trunk
        el = (sh[0] + upper * math.sin(phi), sh[1] + upper * math.cos(phi))
        alpha = c.extension - (c.extension - c.flexion) * k
        psi = phi + math.radians(180 - alpha)
        wr = (el[0] + fore * math.sin(psi), el[1] + fore * math.cos(psi))
        kn = (hip[0], hip[1] + thigh)
        an = (hip[0], kn[1] + shin)
        if rnd.random() < c.drop:
            out.append(None)
            continue
        frame = []
        for p in (sh, el, wr, hip, kn, an):
            for side in (0, 1):  # left, right
                if c.view == "side":
                    dx, vis = (-depth if side == 0 else depth), (0.4 if side == 0 else 0.95)
                else:  # front: the sides are apart along x, both visible
                    dx, vis = (depth if side == 0 else -depth), 0.95
                frame.append(
                    [
                        (p[0] + dx) / c.width + rnd.gauss(0, c.noise),
                        p[1] / c.height + rnd.gauss(0, c.noise),
                        vis,
                    ]
                )
        out.append(frame)
    return out


def payload(c: Curl, exercise: str = "rosca_halter") -> dict[str, object]:
    return {
        "exercise": exercise,
        "fps": c.fps,
        "width": c.width,
        "height": c.height,
        "frames": [None if f is None else [[round(v, 4) for v in p] for p in f] for f in frames(c)],
    }
