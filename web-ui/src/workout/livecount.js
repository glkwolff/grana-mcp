// Live rep counting on the phone (Treino, "ao vivo"). Pure: no DOM, no camera, so the same
// file runs in node for tests/test_workout_live.py, which checks it against the server.
//
// The count here is only for the voice during the set. The result that counts (reps, alerts,
// points, ruler) still comes from the server, which re-reads every frame after "terminei"
// (workout/analysis.py). Same geometry and thresholds (exercises.toml, sent in page().analyses
// as `live`), but counted as the frames arrive, so a rep is spoken when it is nearly done
// instead of when the next one starts.

// Landmark indices (pose.js KEEP order), (left, right) for each of the 12 points.
const SH = [0, 1], EL = [2, 3], WR = [4, 5], HIP = [6, 7], KN = [8, 9], AN = [10, 11];
export const JOINTS = { elbow: [SH, EL, WR], knee: [HIP, KN, AN], hip: [SH, HIP, KN] };
export const VISIBLE = 0.5;
const SMOOTH = 3; // frames in the trailing average (~0.2 s at 15 fps, like the server's window)
const SIDE_FRAMES = 15; // frames looked at before picking the side (1 s at 15 fps)
const COUNT_AT = 0.75; // a rep is spoken when the joint is back 75% of the way to the start

/** Angle at b (degrees, 0-180) between b->a and b->c; null when a segment has no length. */
export function jointAngle(a, b, c) {
  const ux = a[0] - b[0], uy = a[1] - b[1], vx = c[0] - b[0], vy = c[1] - b[1];
  const nu = Math.hypot(ux, uy), nv = Math.hypot(vx, vy);
  if (!nu || !nv) return null;
  const cos = Math.max(-1, Math.min(1, (ux * vx + uy * vy) / (nu * nv)));
  return (Math.acos(cos) * 180) / Math.PI;
}

/** The joint's angle in a frame (12 [x, y, visibility], normalized), in pixels like the server. */
export function frameAngle(frame, joint, side, w, h) {
  if (!frame) return null;
  const pts = JOINTS[joint].map((pair) => frame[pair[side]]);
  if (pts.some((p) => p[2] < VISIBLE)) return null;
  const [a, b, c] = pts.map((p) => [p[0] * w, p[1] * h]);
  return jointAngle(a, b, c);
}

/** Which side the detector sees best for `joint`, from the frames so far (0 left, 1 right). */
export function bestSide(frames, joint) {
  const vis = [0, 0];
  for (const f of frames) {
    if (!f) continue;
    for (const s of [0, 1]) for (const pair of JOINTS[joint]) vis[s] += f[pair[s]][2];
  }
  return vis[0] >= vis[1] ? 0 : 1;
}

/**
 * Counts reps as frames arrive. `cfg` is page().analyses[ex].live: {joint, starts, min_travel,
 * min_rep_seconds}. push(frame, w, h) returns {count, rep: true when this frame completed one,
 * angle: the joint's smoothed angle now, null when its points weren't seen}.
 * A rep is start -> turn -> back near the start, with at least min_travel degrees each way.
 */
export class LiveCounter {
  constructor(cfg, fps) {
    this.joint = cfg.joint;
    this.sign = cfg.starts === "flexed" ? -1 : 1; // read upside down, like the server
    this.travel = cfg.min_travel;
    this.minFrames = Math.ceil(cfg.min_rep_seconds * fps);
    this.seen = []; // the first frames, kept until the side is picked
    this.side = null;
    this.recent = [];
    this.i = -1;
    this.count = 0;
    this.state = "top"; // top: waiting to leave the start; down: going to the turn; up: coming back
    this.hi = null; this.hiAt = 0; this.lo = null; this.startAt = 0;
  }

  push(frame, w, h) {
    if (this.side !== null) return this.process(frame, w, h);
    // The first second picks the side; then those frames are counted too.
    this.seen.push(frame);
    if (this.seen.length < SIDE_FRAMES) {
      return { count: this.count, rep: false, angle: frameAngle(frame, this.joint, bestSide([frame], this.joint), w, h) };
    }
    this.side = bestSide(this.seen, this.joint);
    let last = { rep: false, angle: null };
    let rep = false;
    for (const f of this.seen) { last = this.process(f, w, h); rep = last.rep || rep; }
    this.seen = [];
    return { count: this.count, rep, angle: last.angle };
  }

  process(frame, w, h) {
    this.i += 1;
    const a = frameAngle(frame, this.joint, this.side, w, h);
    if (a === null) return { count: this.count, rep: false, angle: null };
    this.recent.push(this.sign * a);
    if (this.recent.length > SMOOTH) this.recent.shift();
    const v = this.recent.reduce((x, y) => x + y, 0) / this.recent.length;
    return { ...this.step(v), angle: this.sign * v };
  }

  step(v) {
    const i = this.i;
    let rep = false;
    if (this.hi === null || (this.state === "top" && v > this.hi)) { this.hi = v; this.hiAt = i; }
    if (this.state === "top" && v <= this.hi - this.travel) {
      this.state = "down"; this.lo = v; this.startAt = this.hiAt;
    } else if (this.state === "down") {
      if (v < this.lo) this.lo = v;
      if (v >= this.lo + this.travel) this.state = "up";
    } else if (this.state === "up") {
      if (v < this.lo) this.lo = v;
      if (v >= this.lo + COUNT_AT * (this.hi - this.lo) && i - this.startAt >= this.minFrames) {
        this.count += 1; rep = true;
        this.state = "top"; this.hi = v; this.hiAt = i;
      } else if (v <= this.lo) {
        this.state = "down"; // went back down without finishing: still the same rep
      }
    }
    return { count: this.count, rep };
  }
}

/** Every frame of a set through a LiveCounter: the count it would have spoken (for tests). */
export function countFrames(cfg, frames, fps, w, h) {
  const c = new LiveCounter(cfg, fps);
  for (const f of frames) c.push(f, w, h);
  return c.count;
}

/** Stars for the end screen of a live set: the share of reps without an alert (0 with no rep
 * at all). Only for the person to follow: never points. */
export function stars(reps, flagged) {
  if (!reps) return 0;
  const clean = (reps - flagged) / reps;
  return clean >= 0.9 ? 3 : clean >= 0.6 ? 2 : 1;
}
