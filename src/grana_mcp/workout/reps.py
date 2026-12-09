"""Counting repetitions in a joint-angle signal with a zigzag: a turn only counts once the
angle has come back by at least ``travel`` degrees (hysteresis), so jitter never makes a rep.

For a curl the elbow angle is high when the arm is straight: a rep is max -> min -> max."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rep:
    start: int  # index of the extended position before the lift
    bottom: int  # index of the most flexed position
    end: int  # index of the extended position after lowering


def turning_points(values: list[float], travel: float) -> list[tuple[int, str]]:
    """Alternating ('max' / 'min') extremes, each at least ``travel`` from the previous one."""
    if not values:
        return []
    out: list[tuple[int, str]] = []
    hi = lo = 0
    going: str | None = None  # 'up' after a confirmed min, 'down' after a confirmed max
    for i, v in enumerate(values):
        if going != "down" and v > values[hi]:
            hi = i
        if going != "up" and v < values[lo]:
            lo = i
        if going in (None, "up") and values[hi] - v >= travel:
            out.append((hi, "max"))
            going, lo = "down", i
        elif going in (None, "down") and v - values[lo] >= travel:
            out.append((lo, "min"))
            going, hi = "up", i
    # The last extreme is confirmed by the end of the signal when it travelled enough.
    if going == "up" and values[hi] - values[out[-1][0]] >= travel:
        out.append((hi, "max"))
    elif going == "down" and values[out[-1][0]] - values[lo] >= travel:
        out.append((lo, "min"))
    return out


def find_reps(values: list[float], travel: float, min_frames: int) -> list[Rep]:
    """Reps (max -> min -> max) lasting at least ``min_frames``."""
    pts = turning_points(values, travel)
    reps = []
    for (a, ka), (b, kb), (c, kc) in zip(pts, pts[1:], pts[2:], strict=False):
        if (ka, kb, kc) == ("max", "min", "max") and c - a >= min_frames:
            reps.append(Rep(a, b, c))
    return reps
