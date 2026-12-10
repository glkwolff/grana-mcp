"""Analysis of one filmed set from the landmarks the phone sent: which side, how many reps and,
per rep, the metrics and the flags. Pure (no database, no network, no LLM). The landmarks are
used here and dropped: only the per-rep metrics leave this module.

Each exercise (exercises.toml) says which joint angle counts the reps (elbow, knee or hip),
whether a rep starts straight or bent, which half is the effort and what is measured.

Each frame is None (no pose) or 12 [x, y, visibility] triples, normalized to the video size,
in the order of web-ui/src/workout/pose.js KEEP: shoulders, elbows, wrists, hips, knees,
ankles, each as (left, right) of the person.
"""

from __future__ import annotations

import itertools
import math
import statistics
from typing import Any, TypeGuard

from grana_mcp.workout import geometry, rules, smooth
from grana_mcp.workout.reps import find_reps

LANDMARKS = 12
SHOULDER, ELBOW, WRIST, HIP = (0, 1), (2, 3), (4, 5), (6, 7)  # (left, right)
KNEE, ANKLE = (8, 9), (10, 11)
# The three points of each joint angle (the angle is at the middle one).
JOINT_POINTS = {
    "elbow": (SHOULDER, ELBOW, WRIST),
    "knee": (HIP, KNEE, ANKLE),
    "hip": (SHOULDER, HIP, KNEE),
}
TRACK_POINTS = {"wrist": WRIST, "shoulder": SHOULDER, "hip": HIP}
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


def _side(frames: list[Frame], joint: str = "elbow") -> int:
    """The side whose ``joint`` (its three points) the detector saw best."""
    seen = [f for f in frames if f is not None]
    if not seen:
        raise AnalysisError("Não encontrei ninguém no vídeo. Filme com o corpo inteiro no quadro.")
    points = JOINT_POINTS[joint]

    def vis(s: int) -> float:
        return statistics.fmean(statistics.fmean(f[j[s]][2] for j in points) for f in seen)

    side = 0 if vis(0) >= vis(1) else 1
    if vis(side) < VISIBLE:
        raise AnalysisError(
            f"Não deu para ver {rules.JOINT_NOUNS[joint]}. Filme de lado, com o corpo inteiro "
            "no quadro e boa luz."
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
        noun = rules.JOINT_NOUNS[ex.get("joint", "elbow")]
        return f"Filme de lado: de frente não dá para ver o quanto {noun} dobra e estica."
    if view != "lateral" and ratio < cam["side_max"]:
        return f"Filme {where}: de lado não dá para ver esse movimento."
    return None


def _thigh(hip: geometry.Point, knee: geometry.Point) -> float:
    """Thigh angle above the horizontal (image y grows downwards): 0 level, positive with the
    hip above the knee."""
    return math.degrees(math.atan2(knee[1] - hip[1], abs(hip[0] - knee[0])))


def _line(s: geometry.Point, p: geometry.Point, a: geometry.Point) -> float | None:
    """How far the shoulder-hip-ankle line bends at the hip, degrees (0 straight)."""
    angle = geometry.joint_angle(s, p, a)
    return None if angle is None else 180 - angle


def _signals(frames: list[Frame], side: int, w: int, h: int) -> dict[str, smooth.Signal]:
    """Per frame, each signal only where its points are visible: the three joint angles,
    upper arm vs trunk at the shoulder ("arm"), trunk tilt, the body line bend and the thigh
    angle."""
    sh, el, wr, hip, kn, an = (j[side] for j in (SHOULDER, ELBOW, WRIST, HIP, KNEE, ANKLE))
    needs: dict[str, tuple[tuple[int, ...], Any]] = {
        "elbow": ((sh, el, wr), lambda p: geometry.joint_angle(p[sh], p[el], p[wr])),
        "knee": ((hip, kn, an), lambda p: geometry.joint_angle(p[hip], p[kn], p[an])),
        "hip": ((sh, hip, kn), lambda p: geometry.joint_angle(p[sh], p[hip], p[kn])),
        "arm": ((sh, el, hip), lambda p: geometry.joint_angle(p[el], p[sh], p[hip])),
        "trunk": ((sh, hip), lambda p: geometry.tilt(p[hip], p[sh])),
        "line": ((sh, hip, an), lambda p: _line(p[sh], p[hip], p[an])),
        "thigh": ((hip, kn), lambda p: _thigh(p[hip], p[kn])),
    }
    out: dict[str, smooth.Signal] = {k: [] for k in needs}
    for f in frames:
        pts = {i: _px(f, i, w, h) for i in (sh, el, wr, hip, kn, an)} if f is not None else {}
        for key, (idx, fn) in needs.items():
            out[key].append(fn(pts) if f is not None and _visible(f, idx) else None)
    return out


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


# --- Ruler (C1): centimetres and metres per second, informative only ---
#
# Segment lengths as a fraction of body height H, from Drillis & Contini (1966) as reproduced
# in D. A. Winter, "Biomechanics and Motor Control of Human Movement", 4th ed., Wiley, 2009,
# Figure 4.1, p. 83: upper arm 0.186 H and forearm 0.146 H (drawn directly); thigh 0.245 H
# (hip at 0.530 H minus knee at 0.285 H) and leg 0.246 H (knee at 0.285 H minus ankle at
# 0.039 H). Winter calls them "a good approximation in the absence of better data". The
# detector's hip point is not exactly the greater trochanter, so the scale is approximate too.
SEGMENTS = (  # (from, to, fraction of H), each on the analysed side
    (SHOULDER, ELBOW, 0.186),
    (ELBOW, WRIST, 0.146),
    (HIP, KNEE, 0.245),
    (KNEE, ANKLE, 0.246),
)
# Per-rep and per-set keys of the ruler. Informative only: never a rule metric, a flag, a
# point nor a "reps in reserve" estimate (guidelines.md: speed is not an alert).
RULER = ("wrist_travel_cm", "peak_velocity_ms")


def _ruler_scale(
    frames: list[Frame],
    side: int,
    w: int,
    h: int,
    person_cm: float | None,
    camera: float | None,
    side_max: float,
) -> float | None:
    """Pixels per centimetre for the analysed side, or None when it can't be trusted: no
    height, camera not clearly from the side, or the legs (knee and ankle) cut off or hidden
    in more than MAX_MISSING of the frames. Median over frames of the four segments summed in
    pixels / their anthropometric length in cm."""
    if not person_cm or camera is None or camera >= side_max:
        return None
    points = {j[side] for seg in SEGMENTS for j in seg[:2]}
    total_cm = sum(f for _, _, f in SEGMENTS) * person_cm
    scales = []
    for f in frames:
        if f is None or not _visible(f, tuple(points)):
            continue
        px = sum(math.dist(_px(f, a[side], w, h), _px(f, b[side], w, h)) for a, b, _ in SEGMENTS)
        scales.append(px / total_cm)
    if len(scales) < (1 - MAX_MISSING) * len(frames):
        return None
    return statistics.median(scales)


def _track(
    frames: list[Frame], point: int, w: int, h: int, gap: int, window: int
) -> tuple[smooth.Signal, smooth.Signal]:
    """One landmark's position in pixels, gap-filled and smoothed like the angles."""
    xs: smooth.Signal = []
    ys: smooth.Signal = []
    for f in frames:
        if f is not None and _visible(f, (point,)):
            x, y = _px(f, point, w, h)
            xs.append(x)
            ys.append(y)
        else:
            xs.append(None)
            ys.append(None)
    xs, ys = (smooth.moving_average(smooth.fill_gaps(s, gap), window) for s in (xs, ys))
    return xs, ys


def ruler(
    xs: smooth.Signal, ys: smooth.Signal, start: int, top: int, fps: float, px_per_cm: float | None
) -> dict[str, float | None]:
    """One rep's effort half (frames ``start`` to ``top``): how far the tracked point went, in
    cm (straight line), and its peak speed then, in m/s. Stored as wrist_travel_cm whatever
    the point (exercises.toml ``track``: wrist, shoulder or hip)."""
    empty: dict[str, float | None] = dict.fromkeys(RULER)
    if not px_per_cm or top <= start:
        return empty
    pts: list[tuple[float, float]] = []
    for x, y in zip(xs[start : top + 1], ys[start : top + 1], strict=True):
        if x is None or y is None:
            return empty
        pts.append((x, y))
    speeds = [math.dist(a, b) * fps for a, b in itertools.pairwise(pts)]  # px/s
    return {
        "wrist_travel_cm": round(math.dist(pts[0], pts[-1]) / px_per_cm, 1),
        "peak_velocity_ms": round(max(speeds) / px_per_cm / 100, 2),
    }


def velocity_loss(reps: list[dict[str, Any]]) -> float | None:
    """Per set: how much slower the last rep's peak lift speed was than the best one, in % of
    the best. None with fewer than 2 reps measured. Informative only."""
    v = [r.get("peak_velocity_ms") for r in reps]
    measured = [float(x) for x in v if x is not None]
    if len(measured) < 2 or v[-1] is None or max(measured) <= 0:
        return None
    return round(100 * (max(measured) - float(v[-1])) / max(measured), 1)


def analyze(
    exercise: str,
    frames: list[Frame],
    fps: float,
    width: int,
    height: int,
    extension_ref: float | None = None,
    person_cm: float | None = None,
) -> dict[str, Any]:
    """Reps with their metrics and flags. Raises AnalysisError with a pt-BR hint when the video
    doesn't allow an analysis. ``extension_ref``: the person's own full extension, when known.
    ``person_cm``: the person's height, for the ruler (cm and m/s); without it the ruler is
    null."""
    ex = rules.get(exercise)
    if ex is None:
        raise AnalysisError("exercício sem análise de vídeo")
    joint, flexed_start = str(ex["joint"]), ex["starts"] == "flexed"
    side = _side(frames, joint)
    camera = camera_ratio(frames, width, height)
    problem = camera_problem(ex, camera)
    if problem:
        raise AnalysisError(problem)
    raw = _signals(frames, side, width, height)
    missing = sum(v is None for v in raw[joint]) / len(frames)
    if missing > MAX_MISSING:
        noun = rules.JOINT_NOUNS[joint]
        raise AnalysisError(
            f"{noun[0].upper()}{noun[1:]} sumiu em {round(100 * missing)}% do vídeo. Filme de "
            "lado, com o corpo inteiro no quadro e boa luz."
        )
    gap = max(1, round(MAX_GAP_S * fps))
    window = max(1, round(SMOOTH_S * fps)) | 1  # odd
    sig = {k: smooth.moving_average(smooth.fill_gaps(v, gap), window) for k, v in raw.items()}
    angle = sig[joint]
    # Reps are found as max -> min -> max; an exercise that starts bent is read upside down.
    counted: smooth.Signal = [None if v is None else -v for v in angle] if flexed_start else angle
    scale = _ruler_scale(
        frames, side, width, height, person_cm, camera, float(ex["camera"]["side_max"])
    )
    track_x, track_y = _track(frames, TRACK_POINTS[ex["track"]][side], width, height, gap, window)
    min_frames = math.ceil(ex["min_rep_seconds"] * fps)
    found = []
    for a, b in smooth.segments(counted):
        part = [v for v in counted[a:b] if v is not None]
        found += [
            (r.start + a, r.bottom + a, r.end + a)
            for r in find_reps(part, ex["min_travel"], min_frames)
        ]
    if not found:
        raise AnalysisError(
            f"Não encontrei repetições de {str(ex['name']).lower()} nesse vídeo. Filme "
            f"{rules.VIEW_WORDS[ex['view']]}, a série inteira, com {rules.JOINT_NOUNS[joint]} "
            "visível."
        )
    ref = extension_ref if extension_ref is not None else float(ex["extension_ref"])
    reps = []
    for n, (start, turn, end) in enumerate(found, 1):
        rep_values = [v for v in counted[start : end + 1] if v is not None]
        if len(rep_values) != end - start + 1:
            continue  # turning points and reps always lie inside a segment without gaps
        straight, bent = (turn, end) if flexed_start else (end, turn)
        metrics = rep_metrics(ex, sig, start, end, straight, bent, ref)
        lift = (start, turn) if ex["lift"] == "first" else (turn, end)
        reps.append(
            {
                "n": n,
                "start": round(start / fps, 2),
                "end": round(end / fps, 2),
                **{k: None if v is None else round(v, 1) for k, v in metrics.items()},
                "flags": rules.flags(metrics, ex["rules"]),
                **phases(rep_values, 0, turn - start, end - start, fps),
                **ruler(track_x, track_y, *lift, fps, scale),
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
        "velocity_loss_pct": velocity_loss(reps),
        "series": series(angle, fps),
    }


def _at(values: smooth.Signal, i: int) -> float | None:
    return values[i] if 0 <= i < len(values) else None


def rep_metrics(
    ex: dict[str, Any],
    sig: dict[str, smooth.Signal],
    start: int,
    end: int,
    straight: int,
    bent: int,
    ref: float,
) -> dict[str, float | None]:
    """One rep's measures: the joint's extension (at its straightest turn) and flexion (at
    its most bent), plus the exercise's ``metrics`` (rules.METRICS). Degrees; None when the
    points it needs were not seen."""
    angle = sig[str(ex["joint"])]
    ext, flex = _at(angle, straight), _at(angle, bent)

    def span(key: str) -> list[float]:
        return _span(sig[key], start, end)

    def swing(key: str) -> float | None:
        values = span(key)
        return max(values) - min(values) if values else None

    arm, arm_start = span("arm"), _at(sig["arm"], start)
    line, knee = span("line"), span("knee")
    lean, thigh = _at(sig["trunk"], bent), _at(sig["thigh"], bent)
    depth = ex.get("depth_ref")
    known: dict[str, float | None] = {
        "extension_gap": None if ext is None else ref - ext,
        "flexion_gap": None if flex is None or depth is None else flex - float(depth),
        "shoulder_swing": max(arm) - arm_start if arm and arm_start is not None else None,
        "trunk_swing": swing("trunk"),
        "body_line": max(line) if line else None,
        "thigh_depth": thigh,
        "trunk_lean": None if lean is None else abs(lean),
        "knee_bend": 180 - min(knee) if knee else None,
    }
    return {"extension": ext, "flexion": flex, **{m: known[m] for m in ex["metrics"]}}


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
