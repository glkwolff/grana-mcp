// "Ao vivo": the camera stays open during the set, the pose detector runs on the phone and the
// reps are counted out loud as they happen (livecount.js). When the person taps "terminei",
// the same 12 landmarks per frame go to the grana as with a filmed video, and the result
// (reps, alerts, points, ruler) is the server's, like any other set. Nothing is recorded:
// the camera image never leaves the phone and is not kept on it either.
import { useEffect, useRef, useState } from "preact/hooks";
import { drawSkeleton } from "./skeleton.js";
import { LiveCounter, bestSide, frameAngle } from "./livecount.js";
import { loadLandmarker, pick } from "./pose.js";

const FPS = 15; // like a filmed set (docs/treino-spike.md)
const MAX_FRAMES = 1800; // 2 min, the server's limit
const COUNTDOWN = 5; // seconds to get into position before counting
const PREVIEW_MS = 3000; // the server re-reads the set so far this often (and after each rep)
const SEEN_FRAMES = 8; // the "estou te vendo" light looks at the last ~0.5 s
const JOINT_WORDS = { elbow: "cotovelo", knee: "joelho", hip: "quadril" };
// Server messages that only mean "nothing to show yet", not a problem with the filming.
const NOT_YET = /Não encontrei repetições/;

export function liveSupported() {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

function voice() {
  const synth = typeof window !== "undefined" ? window.speechSynthesis : null;
  const pt = () => synth?.getVoices().find((v) => v.lang?.toLowerCase().startsWith("pt"));
  return (text) => {
    if (!synth) return;
    synth.cancel(); // never let numbers pile up behind a slow voice
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "pt-BR";
    const v = pt();
    if (v) u.voice = v;
    u.rate = 1.1;
    synth.speak(u);
  };
}

export function LiveSet({ pose, cfg, exercise, post, onFrames, onCancel }) {
  const [state, setState] = useState("idle"); // idle | starting | countdown | counting | sending
  const [count, setCount] = useState(0);
  const [angle, setAngle] = useState(null);
  const [seen, setSeen] = useState(true);
  const [live, setLive] = useState(null); // the server's reading of the set so far
  const [hint, setHint] = useState(""); // the server's filming problem, if any
  const [left, setLeft] = useState(COUNTDOWN);
  const [facing, setFacing] = useState("environment");
  const [error, setError] = useState("");
  const videoEl = useRef(null);
  const canvas = useRef(null);
  const run = useRef(null); // {stream, landmarker, raf, frames, counter, phase, wake, last, ts}
  const say = useRef(voice());

  function stop() {
    const r = run.current;
    run.current = null;
    if (!r) return;
    cancelAnimationFrame(r.raf);
    clearInterval(r.timer);
    r.stream?.getTracks().forEach((t) => t.stop());
    r.landmarker?.close();
    r.wake?.release?.().catch(() => {});
    if (videoEl.current) videoEl.current.srcObject = null;
    const c = canvas.current; // the last skeleton must not stay drawn over the page
    if (c) { c.getContext("2d").clearRect(0, 0, c.width, c.height); c.width = 0; c.height = 0; }
  }
  useEffect(() => stop, []);

  async function start() {
    setError(""); setState("starting"); setCount(0); setLive(null); setHint(""); setAngle(null);
    say.current("Preparando a câmera"); // also unlocks speech on iOS (needs a tap)
    const r = { frames: [], counter: new LiveCounter(cfg, FPS), phase: "countdown", last: 0, ts: 0,
      seenLog: [], previewAt: 0, inflight: false };
    run.current = r;
    try {
      r.stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: facing, width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      const v = videoEl.current;
      v.srcObject = r.stream;
      await v.play();
      r.landmarker = await loadLandmarker(pose, { model: "lite", delegate: "CPU" });
      r.wake = await navigator.wakeLock?.request("screen").catch(() => null);
    } catch (e) {
      stop();
      setState("idle");
      setError(e?.name === "NotAllowedError"
        ? "Sem permissão para a câmera. Libere a câmera para o grana nas configurações do navegador."
        : e.message || "Não deu para abrir a câmera.");
      return;
    }
    // Countdown: frames are shown but not kept, so getting into position isn't a rep.
    let n = COUNTDOWN;
    setLeft(n); setState("countdown"); say.current("Fique em posição");
    r.timer = setInterval(() => {
      n -= 1;
      setLeft(n);
      if (n > 0 && n <= 3) say.current(String(n));
      if (n <= 0) {
        clearInterval(r.timer);
        r.phase = "counting"; setState("counting"); say.current("Vai");
      }
    }, 1000);
    loop();
  }

  function loop() {
    const r = run.current;
    if (!r) return;
    r.raf = requestAnimationFrame(loop);
    const now = performance.now();
    if (now - r.last < 1000 / FPS - 2) return;
    r.last = now;
    const v = videoEl.current;
    if (!v || v.readyState < 2) return;
    r.ts = Math.max(r.ts + 1, Math.round(now)); // VIDEO mode wants increasing timestamps
    let points = null;
    r.landmarker.detectForVideo(v, r.ts, (res) => { points = pick(res); });
    const c = canvas.current;
    if (c) {
      c.width = v.clientWidth; c.height = v.clientHeight;
      const g = c.getContext("2d");
      g.clearRect(0, 0, c.width, c.height);
      if (points) drawSkeleton(g, points, c.width, c.height);
    }
    const frame = points ? points.map((p) => p.map((x) => Math.round(x * 10000) / 10000)) : null;
    // "Estou te vendo?": the joint's three points, on the side seen best in this frame.
    const now_seen = frame !== null
      && frameAngle(frame, cfg.joint, bestSide([frame], cfg.joint), v.videoWidth, v.videoHeight) !== null;
    r.seenLog.push(now_seen);
    if (r.seenLog.length > SEEN_FRAMES) r.seenLog.shift();
    const seenNow = r.seenLog.filter(Boolean).length * 2 >= r.seenLog.length;
    if (seenNow !== r.seenShown) { r.seenShown = seenNow; setSeen(seenNow); }
    if (r.phase !== "counting") return;
    r.frames.push(frame);
    const got = r.counter.push(frame, v.videoWidth, v.videoHeight);
    if (got.angle !== null) setAngle(Math.round(got.angle));
    if (got.rep) { setCount(got.count); say.current(String(got.count)); }
    if (got.rep || now - r.previewAt > PREVIEW_MS) preview(r, v.videoWidth, v.videoHeight);
    if (r.frames.length >= MAX_FRAMES) finish("Tempo máximo de 2 minutos.");
  }

  // The same analysis as the final one, on the frames so far, without storing anything: the
  // screen shows each rep with its alerts while the set goes on.
  function preview(r, width, height) {
    if (r.inflight || r.frames.length < FPS || !post) return;
    r.inflight = true;
    r.previewAt = performance.now();
    const frames = r.frames.slice();
    post("/api/workout/analyze", { exercise, fps: FPS, width, height, frames, preview: true })
      .then((data) => { if (run.current === r) { setLive(data.preview); setHint(""); } })
      .catch((e) => { if (run.current === r) setHint(NOT_YET.test(e.message) ? "" : e.message); })
      .finally(() => { r.inflight = false; });
  }

  async function finish(why) {
    const r = run.current;
    const v = videoEl.current;
    if (!r) return;
    const frames = r.frames, width = v?.videoWidth || 0, height = v?.videoHeight || 0;
    stop();
    say.current(why ? `${why} Analisando.` : "Pronto. Analisando.");
    if (frames.length < FPS) { setState("idle"); setError("A série foi curta demais para analisar."); return; }
    setState("sending");
    try {
      await onFrames(frames, width, height);
    } catch (e) {
      setState("idle");
      setError(e.message || String(e));
    }
  }

  function cancel() { stop(); window.speechSynthesis?.cancel(); onCancel(); }

  const busy = state === "starting" || state === "sending";
  return (
    <div class="live">
      {error && <p class="error">{error}</p>}
      <div class="film-video live-video">
        <video ref={videoEl} muted playsInline />
        <canvas ref={canvas} />
        {state === "countdown" && <div class="live-big">{left}</div>}
        {state === "counting" && <div class="live-big">{Math.max(count, live?.reps.length || 0)}</div>}
        {(state === "countdown" || state === "counting") && (
          <div class={seen ? "live-seen ok" : "live-seen bad"}>
            {seen ? "✓ te vejo" : `não vejo o ${JOINT_WORDS[cfg.joint]}`}
            {state === "counting" && angle !== null && seen && <> · {JOINT_WORDS[cfg.joint]} {angle}°</>}
          </div>
        )}
      </div>
      {(state === "countdown" || state === "counting") && <LiveStatus seen={seen} hint={hint} live={live} joint={JOINT_WORDS[cfg.joint]} />}
      {state === "idle" && (
        <>
          <ul class="small muted rules">
            <li>Apoie o celular e deixe o volume ligado: ele conta as repetições em voz alta.</li>
            <li>Depois de "começar" você tem {COUNTDOWN} segundos para ficar em posição.</li>
            <li>A imagem da câmera não é gravada nem enviada: o grana recebe só os 12 pontos do corpo, como num vídeo.</li>
          </ul>
          <p class="small">
            <label><input type="checkbox" checked={facing === "user"}
              onChange={(e) => setFacing(e.currentTarget.checked ? "user" : "environment")} /> usar a câmera da frente (para ver a tela)</label>
          </p>
          <button class="primary wide" onClick={start}>Começar</button>
          <p class="small"><button class="link" onClick={cancel}>voltar</button></p>
        </>
      )}
      {state === "starting" && <p>Abrindo a câmera e o detector…</p>}
      {(state === "countdown" || state === "counting") && (
        <button class="primary wide" onClick={() => finish()}>Terminei</button>
      )}
      {state === "sending" && <p>Analisando a série…</p>}
      {busy && <p class="small"><button class="link" onClick={cancel}>cancelar</button></p>}
    </div>
  );
}

// Under the camera, while the set goes on: what is wrong with the filming, if anything, and
// each rep the server has read so far, newest first, with its alerts.
function LiveStatus({ seen, hint, live, joint }) {
  const reps = live?.reps || [];
  return (
    <div class="live-status">
      {!seen && <p class="error">Não estou vendo o seu {joint}. Deixe o celular de lado, mais longe, com o corpo inteiro no quadro e boa luz.</p>}
      {hint && <p class="error">{hint}</p>}
      {reps.length === 0 && !hint && <p class="muted small">As repetições aparecem aqui assim que eu reconhecer a primeira.</p>}
      {reps.length > 0 && (
        <ol class="live-reps" reversed>
          {[...reps].reverse().map((r) => (
            <li key={r.n} class={r.flags.length ? "flag" : "ok"}>
              <strong>{r.n}</strong> {r.flags.length ? r.flags.map((f) => f.text).join(" ") : "✓ boa"}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
