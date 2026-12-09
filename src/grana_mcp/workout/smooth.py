"""Cleaning a per-frame signal: short gaps are interpolated, then a centered moving average
takes the jitter out. Long gaps stay as None and split the signal."""

from __future__ import annotations

Signal = list[float | None]


def fill_gaps(values: Signal, max_gap: int) -> Signal:
    """Linear interpolation over runs of None no longer than ``max_gap`` frames that have a
    value on both sides."""
    out = list(values)
    i, n = 0, len(out)
    while i < n:
        if out[i] is not None:
            i += 1
            continue
        start = i
        while i < n and out[i] is None:
            i += 1
        before, after = out[start - 1] if start else None, out[i] if i < n else None
        if before is None or after is None or i - start > max_gap:
            continue
        step = (after - before) / (i - start + 1)
        for k in range(start, i):
            out[k] = before + step * (k - start + 1)
    return out


def moving_average(values: Signal, window: int) -> Signal:
    """Centered mean over ``window`` frames (odd), using only the present values nearby;
    None stays None."""
    half = max(0, window // 2)
    out: Signal = []
    for i, v in enumerate(values):
        if v is None:
            out.append(None)
            continue
        near = [x for x in values[max(0, i - half) : i + half + 1] if x is not None]
        out.append(sum(near) / len(near))
    return out


def segments(values: Signal) -> list[tuple[int, int]]:
    """[start, end) index ranges of consecutive present values."""
    out, start = [], None
    for i, v in enumerate([*values, None]):
        if v is not None and start is None:
            start = i
        elif v is None and start is not None:
            out.append((start, i))
            start = None
    return out
