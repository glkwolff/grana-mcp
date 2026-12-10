"""What a video analysis can measure, in one place: the per-frame signals and the per-rep
metrics. Everything else reads these registries, so a new measure is one entry here.

An exercise (exercises.toml) never has code of its own: it picks a joint (a signal that
counts the reps), lists the metrics it wants and puts thresholds on them. To add an exercise,
add a block to exercises.toml and point the catalog at it. To add a measure, register it
here:

    @signal("neck", points=("shoulder", "hip"))
    def _neck(p: Points) -> float | None: ...

    @metric("neck_drop", "graus que a cabeça caiu (0 = alinhada)")
    def _neck_drop(rep: Rep) -> float | None: ...

Pure: no database, no network. Angles in degrees; a measure is None when the points it
needs were not seen.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from grana_mcp.workout import geometry

Points = dict[str, geometry.Point]  # landmark name -> pixel position, on the analysed side
Signal = list[float | None]

# The 12 landmarks the phone sends (web-ui/src/workout/pose.js KEEP), (left, right) indices.
LANDMARKS: dict[str, tuple[int, int]] = {
    "shoulder": (0, 1),
    "elbow": (2, 3),
    "wrist": (4, 5),
    "hip": (6, 7),
    "knee": (8, 9),
    "ankle": (10, 11),
}


@dataclass(frozen=True)
class SignalDef:
    name: str
    points: tuple[str, ...]  # all must be visible in a frame for the signal to exist there
    compute: Callable[[Points], float | None]
    joint: bool  # a joint angle that can count reps (exercises.toml ``joint``)


SIGNALS: dict[str, SignalDef] = {}


def signal(
    name: str, points: tuple[str, ...], joint: bool = False
) -> Callable[[Callable[[Points], float | None]], Callable[[Points], float | None]]:
    """Register a per-frame signal computed from the named ``points`` of one side."""

    def add(fn: Callable[[Points], float | None]) -> Callable[[Points], float | None]:
        unknown = set(points) - set(LANDMARKS)
        if unknown or name in SIGNALS:
            raise ValueError(f"sinal {name}: pontos {unknown or ''} ou nome repetido")
        SIGNALS[name] = SignalDef(name, points, fn, joint)
        return fn

    return add


@dataclass(frozen=True)
class Rep:
    """One rep as the metrics see it: every signal (gap-filled and smoothed) over the whole
    set, the rep's frame indices and the exercise's settings."""

    signals: dict[str, Signal]
    start: int
    end: int
    straight: int  # frame where the counting joint is straightest
    bent: int  # frame where it is most bent
    extension_ref: float
    exercise: dict[str, Any]

    def at(self, name: str, i: int) -> float | None:
        values = self.signals[name]
        return values[i] if 0 <= i < len(values) else None

    def span(self, name: str) -> list[float]:
        return [v for v in self.signals[name][self.start : self.end + 1] if v is not None]

    @property
    def extension(self) -> float | None:
        return self.at(str(self.exercise["joint"]), self.straight)

    @property
    def flexion(self) -> float | None:
        return self.at(str(self.exercise["joint"]), self.bent)


@dataclass(frozen=True)
class MetricDef:
    name: str
    unit: str  # pt-BR: what the number means (the written report shows it)
    compute: Callable[[Rep], float | None]
    needs: tuple[str, ...]  # exercises.toml keys the metric reads (checked on load)


METRICS: dict[str, MetricDef] = {}


def metric(
    name: str, unit: str, needs: tuple[str, ...] = ()
) -> Callable[[Callable[[Rep], float | None]], Callable[[Rep], float | None]]:
    """Register a per-rep metric. ``needs``: settings the exercise must declare to use it."""

    def add(fn: Callable[[Rep], float | None]) -> Callable[[Rep], float | None]:
        if name in METRICS:
            raise ValueError(f"métrica repetida: {name}")
        METRICS[name] = MetricDef(name, unit, fn, needs)
        return fn

    return add


def joints() -> tuple[str, ...]:
    return tuple(k for k, s in SIGNALS.items() if s.joint)


def compute_signals(points_per_frame: list[Points | None]) -> dict[str, Signal]:
    """Every registered signal, per frame: None where the frame has no pose or one of the
    signal's points was not seen (``points_per_frame`` holds only the visible points)."""
    out: dict[str, Signal] = {k: [] for k in SIGNALS}
    for pts in points_per_frame:
        for key, s in SIGNALS.items():
            ok = pts is not None and all(p in pts for p in s.points)
            out[key].append(s.compute(pts) if ok and pts is not None else None)
    return out


def rep_metrics(rep: Rep) -> dict[str, float | None]:
    """The rep's extension and flexion plus every metric its exercise lists."""
    return {
        "extension": rep.extension,
        "flexion": rep.flexion,
        **{m: METRICS[m].compute(rep) for m in rep.exercise["metrics"]},
    }


# --- signals -------------------------------------------------------------------------------


@signal("elbow", ("shoulder", "elbow", "wrist"), joint=True)
def _elbow(p: Points) -> float | None:
    return geometry.joint_angle(p["shoulder"], p["elbow"], p["wrist"])


@signal("knee", ("hip", "knee", "ankle"), joint=True)
def _knee(p: Points) -> float | None:
    return geometry.joint_angle(p["hip"], p["knee"], p["ankle"])


@signal("hip", ("shoulder", "hip", "knee"), joint=True)
def _hip(p: Points) -> float | None:
    return geometry.joint_angle(p["shoulder"], p["hip"], p["knee"])


@signal("arm", ("shoulder", "elbow", "hip"))
def _arm(p: Points) -> float | None:
    """Upper arm vs trunk, at the shoulder."""
    return geometry.joint_angle(p["elbow"], p["shoulder"], p["hip"])


@signal("trunk", ("shoulder", "hip"))
def _trunk(p: Points) -> float | None:
    """Trunk tilt from the vertical, signed."""
    return geometry.tilt(p["hip"], p["shoulder"])


@signal("line", ("shoulder", "hip", "ankle"))
def _line(p: Points) -> float | None:
    """How far the shoulder-hip-ankle line bends at the hip (0 straight)."""
    angle = geometry.joint_angle(p["shoulder"], p["hip"], p["ankle"])
    return None if angle is None else 180 - angle


@signal("thigh", ("hip", "knee"))
def _thigh(p: Points) -> float | None:
    """Thigh angle above the horizontal (image y grows downwards): positive, hip above knee."""
    hip, knee = p["hip"], p["knee"]
    return math.degrees(math.atan2(knee[1] - hip[1], abs(hip[0] - knee[0])))


# --- metrics -------------------------------------------------------------------------------


@metric("extension_gap", "graus que faltaram para esticar até a referência")
def _extension_gap(r: Rep) -> float | None:
    ext = r.extension
    return None if ext is None else r.extension_ref - ext


@metric(
    "flexion_gap",
    "graus que faltaram para dobrar até a profundidade de referência",
    needs=("depth_ref",),
)
def _flexion_gap(r: Rep) -> float | None:
    flex = r.flexion
    return None if flex is None else flex - float(r.exercise["depth_ref"])


@metric("shoulder_swing", "graus que o braço foi para a frente no ombro")
def _shoulder_swing(r: Rep) -> float | None:
    arm, first = r.span("arm"), r.at("arm", r.start)
    return max(arm) - first if arm and first is not None else None


@metric("trunk_swing", "graus que o tronco balançou")
def _trunk_swing(r: Rep) -> float | None:
    trunk = r.span("trunk")
    return max(trunk) - min(trunk) if trunk else None


@metric("body_line", "graus que a linha ombro-quadril-tornozelo dobrou (0 = corpo reto)")
def _body_line(r: Rep) -> float | None:
    line = r.span("line")
    return max(line) if line else None


@metric(
    "thigh_depth",
    "graus da coxa acima da horizontal no ponto mais baixo (0 = paralela ao chão)",
)
def _thigh_depth(r: Rep) -> float | None:
    return r.at("thigh", r.bent)


@metric("trunk_lean", "graus do tronco em relação à vertical no ponto mais baixo")
def _trunk_lean(r: Rep) -> float | None:
    lean = r.at("trunk", r.bent)
    return None if lean is None else abs(lean)


@metric("knee_bend", "graus que o joelho dobrou (0 = reto)")
def _knee_bend(r: Rep) -> float | None:
    knee = r.span("knee")
    return 180 - min(knee) if knee else None
