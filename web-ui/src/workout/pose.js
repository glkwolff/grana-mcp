// Pose detection on the phone (MediaPipe Pose Landmarker, @mediapipe/tasks-vision 1.3.0).
// The video never leaves the device: frames are read from a local blob: URL and only a few
// landmark coordinates come out of here. The WASM runtime and the model are served by this
// app (/workout-model/...), downloaded once on the PC; the phone never talks to Google.

// The 12 landmarks the server needs (BlazePose indices): shoulders, elbows, wrists, hips,
// knees, ankles. Order matters: the server reads them positionally.
export const KEEP = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28];

/** Create a landmarker. `pose` is page().pose from /api/workout (available, loader, wasm, models). */
export async function loadLandmarker(pose, { model = "lite", delegate = "CPU" } = {}) {
  if (!pose?.available) throw new Error("O detector de pose não foi baixado no PC: rode grana-mcp web modelo-treino.");
  const url = pose.models[model];
  if (!url) throw new Error(`modelo ${model} não baixado no PC`);
  const { PoseLandmarker } = await import("@mediapipe/tasks-vision");
  // WasmFileset passed directly (no FilesetResolver, which would probe for SIMD on a CDN path).
  const fileset = { wasmLoaderPath: pose.loader, wasmBinaryPath: pose.wasm };
  return PoseLandmarker.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: url, delegate },
    runningMode: "VIDEO",
    numPoses: 1,
  });
}

/** The connections between landmarks, for drawing a skeleton (loaded on demand). */
export async function connections() {
  const { PoseLandmarker } = await import("@mediapipe/tasks-vision");
  return PoseLandmarker.POSE_CONNECTIONS;
}

/** Load a File into a detached <video> element ready for seeking. Caller revokes video.src. */
export function openVideo(file) {
  return new Promise((resolve, reject) => {
    const video = document.createElement("video");
    video.muted = true;
    video.playsInline = true;
    video.preload = "auto";
    video.onloadeddata = () => resolve(video);
    video.onerror = () => reject(new Error("Não consegui abrir esse vídeo neste aparelho."));
    video.src = URL.createObjectURL(file);
  });
}

export function closeVideo(video) {
  if (!video) return;
  const src = video.src;
  video.removeAttribute("src");
  video.load();
  if (src.startsWith("blob:")) URL.revokeObjectURL(src);
}

function seek(video, t) {
  return new Promise((resolve) => {
    video.addEventListener("seeked", () => resolve(), { once: true });
    video.currentTime = t;
  });
}

// The server accepts x and y from -1 to 2 (the picture is 0 to 1). With part of the body out
// of the picture the detector guesses points far outside it: those go as not seen
// (visibility 0, position clamped), instead of making the server refuse the whole set.
const MIN_XY = -1, MAX_XY = 2;
const inside = (v) => Number.isFinite(v) && v >= MIN_XY && v <= MAX_XY;
const clamp = (v) => (Number.isFinite(v) ? Math.min(MAX_XY, Math.max(MIN_XY, v)) : 0);

export function pick(result) {
  const all = result.landmarks?.[0];
  if (!all) return null;
  return KEEP.map((i) => {
    const p = all[i];
    const vis = Number.isFinite(p.visibility) ? Math.min(1, Math.max(0, p.visibility)) : 0;
    return [clamp(p.x), clamp(p.y), inside(p.x) && inside(p.y) ? vis : 0];
  });
}

function stats(times) {
  if (!times.length) return { p50: null, p95: null };
  const s = [...times].sort((a, b) => a - b);
  const at = (q) => s[Math.min(s.length - 1, Math.floor(q * s.length))];
  return { p50: at(0.5), p95: at(0.95) };
}

/**
 * Run the landmarker over the whole video.
 * method "seek": seek to each 1/fps step and wait for `seeked` (deterministic, any speed).
 * method "rvfc": play the video and take whatever frames requestVideoFrameCallback hands over
 * (real time; slow inference drops frames).
 * Returns { frames: [{t, points|null}], width, height, ms: [...per frame], total }.
 */
export async function analyze(landmarker, video, { fps = 15, method = "seek", onProgress, keepFrame } = {}) {
  const duration = video.duration;
  if (!Number.isFinite(duration) || duration <= 0) throw new Error("vídeo sem duração");
  const frames = [];
  const ms = [];
  let last = -1;
  const run = (t) => {
    // VIDEO mode requires strictly increasing timestamps (ms).
    const ts = Math.max(last + 1, Math.round(t * 1000));
    last = ts;
    const t0 = performance.now();
    let points = null;
    landmarker.detectForVideo(video, ts, (result) => { points = pick(result); keepFrame?.(t, result); });
    ms.push(performance.now() - t0);
    frames.push({ t, points });
    onProgress?.(Math.min(1, t / duration));
  };
  const start = performance.now();
  if (method === "rvfc") {
    if (!("requestVideoFrameCallback" in HTMLVideoElement.prototype)) throw new Error("requestVideoFrameCallback não existe neste navegador");
    await seek(video, 0);
    await new Promise((resolve, reject) => {
      const step = (_now, meta) => {
        run(meta.mediaTime);
        if (!video.ended) video.requestVideoFrameCallback(step);
      };
      video.onended = () => resolve();
      video.requestVideoFrameCallback(step);
      video.play().catch(reject);
    });
  } else {
    for (let t = 0; t < duration; t += 1 / fps) {
      await seek(video, t);
      run(t);
    }
  }
  onProgress?.(1);
  return { frames, width: video.videoWidth, height: video.videoHeight, ms, total: performance.now() - start, ...stats(ms) };
}
