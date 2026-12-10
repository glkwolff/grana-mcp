// "Ao vivo": the camera stays open during the set, the pose detector runs on the phone and
// the reps are counted as they happen (livecount.js), full screen: the count, whether the
// phone sees the joint, and each rep with its alerts as soon as the server has read it
// (preview: the same analysis, nothing stored). On "terminei" the 12 landmarks per frame go
// to the grana like a filmed video, and the result is the server's, like any other set.
// Nothing is recorded: the camera image never leaves the phone and is not kept on it either.
import { useEffect, useRef, useState } from "preact/hooks";
import { LiveCounter, bestSide, frameAngle, stars } from "./livecount.js";
import { loadLandmarker, pick } from "./pose.js";
import { drawSkeleton } from "./skeleton.js";

const FPS = 15; // like a filmed set (docs/treino-spike.md)
const MAX_FRAMES = 1800; // 2 min, the server's limit
const COUNTDOWN = 5; // seconds to get into position before counting
const PREVIEW_MS = 3000; // the server re-reads the set so far this often (and after each rep)
const SEEN_FRAMES = 8; // the "te vejo" light looks at the last ~0.5 s
const JOINT_WORDS = { elbow: "cotovelo", knee: "joelho", hip: "quadril" };
// Server messages that only mean "nothing to show yet", not a problem with the filming.
const NOT_YET = /Não encontrei repetições/;
const COMBOS = [3, 5, 10, 15, 20, 30]; // a chord when the streak of clean reps reaches these


export function liveSupported() {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

// Per-phone choices, remembered (a convenience only: losing them changes nothing else).
function remembered(key, fallback, allowed) {
  try { const v = localStorage.getItem(key); return allowed.includes(v) ? v : fallback; } catch { return fallback; }
}
function remember(key, value) { try { localStorage.setItem(key, value); } catch { /* private mode */ } }

// Sound: a short beep per rep (a lower double beep when the rep had an alert), the voice
// the phone offers to web pages, or nothing. Both are started from the "Começar" tap, which
// iOS requires before any sound.
function makeSound(mode) {
  let ctx = null;
  const synth = typeof window !== "undefined" ? window.speechSynthesis : null;
  if (mode === "bipe") {
    const AC = window.AudioContext || window.webkitAudioContext;
    ctx = AC ? new AC() : null;
  }
  function tone(freq, start, length) {
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = "sine"; o.frequency.value = freq;
    g.gain.setValueAtTime(0.0001, ctx.currentTime + start);
    g.gain.exponentialRampToValueAtTime(0.35, ctx.currentTime + start + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + start + length);
    o.connect(g).connect(ctx.destination);
    o.start(ctx.currentTime + start); o.stop(ctx.currentTime + start + length + 0.02);
  }
  function voice() {
    // The best Portuguese voice the phone has ("Enhanced"/"Premium" when downloaded).
    const all = synth?.getVoices().filter((v) => v.lang?.toLowerCase().startsWith("pt")) || [];
    const br = all.filter((v) => v.lang.toLowerCase().includes("br"));
    const pool = br.length ? br : all;
    return pool.find((v) => /enhanced|premium|aprimorad|neural/i.test(v.name)) || pool[0];
  }
  function say(text) {
    if (!synth) return;
    synth.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "pt-BR"; u.rate = 1.05;
    const v = voice(); if (v) u.voice = v;
    synth.speak(u);
  }
  return {
    unlock() { ctx?.resume?.(); if (mode === "voz") say(" "); },
    go() { if (mode === "bipe" && ctx) tone(660, 0, 0.35); else if (mode === "voz") say("Vai"); },
    tick(n) { if (mode === "bipe" && ctx) tone(1040, 0, 0.12); else if (mode === "voz") say(String(n)); },
    countdown(n) { if (mode === "bipe" && ctx) tone(520, 0, 0.08); else if (mode === "voz") say(String(n)); },
    alert() { if (mode === "bipe" && ctx) { tone(330, 0, 0.12); tone(330, 0.18, 0.12); } },
    combo(n) {
      if (mode === "bipe" && ctx) [784, 988, 1175].forEach((f, k) => tone(f, k * 0.07, 0.16));
      else if (mode === "voz") say(`Combo ${n}`);
    },
    fanfare(n) {
      if (mode === "bipe" && ctx) [523, 659, 784, 1047].slice(0, n + 1).forEach((f, k) => tone(f, k * 0.11, 0.28));
    },
    close() { synth?.cancel(); ctx?.close?.().catch(() => {}); },
  };
}

function Segmented({ label, value, options, onChange }) {
  return (
    <div class="seg-row">
      <span class="seg-label">{label}</span>
      <div class="seg" role="radiogroup" aria-label={label}>
        {options.map(([key, text]) => (
          <button key={key} type="button" role="radio" aria-checked={value === key}
            class={value === key ? "on" : ""} onClick={() => onChange(key)}>{text}</button>
        ))}
      </div>
    </div>
  );
}

export function LiveSet({ pose, cfg, exercise, name, post, best = 0, calibrating, onFrames, onResult, onCancel }) {
  const [state, setState] = useState("idle"); // idle | starting | countdown | counting | sending | summary
  const [combo, setCombo] = useState(0);
  const [bestCombo, setBestCombo] = useState(0);
  const [pop, setPop] = useState(null); // {id, text, kind}: the word that jumps on the screen
  const [summary, setSummary] = useState(null); // the server's answer after "terminei"
  const sound = useRef(null);
  const [count, setCount] = useState(0);
  const [left, setLeft] = useState(COUNTDOWN);
  const [angle, setAngle] = useState(null);
  const [seen, setSeen] = useState(false);
  const [live, setLive] = useState(null); // the server's reading of the set so far
  const [hint, setHint] = useState(""); // the server's filming problem, if any
  const [facing, setFacing] = useState(() => remembered("grana-live-camera", "user", ["user", "environment"]));
  const [soundMode, setSoundMode] = useState(() => remembered("grana-live-sound", "bipe", ["bipe", "voz", "mudo"]));
  const [error, setError] = useState("");
  const videoEl = useRef(null);
  const canvas = useRef(null);
  const run = useRef(null);
  const joint = JOINT_WORDS[cfg.joint];
  const full = state !== "idle";

  function stop(keepSound = false) {
    const r = run.current;
    run.current = null;
    if (!keepSound) { sound.current?.close(); sound.current = null; }
    if (!r) return;
    cancelAnimationFrame(r.raf);
    clearInterval(r.timer);
    r.stream?.getTracks().forEach((t) => t.stop());
    r.landmarker?.close();
    r.wake?.release?.().catch(() => {});
    if (videoEl.current) videoEl.current.srcObject = null;
  }
  useEffect(() => stop, []);
  // Full screen: the page behind must not scroll.
  useEffect(() => {
    if (!full) return undefined;
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = before; };
  }, [full]);

  async function start() {
    setError(""); setCount(0); setLive(null); setHint(""); setAngle(null); setSeen(false);
    setCombo(0); setBestCombo(0); setPop(null); setSummary(null);
    remember("grana-live-camera", facing); remember("grana-live-sound", soundMode);
    sound.current?.close();
    sound.current = makeSound(soundMode);
    const r = { frames: [], counter: new LiveCounter(cfg, FPS), phase: "countdown", last: 0, ts: 0,
      seenLog: [], previewAt: 0, inflight: false, sound: sound.current, seenReps: 0, combo: 0, bestCombo: 0 };
    r.sound.unlock();
    run.current = r;
    setState("starting");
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
    setLeft(n); setState("countdown");
    r.timer = setInterval(() => {
      n -= 1;
      setLeft(n);
      if (n > 0 && n <= 3) r.sound.countdown(n);
      if (n <= 0) {
        clearInterval(r.timer);
        r.phase = "counting"; setState("counting"); r.sound.go();
        setPop({ id: performance.now(), text: "VAI!", kind: "go" });
      }
    }, 1000);
    loop();
  }

  function paint(v, points) {
    const c = canvas.current;
    if (!c) return;
    // The video is shown whole ("contain"): draw over the part of the box it fills.
    const W = c.clientWidth, H = c.clientHeight;
    if (c.width !== W || c.height !== H) { c.width = W; c.height = H; }
    const g = c.getContext("2d");
    g.clearRect(0, 0, W, H);
    if (!points || !v.videoWidth) return;
    const scale = Math.min(W / v.videoWidth, H / v.videoHeight);
    const w = v.videoWidth * scale, h = v.videoHeight * scale;
    g.save(); g.translate((W - w) / 2, (H - h) / 2);
    drawSkeleton(g, points, w, h);
    g.restore();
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
    paint(v, points);
    const frame = points ? points.map((p) => p.map((x) => Math.round(x * 10000) / 10000)) : null;
    // "Te vejo": the joint's three points, on the side seen best in this frame.
    const nowSeen = frame !== null
      && frameAngle(frame, cfg.joint, bestSide([frame], cfg.joint), v.videoWidth, v.videoHeight) !== null;
    r.seenLog.push(nowSeen);
    if (r.seenLog.length > SEEN_FRAMES) r.seenLog.shift();
    const seenNow = r.seenLog.filter(Boolean).length * 2 >= r.seenLog.length;
    if (seenNow !== r.seenShown) { r.seenShown = seenNow; setSeen(seenNow); }
    if (r.phase !== "counting") return;
    r.frames.push(frame);
    const got = r.counter.push(frame, v.videoWidth, v.videoHeight);
    if (got.angle !== null) setAngle(Math.round(got.angle));
    if (got.rep) { setCount(got.count); r.sound.tick(got.count); }
    if (got.rep || now - r.previewAt > PREVIEW_MS) preview(r, v.videoWidth, v.videoHeight);
    if (r.frames.length >= MAX_FRAMES) finish();
  }

  // The same analysis as the final one, on the frames so far, without storing anything.
  function preview(r, width, height) {
    if (r.inflight || r.frames.length < FPS || !post) return;
    r.inflight = true;
    r.previewAt = performance.now();
    const frames = r.frames.slice();
    post("/api/workout/analyze", { exercise, fps: FPS, width, height, frames, preview: true })
      .then((data) => {
        if (run.current !== r) return;
        // Each rep the server has newly read: "BOA!" and the streak, or "QUASE!" and its tip.
        const reps = data.preview.reps;
        for (let k = r.seenReps; k < reps.length; k++) {
          const x = reps[k];
          if (x.flags.length) {
            r.combo = 0;
            r.sound.alert();
            setPop({ id: performance.now() + k, text: "QUASE!", kind: "flag" });
          } else {
            r.combo += 1;
            r.bestCombo = Math.max(r.bestCombo, r.combo);
            if (COMBOS.includes(r.combo)) r.sound.combo(r.combo);
            setPop({ id: performance.now() + k, text: r.combo >= 3 ? `COMBO ×${r.combo}` : "BOA!", kind: "ok" });
          }
        }
        r.seenReps = reps.length;
        setCombo(r.combo); setBestCombo(r.bestCombo);
        setLive(data.preview); setHint("");
      })
      .catch((e) => { if (run.current === r) setHint(NOT_YET.test(e.message) ? "" : e.message); })
      .finally(() => { r.inflight = false; });
  }

  async function finish() {
    const r = run.current;
    const v = videoEl.current;
    if (!r) return;
    const frames = r.frames, width = v?.videoWidth || 0, height = v?.videoHeight || 0;
    const streak = r.bestCombo;
    stop(true); // the sound stays for the end screen
    if (frames.length < FPS) { stop(); setState("idle"); setError("A série foi curta demais para analisar."); return; }
    setState("sending");
    try {
      const data = await onFrames(frames, width, height);
      // The end screen counts from the server's final reading, the one that is stored.
      const final = data.set.reps;
      let run_ = 0, top = 0;
      for (const x of final) { run_ = x.flags.length ? 0 : run_ + 1; top = Math.max(top, run_); }
      setBestCombo(Math.max(streak, top));
      setSummary(data);
      setState("summary");
      sound.current?.fanfare(stars(final.length, data.set.flagged || 0));
    } catch (e) {
      stop();
      setState("idle");
      setError(e.message || String(e));
    }
  }

  function cancel() { stop(); setState("idle"); onCancel(); }
  function details() { const data = summary; stop(); setState("idle"); onResult(data); }

  const reps = live?.reps || [];
  const shown = Math.max(count, reps.length);
  const last = reps[reps.length - 1];
  const status = !seen
    ? { cls: "bad", text: `Não estou vendo o seu ${joint}` }
    : hint ? { cls: "warn", text: hint } : { cls: "ok", text: "Te vejo" };

  return (
    <div class="live">
      {!full && (
        <div class="live-setup">
          {error && <p class="error">{error}</p>}
          <p class="live-lead">A câmera conta as repetições e mostra cada uma na tela, na hora.</p>
          <Segmented label="Câmera" value={facing} onChange={setFacing}
            options={[["user", "Frontal"], ["environment", "Traseira"]]} />
          <Segmented label="Som" value={soundMode} onChange={setSoundMode}
            options={[["bipe", "Bipe"], ["voz", "Voz"], ["mudo", "Mudo"]]} />
          <ul class="live-tips">
            <li>Celular apoiado de lado, pegando o corpo inteiro, da cabeça aos pés.</li>
            <li>Você tem {COUNTDOWN} segundos para ficar em posição depois de começar.</li>
            <li>A imagem não é gravada nem enviada: o grana recebe só os 12 pontos do corpo.</li>
          </ul>
          <button class="primary wide" onClick={start}>Começar</button>
          <button class="link live-back" onClick={cancel}>voltar</button>
        </div>
      )}
      <div class={full ? "live-screen" : "live-screen hidden"} aria-hidden={!full}>
        <div class={facing === "user" ? "live-stage mirror" : "live-stage"}>
          <video ref={videoEl} muted playsInline />
          <canvas ref={canvas} />
        </div>
        <header class="live-top">
          <span class="live-title">{name}</span>
          <button class="live-close" aria-label={state === "summary" ? "fechar" : "cancelar"}
            onClick={state === "summary" ? details : cancel}>✕</button>
        </header>
        {(state === "countdown" || state === "counting") && (
          <div class={`live-pill ${status.cls}`}><span class="dot" />{status.text}</div>
        )}
        <div class="live-center">
          {state === "starting" && <p class="live-msg">Abrindo a câmera…</p>}
          {state === "sending" && <p class="live-msg">Analisando a série…</p>}
          {state === "countdown" && (
            <>
              <div class="live-count zoom" key={left}>{left}</div>
              <p class="live-msg">Fique em posição</p>
            </>
          )}
          {state === "counting" && (
            <>
              <div class="live-count" key={shown}>{shown}</div>
              <p class="live-msg">{shown === 1 ? "repetição" : "repetições"}
                {angle !== null && seen && <span class="live-angle"> · {joint} {angle}°</span>}</p>
            </>
          )}
        </div>
        {pop && state === "counting" && <div class={`live-pop ${pop.kind}`} key={pop.id}>{pop.text}</div>}
        {state === "counting" && combo >= 2 && <div class="live-combo" key={combo}>🔥 combo ×{combo}</div>}
        {state === "summary" && summary && (
          <Summary set={summary.set} best={best} combo={bestCombo} calibrating={calibrating} onDetails={details} />
        )}
        {state === "counting" && (
          <footer class="live-bottom">
            {last ? (
              <div class={last.flags.length ? "live-last flag" : "live-last ok"}>
                <span class="live-last-n">{last.n}</span>
                <span>{last.flags.length ? last.flags.map((f) => f.text).join(" ") : "Boa repetição"}</span>
              </div>
            ) : (
              <div class="live-last wait">As repetições aparecem aqui assim que eu reconhecer a primeira.</div>
            )}
            {reps.length > 1 && (
              <div class="live-dots" aria-label="repetições até agora">
                {reps.map((x) => <span key={x.n} class={x.flags.length ? "flag" : "ok"}>{x.n}</span>)}
              </div>
            )}
            <button class="primary wide live-done" onClick={finish}>Terminei</button>
          </footer>
        )}
      </div>
    </div>
  );
}

// The end screen: stars for the share of clean reps, the longest streak, a record when the
// set beats the person's recent sets of this exercise, and the real points the set earned.
function Summary({ set, best, combo, calibrating, onDetails }) {
  const n = set.reps.length;
  const flagged = set.flagged || 0;
  const got = stars(n, flagged);
  const record = n > 0 && n > best;
  const title = !n ? "Nenhuma repetição reconhecida" : got === 3 ? "Série perfeita!" : got === 2 ? "Mandou bem!" : "Bora de novo!";
  return (
    <div class="live-summary">
      <div class="sum-stars" aria-label={`${got} de 3 estrelas`}>
        {[1, 2, 3].map((k) => <span key={k} class={k <= got ? "on" : ""} style={{ animationDelay: `${k * 0.18}s` }}>★</span>)}
      </div>
      <h2 class="sum-title">{title}</h2>
      <div class="sum-grid">
        <div><strong>{n}</strong><span>repetições</span></div>
        <div><strong>{n - flagged}</strong><span>sem alerta</span></div>
        <div><strong>{combo}</strong><span>maior combo</span></div>
      </div>
      {record && <div class="sum-badge record">🏆 Novo recorde: {n} repetições{best ? ` (antes ${best})` : ""}</div>}
      {set.points > 0 && <div class="sum-badge points">+{set.points} pt no placar</div>}
      {calibrating && n > 0 && <p class="sum-note">Os alertas ainda estão em calibração: as estrelas são só para você acompanhar.</p>}
      <button class="primary wide live-done" onClick={onDetails}>Ver os detalhes da série</button>
    </div>
  );
}
