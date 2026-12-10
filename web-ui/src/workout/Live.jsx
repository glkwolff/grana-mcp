// "Ao vivo": the camera stays open during the set, the pose detector runs on the phone and the
// reps are counted out loud as they happen (livecount.js). When the person taps "terminei",
// the same 12 landmarks per frame go to the grana as with a filmed video, and the result
// (reps, alerts, points, ruler) is the server's, like any other set. Nothing is recorded:
// the camera image never leaves the phone and is not kept on it either.
import { useEffect, useRef, useState } from "preact/hooks";
import { drawSkeleton } from "./skeleton.js";
import { LiveCounter } from "./livecount.js";
import { loadLandmarker, pick } from "./pose.js";

const FPS = 15; // like a filmed set (docs/treino-spike.md)
const MAX_FRAMES = 1800; // 2 min, the server's limit
const COUNTDOWN = 5; // seconds to get into position before counting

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

export function LiveSet({ pose, cfg, onFrames, onCancel }) {
  const [state, setState] = useState("idle"); // idle | starting | countdown | counting | sending
  const [count, setCount] = useState(0);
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
  }
  useEffect(() => stop, []);

  async function start() {
    setError(""); setState("starting"); setCount(0);
    say.current("Preparando a câmera"); // also unlocks speech on iOS (needs a tap)
    const r = { frames: [], counter: new LiveCounter(cfg, FPS), phase: "countdown", last: 0, ts: 0 };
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
    if (r.phase !== "counting") return;
    const frame = points ? points.map((p) => p.map((x) => Math.round(x * 10000) / 10000)) : null;
    r.frames.push(frame);
    const got = r.counter.push(frame, v.videoWidth, v.videoHeight);
    if (got.rep) { setCount(got.count); say.current(String(got.count)); }
    if (r.frames.length >= MAX_FRAMES) finish("Tempo máximo de 2 minutos.");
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
        {state === "counting" && <div class="live-big">{count}</div>}
      </div>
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
