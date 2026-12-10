"""Synthetic sets of every analysed exercise as the phone would send them: 12 landmarks per
frame, normalized to the video size. A stick figure with the segment proportions of
analysis.SEGMENTS, filmed from the side (its right side towards the camera), moving with a
cosine pace; each exercise has knobs for the faults its rules look for.

Angles here are directions measured from straight up, positive towards the front (+x), in
degrees: 0 up, 90 forward, 180 down, -90 back."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

Frame = list[list[float]] | None
P = tuple[float, float]

TRUNK, UPPER, FORE, THIGH, SHIN = 0.288, 0.186, 0.146, 0.245, 0.246  # fraction of height


def _dir(theta: float) -> P:
    t = math.radians(theta)
    return math.sin(t), -math.cos(t)


def _go(p: P, length: float, theta: float) -> P:
    d = _dir(theta)
    return p[0] + length * d[0], p[1] + length * d[1]


def _lerp(a: float, b: float, k: float) -> float:
    return a + (b - a) * k


def _chord(a: float, b: float, angle: float) -> float:
    """Distance between the free ends of two segments ``a`` and ``b`` meeting at ``angle``."""
    return math.sqrt(a * a + b * b - 2 * a * b * math.cos(math.radians(angle)))


def _at_end(a: float, b: float, d: float) -> float:
    """Angle (degrees) at the end of segment ``b`` in a triangle with sides a, b, d (law of
    cosines), between ``b`` and ``d``."""
    return math.degrees(math.acos(max(-1.0, min(1.0, (b * b + d * d - a * a) / (2 * b * d)))))


@dataclass
class Move:
    exercise: str
    reps: int = 6
    period: float = 2.4  # seconds per rep
    fps: float = 15
    width: int = 1280
    height: int = 720
    body_cm: float = 175
    px_per_cm: float = 3.0
    noise: float = 0.0015
    seed: int = 11
    knobs: dict[str, float] = field(default_factory=dict)  # fault knobs, see POSES


def _wave(t: float, m: Move) -> float:
    """0 at the start position, 1 at the turn (pause of 0.5 s at both ends)."""
    t -= 0.5
    if t <= 0 or t >= m.reps * m.period:
        return 0.0
    return (1 - math.cos(2 * math.pi * t / m.period)) / 2


def _squat(k: float, b: float, o: dict[str, float]) -> list[P]:
    shin_lean = _lerp(o.get("shin0", 0), o.get("shin1", 30), k)
    thigh = _lerp(o.get("thigh0", 0), o.get("thigh1", 100), k)  # from vertical, hip back
    lean = _lerp(5, o.get("lean1", 40), k)
    an = (640.0, 660.0)
    kn = _go(an, SHIN * b, shin_lean)
    hip = _go(kn, THIGH * b, -thigh)
    sh = _go(hip, TRUNK * b, lean)
    el = _go(sh, UPPER * b, 175)
    wr = _go(el, FORE * b, 175)
    return [sh, el, wr, hip, kn, an]


def _pushup(k: float, b: float, o: dict[str, float]) -> list[P]:
    floor = 620.0
    elbow = _lerp(o.get("top", 170), o.get("bottom", 85), k)
    wr = (900.0, floor)
    d = _chord(UPPER * b, FORE * b, elbow)
    sh = (wr[0], floor - d)
    el = _go(wr, FORE * b, -_at_end(UPPER * b, FORE * b, d))  # up and towards the feet
    an = (wr[0] - (TRUNK + THIGH + SHIN) * b * 0.97, floor - 12)
    hip = (_lerp(an[0], sh[0], (THIGH + SHIN) / (TRUNK + THIGH + SHIN)),
           _lerp(an[1], sh[1], (THIGH + SHIN) / (TRUNK + THIGH + SHIN)))  # fmt: skip
    hip = (hip[0], hip[1] + o.get("sag", 0) * TRUNK * b)
    kn = (_lerp(an[0], hip[0], SHIN / (THIGH + SHIN)), _lerp(an[1], hip[1], SHIN / (THIGH + SHIN)))
    return [sh, el, wr, hip, kn, an]


def _rdl(k: float, b: float, o: dict[str, float]) -> list[P]:
    shin_lean = _lerp(5, o.get("shin1", 5), k)
    thigh = _lerp(5, o.get("thigh1", 25), k)
    lean = _lerp(o.get("lean0", 0), 80, k)
    an = (640.0, 660.0)
    kn = _go(an, SHIN * b, shin_lean)
    hip = _go(kn, THIGH * b, -thigh)
    sh = _go(hip, TRUNK * b, lean)
    el = _go(sh, UPPER * b, 180)
    wr = _go(el, FORE * b, 180)
    return [sh, el, wr, hip, kn, an]


def _bridge(k: float, b: float, o: dict[str, float]) -> list[P]:
    floor = 620.0
    top = 30.0
    sh = (420.0, floor - 20)
    kn = (sh[0] + (TRUNK + THIGH) * b * math.cos(math.radians(top)),
          sh[1] - (TRUNK + THIGH) * b * math.sin(math.radians(top)))  # fmt: skip
    rise = math.radians(_lerp(2, o.get("rise1", top), k))
    hip = (sh[0] + TRUNK * b * math.cos(rise), sh[1] - TRUNK * b * math.sin(rise))
    an = (kn[0] + 0.15 * SHIN * b, kn[1] + 0.98 * SHIN * b)
    el = _go(sh, UPPER * b, 95)
    wr = _go(el, FORE * b, 95)
    return [sh, el, wr, hip, kn, an]


def _standing_legs(b: float) -> tuple[P, P, P]:
    an = (640.0, 660.0)
    kn = _go(an, SHIN * b, 0)
    hip = _go(kn, THIGH * b, 0)
    return an, kn, hip


def _press(k: float, b: float, o: dict[str, float]) -> list[P]:
    an, kn, hip = _standing_legs(b)
    sh = _go(hip, TRUNK * b, _lerp(0, o.get("lean1", 0), k))
    upper = _lerp(150, 5, k)
    elbow = _lerp(60, o.get("top", 170), k)
    el = _go(sh, UPPER * b, upper)
    wr = _go(el, FORE * b, upper + 180 + elbow)
    return [sh, el, wr, hip, kn, an]


def _row(k: float, b: float, o: dict[str, float]) -> list[P]:
    an = (640.0, 660.0)
    kn = _go(an, SHIN * b, 15)
    hip = _go(kn, THIGH * b, -30)
    sh = _go(hip, TRUNK * b, _lerp(50, o.get("lean1", 50), k))
    upper = _lerp(180, 240, k)
    elbow = _lerp(o.get("start", 170), 70, k)
    el = _go(sh, UPPER * b, upper)
    wr = _go(el, FORE * b, upper + 180 + elbow)
    return [sh, el, wr, hip, kn, an]


def _bench(k: float, b: float, o: dict[str, float]) -> list[P]:
    sh = (760.0, 430.0)
    hip = _go(sh, TRUNK * b, -90)
    kn = _go(hip, THIGH * b, -90)
    an = _go(kn, SHIN * b, 180)
    elbow = _lerp(o.get("top", 170), o.get("bottom", 85), k)
    d = _chord(UPPER * b, FORE * b, elbow)
    wr = (sh[0], sh[1] - d)
    el = _go(sh, UPPER * b, _at_end(FORE * b, UPPER * b, d))
    return [sh, el, wr, hip, kn, an]


def _pushdown(k: float, b: float, o: dict[str, float]) -> list[P]:
    an, kn, hip = _standing_legs(b)
    sh = _go(hip, TRUNK * b, 8)
    upper = _lerp(180, 180 - o.get("swing", 0), k)
    elbow = _lerp(80, o.get("bottom", 175), k)
    el = _go(sh, UPPER * b, upper)
    wr = _go(el, FORE * b, upper + 180 + elbow)
    return [sh, el, wr, hip, kn, an]


# Exercise -> pose at k (0 start, 1 turn). Knobs per exercise:
#   flexao: top, bottom (elbow degrees), sag (hip drop, share of the trunk)
#   agachamento: thigh0, thigh1 (thigh from vertical), shin0, shin1, lean1 (trunk at the bottom)
#   terra_romeno: thigh1, shin1 (knee bend), lean0 (trunk at the top)
#   elevacao_pelvica: rise1 (trunk elevation at the top, degrees; 30 = in line with the knees)
#   desenvolvimento: top (elbow at the top), lean1 (trunk lean back at the top, negative)
#   remada: start (elbow at the start), lean1 (trunk lean at the top of the pull)
#   supino: top, bottom (elbow degrees)
#   triceps_polia: bottom (elbow at the bottom), swing (upper arm forward, degrees)
POSES: dict[str, Any] = {
    "flexao": _pushup,
    "agachamento": _squat,
    "terra_romeno": _rdl,
    "elevacao_pelvica": _bridge,
    "desenvolvimento": _press,
    "remada": _row,
    "supino": _bench,
    "triceps_polia": _pushdown,
}


def frames(m: Move, legs_visibility: float = 0.95) -> list[Frame]:
    rnd = random.Random(m.seed)  # noqa: S311 - test data, not security
    body = m.body_cm * m.px_per_cm
    pose = POSES[m.exercise]
    out: list[Frame] = []
    n = round((m.reps * m.period + 1.0) * m.fps)
    for i in range(n):
        pts = pose(_wave(i / m.fps, m), body, m.knobs)
        frame = []
        for j, p in enumerate(pts):
            leg = j >= 4  # knee, ankle
            for side in (0, 1):  # left (far from the camera), right (near)
                vis = 0.95 if side == 1 else 0.4
                if leg:
                    vis = min(vis, legs_visibility)
                frame.append(
                    [
                        p[0] / m.width + rnd.gauss(0, m.noise),
                        p[1] / m.height + rnd.gauss(0, m.noise),
                        vis,
                    ]
                )
        out.append(frame)
    return out
