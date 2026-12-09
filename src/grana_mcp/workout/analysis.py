"""Analysis of one filmed set from the landmarks the phone sent: which arm, how many reps and,
per rep, the metrics and the flags. Pure (no database, no network, no LLM). The landmarks are
used here and dropped: only the per-rep metrics leave this module.

Each frame is None (no pose) or 12 [x, y, visibility] triples, normalized to the video size,
in the order of web-ui/src/workout/pose.js KEEP: shoulders, elbows, wrists, hips, knees,
ankles, each as (left, right) of the person.
"""

from __future__ import annotations

import math
import statistics
from typing import Any, TypeGuard

from grana_mcp.workout import geometry, rules, smooth
from grana_mcp.workout.reps import find_reps

LANDMARKS = 12
SHOULDER, ELBOW, WRIST, HIP = (0, 1), (2, 3), (4, 5), (6, 7)  # (left, right)
SIDES = ("esquerdo", "direito")
VISIBLE = 0.5  # landmarks below this visibility are treated as missing
MAX_GAP_S = 0.3  # gaps up to this long are interpolated
MAX_MISSING = 0.3  # more than this share of frames without the arm: refuse the video
SMOOTH_S = 0.2  # moving average window
Frame = list[list[float]] | None


class AnalysisError(ValueError):
    """The video can't be analysed; the message (pt-BR) says what to do."""


def _px(frame: list[list[float]], i: int, w: int, h: int) -> tuple[float, float]:
    return frame[i][0] * w, frame[i][1] * h


def _visible(frame: Frame, idx: tuple[int, ...]) -> bool:
    return frame is not None and all(frame[i][2] >= VISIBLE for i in idx)


def _side(frames: list[Frame]) -> int:
    seen = [f for f in frames if f is not None]
    if not seen:
        raise AnalysisError("Não encontrei ninguém no vídeo. Filme com o corpo inteiro no quadro.")

    def vis(s: int) -> float:
        return statistics.fmean(
            statistics.fmean(f[j[s]][2] for j in (SHOULDER, ELBOW, WRIST)) for f in seen
        )

    side = 0 if vis(0) >= vis(1) else 1
    if vis(side) < VISIBLE:
        raise AnalysisError(
            "Não deu para ver o braço. Filme de lado, com o corpo inteiro no quadro e boa luz."
        )
    return side


def camera_ratio(frames: list[Frame], w: int, h: int) -> float | None:
    """Median over the clip of the shoulders' horizontal distance / trunk length (pixels):
    ~0 filmed from the side, high from the front or back. None without a visible trunk.
    The far side is usually hidden in a side view, so only one side has to be visible: the
    detector still places hidden points, and their position is what tells the view."""
    ratios = []
    for f in frames:
        if f is None or not any(_visible(f, (SHOULDER[s], HIP[s])) for s in (0, 1)):
            continue
        (lx, ly), (rx, ry) = _px(f, SHOULDER[0], w, h), _px(f, SHOULDER[1], w, h)
        hx = (f[HIP[0]][0] + f[HIP[1]][0]) / 2 * w
        hy = (f[HIP[0]][1] + f[HIP[1]][1]) / 2 * h
        trunk = math.hypot((lx + rx) / 2 - hx, (ly + ry) / 2 - hy)
        if trunk > 0:
            ratios.append(abs(lx - rx) / trunk)
    return statistics.median(ratios) if ratios else None


def camera_problem(ex: dict[str, Any], ratio: float | None) -> str | None:
    """pt-BR message when the camera is not where ``ex["view"]`` needs it, else None."""
    if ratio is None:
        return None
    view, cam = ex["view"], ex["camera"]
    where = rules.VIEW_WORDS[view]
    if cam["side_max"] <= ratio < cam["front_min"]:
        return f"Parece que o celular ficou na diagonal. Deixe bem {where} e grave de novo."
    if view == "lateral" and ratio >= cam["front_min"]:
        return "Filme de lado: de frente não dá para ver o quanto o braço dobra e estica."
    if view != "lateral" and ratio < cam["side_max"]:
        return f"Filme {where}: de lado não dá para ver esse movimento."
    return None


def _signals(
    frames: list[Frame], side: int, w: int, h: int
) -> tuple[smooth.Signal, smooth.Signal, smooth.Signal]:
    """Per frame: elbow angle, upper arm vs trunk (at the shoulder) and trunk tilt."""
    sh, el, wr, hip = SHOULDER[side], ELBOW[side], WRIST[side], HIP[side]
    elbow: smooth.Signal = []
    arm: smooth.Signal = []
    trunk: smooth.Signal = []
    for f in frames:
        if f is None or not _visible(f, (sh, el, wr, hip)):
            elbow.append(None)
            arm.append(None)
            trunk.append(None)
            continue
        s, e, x, p = (_px(f, i, w, h) for i in (sh, el, wr, hip))
        elbow.append(geometry.joint_angle(s, e, x))
        arm.append(geometry.joint_angle(e, s, p))
        trunk.append(geometry.tilt(p, s))
    return elbow, arm, trunk


def _span(values: smooth.Signal, a: int, b: int) -> list[float]:
    return [v for v in values[a : b + 1] if v is not None]


PHASE_BAND = 0.1  # share of the rep's range still counted as "at" an end position
PHASE_BAND_MIN = 5.0  # degrees


def phases(values: list[float], start: int, bottom: int, end: int, fps: float) -> dict[str, float]:
    """One rep (max -> min -> max of the joint angle) split in four phases, in seconds: at the
    base (extended: before lifting plus after lowering), lifting, at the top (most flexed) and
    lowering; plus the
    degrees lifted and lowered. The phases add up to the rep. Informative only: never a flag
    nor a point (guidelines.md: cadence is not an alert)."""
    a, top, b = values[start], values[bottom], values[end]
    band = max(PHASE_BAND_MIN, PHASE_BAND * (max(a, b) - top))
    left_base = start
    while left_base < bottom and values[left_base] >= a - band:
        left_base += 1
    top_in = bottom
    while top_in > left_base and values[top_in - 1] <= top + band:
        top_in -= 1
    top_out = bottom
    while top_out < end and values[top_out + 1] <= top + band:
        top_out += 1
    back_at_base = end
    while back_at_base > top_out and values[back_at_base - 1] >= b - band:
        back_at_base -= 1

    def secs(frames: int) -> float:
        return round(frames / fps, 2)

    return {
        "base_s": secs(left_base - start + end - back_at_base),
        "ascent_s": secs(top_in - left_base),
        "top_s": secs(top_out - top_in),
        "descent_s": secs(back_at_base - top_out),
        "ascent_deg": round(a - top, 1),
        "descent_deg": round(b - top, 1),
    }


def analyze(
    exercise: str,
    frames: list[Frame],
    fps: float,
    width: int,
    height: int,
    extension_ref: float | None = None,
) -> dict[str, Any]:
    """Reps with their metrics and flags. Raises AnalysisError with a pt-BR hint when the video
    doesn't allow an analysis. ``extension_ref``: the person's own full extension, when known."""
    ex = rules.get(exercise)
    if ex is None:
        raise AnalysisError("exercício sem análise de vídeo")
    side = _side(frames)
    problem = camera_problem(ex, camera_ratio(frames, width, height))
    if problem:
        raise AnalysisError(problem)
    elbow, arm, trunk = _signals(frames, side, width, height)
    missing = sum(v is None for v in elbow) / len(elbow)
    if missing > MAX_MISSING:
        raise AnalysisError(
            f"O braço sumiu em {round(100 * missing)}% do vídeo. Filme de lado, com o corpo "
            "inteiro no quadro e boa luz."
        )
    gap = max(1, round(MAX_GAP_S * fps))
    window = max(1, round(SMOOTH_S * fps)) | 1  # odd
    elbow, arm, trunk = (
        smooth.moving_average(smooth.fill_gaps(s, gap), window) for s in (elbow, arm, trunk)
    )
    min_frames = math.ceil(ex["min_rep_seconds"] * fps)
    found = []
    for a, b in smooth.segments(elbow):
        part = [v for v in elbow[a:b] if v is not None]
        found += [
            (r.start + a, r.bottom + a, r.end + a)
            for r in find_reps(part, ex["min_travel"], min_frames)
        ]
    if not found:
        raise AnalysisError(
            "Não encontrei repetições da rosca nesse vídeo. Filme de lado, a série inteira, "
            "com o braço visível."
        )
    ref = extension_ref if extension_ref is not None else float(ex["extension_ref"])
    reps = []
    for n, (start, bottom, end) in enumerate(found, 1):
        ext, flex = elbow[end], elbow[bottom]
        rep_angles = [v for v in elbow[start : end + 1] if v is not None]
        if ext is None or flex is None or len(rep_angles) != end - start + 1:
            continue  # turning points and reps always lie inside a segment without gaps
        phase = phases(rep_angles, 0, bottom - start, end - start, fps)
        arm_span, trunk_span = _span(arm, start, end), _span(trunk, start, end)
        arm_start = arm[start]
        metrics: dict[str, float | None] = {
            "extension": ext,
            "flexion": flex,
            "extension_gap": ref - ext,
            "shoulder_swing": max(arm_span) - arm_start
            if arm_span and arm_start is not None
            else None,
            "trunk_swing": max(trunk_span) - min(trunk_span) if trunk_span else None,
        }
        reps.append(
            {
                "n": n,
                "start": round(start / fps, 2),
                "end": round(end / fps, 2),
                **{k: None if v is None else round(v, 1) for k, v in metrics.items()},
                "flags": rules.flags(metrics, ex["rules"]),
                **phase,
            }
        )
    return {
        "exercise": exercise,
        "rules_version": ex["rules_version"],
        "side": SIDES[side],
        "fps": fps,
        "frames": len(frames),
        "missing": round(missing, 3),
        "extension_ref": round(ref, 1),
        "reps": reps,
        "series": series(elbow, fps),
    }


MAX_SERIES = 300  # points of the angle curve sent back for the chart


def series(values: smooth.Signal, fps: float) -> dict[str, list[Any]]:
    """The smoothed joint angle over time for the chart, at most MAX_SERIES points evenly
    picked, gaps skipped. Sent back to the phone only: never stored."""
    points = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(points) > MAX_SERIES:
        step = (len(points) - 1) / (MAX_SERIES - 1)
        points = [points[round(k * step)] for k in range(MAX_SERIES)]
    return {
        "t_ms": [round(i * 1000 / fps) for i, _ in points],
        "angle": [round(v, 2) for _, v in points],
    }


MAX_FRAMES = 1800  # 2 min at 15 fps, 1 min at 30 fps
MIN_FPS, MAX_FPS = 5, 30
MAX_SIDE = 8192  # video width/height in pixels


def _number(value: Any) -> TypeGuard[float]:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _side_px(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and 16 <= value <= MAX_SIDE


def validate(body: Any) -> tuple[str, list[Frame], float, int, int]:
    """Strict check of what the phone sent: (exercise, frames, fps, width, height).
    Raises AnalysisError with a pt-BR message; the message never echoes the data."""
    if not isinstance(body, dict):
        raise AnalysisError("corpo inválido")
    extra = set(body) - {"exercise", "fps", "width", "height", "frames"}
    if extra:
        raise AnalysisError(f"campos desconhecidos: {', '.join(sorted(extra)[:5])}")
    exercise = body.get("exercise")
    if not isinstance(exercise, str) or rules.get(exercise) is None:
        raise AnalysisError("exercise: exercício sem análise de vídeo")
    fps = body.get("fps")
    if not _number(fps) or not MIN_FPS <= fps <= MAX_FPS:
        raise AnalysisError(f"fps: número de {MIN_FPS} a {MAX_FPS}")
    width, height = body.get("width"), body.get("height")
    if not (_side_px(width) and _side_px(height)):
        raise AnalysisError(f"width e height: inteiros de 16 a {MAX_SIDE}")
    frames = body.get("frames")
    if not isinstance(frames, list) or not 1 <= len(frames) <= MAX_FRAMES:
        raise AnalysisError(f"frames: lista com 1 a {MAX_FRAMES} quadros")
    for i, frame in enumerate(frames):
        if frame is None:
            continue
        ok = (
            isinstance(frame, list)
            and len(frame) == LANDMARKS
            and all(
                isinstance(p, list)
                and len(p) == 3
                and all(_number(v) for v in p)
                and -1 <= p[0] <= 2
                and -1 <= p[1] <= 2
                and 0 <= p[2] <= 1
                for p in frame
            )
        )
        if not ok:
            raise AnalysisError(
                f"frames[{i}]: null ou {LANDMARKS} pontos [x, y, visibilidade] (x e y de -1 a 2, "
                "visibilidade de 0 a 1)"
            )
    return exercise, frames, float(fps), width, height
