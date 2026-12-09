"""Angles from 2D landmarks, in pixels (normalized coordinates times the video size, so a
portrait video measures the same as a landscape one). Pure functions, degrees."""

from __future__ import annotations

import math

Point = tuple[float, float]


def joint_angle(a: Point, b: Point, c: Point) -> float | None:
    """Angle at ``b`` between b->a and b->c (0-180). None when a segment has no length."""
    ux, uy = a[0] - b[0], a[1] - b[1]
    vx, vy = c[0] - b[0], c[1] - b[1]
    nu, nv = math.hypot(ux, uy), math.hypot(vx, vy)
    if nu == 0 or nv == 0:
        return None
    cos = max(-1.0, min(1.0, (ux * vx + uy * vy) / (nu * nv)))
    return math.degrees(math.acos(cos))


def tilt(low: Point, high: Point) -> float | None:
    """Signed angle of low->high from the vertical (image y grows downwards): 0 upright,
    positive leaning to the image's right."""
    dx, dy = high[0] - low[0], low[1] - high[1]
    if dx == 0 and dy == 0:
        return None
    return math.degrees(math.atan2(dx, dy))
