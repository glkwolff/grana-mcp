// Filming a set: the person picks or records a video, the pose detector runs on the phone,
// and only 12 landmarks per frame go to the grana, which counts the reps and returns advice.
// The video never leaves the phone; the landmarks stay in memory here only to draw the
// skeleton over the video, and are dropped when this closes.
import { useEffect, useRef, useState } from "preact/hooks";
import { Markdown } from "../markdown.jsx";
import { LiveSet, liveSupported } from "./Live.jsx";
import { analyze, closeVideo, loadLandmarker, openVideo } from "./pose.js";
import { drawSkeleton } from "./skeleton.js";

const FPS = 15; // frames analysed per second (docs/treino-spike.md)
const MAX_SECONDS = 62;
const round = (v) => Math.round(v * 10000) / 10000;
const sec = (v) => `${v.toFixed(1).replace(".", ",")} s`;
// How the app names a set's phases and its effort half (server: rules.words). Sets of an
// exercise without words read like a curl.
const CURL_WORDS = { phases: ["subida", "topo", "descida"], lift: 0, track: "punho", angle: "Ângulo do cotovelo" };
export const wordsOf = (set) => set?.words || CURL_WORDS;

export const LABELS = [
  ["boa", "boa"],
  ["ruim", "ruim"],
  ["roubei", "roubei de propósito"],
  ["nao_sei", "não sei"],
];

export function LabelButtons({ set, onLabel, busy }) {
  return (
    <div class="label-row">
      <span class="muted small">Como foi essa série?</span>
      {LABELS.map(([key, text]) => (
        <button key={key} class={set.label === key ? "chip on" : "chip"} disabled={busy}
          onClick={() => onLabel(set.id, set.label === key ? null : key)}>{text}</button>
      ))}
    </div>
  );
}

export function SetResult({ set, calibrating }) {
  const w = wordsOf(set);
  const [first, turn, second] = w.phases;
  const lift = w.phases[w.lift];
  return (
    <div class="set-result">
      <p><strong>{set.reps.length} repetições</strong>
        {set.flagged ? <span class="muted"> · {set.flagged} com alerta</span> : <span class="muted"> · nenhum alerta</span>}
        {set.points != null && <span class="num"> · {set.points > 0 ? `+${set.points} pt (${set.points_why})` : `0 pt: ${set.points_why}`}</span>}
      </p>
      <ol class="reps small">
        {set.reps.map((r) => (
          <li key={r.n}>
            <span class="muted">{r.start.toFixed(1).replace(".", ",")}–{r.end.toFixed(1).replace(".", ",")} s</span>
            {r.flags.length ? r.flags.map((f) => <span key={f.key} class="flag"> {f.text}</span>) : <span> ✓</span>}
            {r.ascent_s != null && (
              <span class="muted phases"> · {first} {sec(r.ascent_s)} · {turn} {sec(r.top_s)} · {second} {sec(r.descent_s)}</span>
            )}
            {r.wrist_travel_cm != null && (
              <span class="muted ruler"> · {w.track} percorreu {num(r.wrist_travel_cm)} cm na {lift} · pico {num(r.peak_velocity_ms, 2)} m/s</span>
            )}
          </li>
        ))}
      </ol>
      <RulerNote set={set} />
      {set.next_session?.length > 0 && (
        <div class="small">
          <strong>Na próxima série:</strong>
          <ol>{set.next_session.map((t) => <li key={t}>{t}</li>)}</ol>
        </div>
      )}
      {calibrating && <p class="muted small">Os alertas estão em calibração: são só para você e ainda não valem ponto.</p>}
    </div>
  );
}

// C1: centimetres and m/s from the person's height. Informative only: never an alert or a point.
function RulerNote({ set }) {
  const measured = set.reps.some((r) => r.wrist_travel_cm != null);
  if (!measured) {
    return <p class="muted small">Para ver centímetros e velocidade: cadastre sua altura e filme de lado, com o corpo inteiro (até os pés) no quadro.</p>;
  }
  return (
    <p class="muted small">
      {set.velocity_loss_pct != null && <>Na {wordsOf(set).phases[wordsOf(set).lift]}, a última repetição foi {num(set.velocity_loss_pct)}% mais lenta que a mais rápida. </>}
      Medidas aproximadas, pela sua altura: só para acompanhar, não viram alerta nem ponto.
    </p>
  );
}

// The written report (C2): only when the person asks. The model gets this set's metrics,
// never the video or the landmarks; the server writes it in the background and pushes a
// notification when it is ready.
export function SetReport({ set, busy, onReport }) {
  const st = set.report_state;
  return (
    <div class="set-report small">
      {st === "pronto" && <div class="report-text"><strong>Relatório escrito</strong><Markdown text={set.report} /></div>}
      {st === "gerando" && <p class="muted">Escrevendo o relatório… você recebe um aviso quando ficar pronto.</p>}
      {st === "erro" && <p class="error">Não deu para escrever o relatório.</p>}
      {st !== "gerando" && (
        <>
          <button class="link" disabled={busy} onClick={() => onReport(set.id)}>
            {st === "pronto" ? "escrever de novo" : st === "erro" ? "tentar de novo" : "pedir relatório escrito"}
          </button>
          {!st && <p class="muted">As medidas desta série (nunca o vídeo) vão para o assistente escrever o relatório. Conta no seu limite de perguntas.</p>}
        </>
      )}
    </div>
  );
}

const avg = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
const num = (v, d = 0) => v.toFixed(d).replace(".", ",");

/** C3: the visible message for the chat, from what the person already sees: never video or
 * landmarks. The person reads it in the chat box and decides whether to send it. */
export function explainText(set) {
  const day = `${set.day.slice(8, 10)}/${set.day.slice(5, 7)}`;
  const lines = [`Me explica esta série filmada de ${set.name} (${day}): ${set.reps.length} repetições, ${set.flagged || 0} com alerta.`];
  for (const r of set.reps) {
    const flags = r.flags.map((f) => f.text).join("; ");
    lines.push(`${r.n}) ${flags ? `alerta: ${flags}` : "sem alerta"}${r.extension != null ? ` · estica ${num(r.extension)}°, dobra ${num(r.flexion)}°` : ""}`);
  }
  const w = wordsOf(set);
  const up = avg(set.reps.filter((r) => r.ascent_s != null).map((r) => r.ascent_s));
  const down = avg(set.reps.filter((r) => r.descent_s != null).map((r) => r.descent_s));
  if (up != null && down != null) lines.push(`Média: ${w.phases[0]} ${num(up, 1)} s, ${w.phases[2]} ${num(down, 1)} s.`);
  const cm = avg(set.reps.filter((r) => r.wrist_travel_cm != null).map((r) => r.wrist_travel_cm));
  const ms = set.reps.filter((r) => r.peak_velocity_ms != null).map((r) => r.peak_velocity_ms);
  if (cm != null && ms.length) {
    const lift = w.phases[w.lift];
    let ruler = `Régua (aproximada, pela altura): o ${w.track} percorreu ${num(cm)} cm em média na ${lift}, pico de ${num(Math.max(...ms), 2)} m/s`;
    if (set.velocity_loss_pct != null) ruler += `; a última repetição foi ${num(set.velocity_loss_pct)}% mais lenta que a mais rápida`;
    lines.push(`${ruler}.`);
  }
  return lines.join("\n");
}

export function ExplainButton({ set, onAsk }) {
  if (!onAsk) return null;
  return (
    <p class="small">
      <button class="link" onClick={() => onAsk(explainText(set), { draft: true })}>explicar no chat</button>
      <span class="muted"> · o resumo aparece no chat para você revisar antes de enviar</span>
    </p>
  );
}

// The elbow angle over the set (from the analysis, never stored), one mark per rep: green
// when clean, red with an alert. Tapping a rep seeks the video to its start. Reps show up
// one by one, as a simple animation over a result that is already complete.
export function SetChart({ series, reps, onSeek, label = "Ângulo do cotovelo" }) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    setShown(0);
    const id = setInterval(() => setShown((n) => (n >= reps.length ? n : n + 1)), 150);
    return () => clearInterval(id);
  }, [series, reps]);
  if (!series?.t_ms?.length) return null;
  const W = 300, H = 80, PAD = 6;
  const tMax = Math.max(series.t_ms[series.t_ms.length - 1], 1);
  const lo = Math.min(...series.angle), hi = Math.max(...series.angle);
  const x = (ms) => (ms / tMax) * W;
  const y = (a) => H - PAD - ((a - lo) / Math.max(hi - lo, 1)) * (H - 2 * PAD);
  const until = shown >= reps.length ? tMax : (reps[shown]?.start ?? 0) * 1000;
  const path = series.t_ms
    .map((t, i) => (t <= until ? `${i ? "L" : "M"}${x(t).toFixed(1)},${y(series.angle[i]).toFixed(1)}` : ""))
    .join("");
  return (
    <svg class="set-chart" viewBox={`0 0 ${W} ${H + 14}`} role="img" aria-label={`${label} durante a série`}>
      <path d={path} fill="none" stroke="currentColor" stroke-width="1.5" />
      {reps.slice(0, shown).map((r) => {
        const cls = r.flags.length ? "rep-flag" : "rep-ok";
        return (
          <g key={r.n} class={`rep-mark ${cls}`} onClick={() => onSeek(r.start)}>
            <line x1={x(r.start * 1000)} x2={x(r.start * 1000)} y1="0" y2={H} />
            <rect x={x(r.start * 1000)} y="0" width={Math.max(x((r.end - r.start) * 1000), 8)} height={H + 14} fill="transparent" />
            <text x={x(r.start * 1000) + 2} y={H + 11}>{r.n}</text>
          </g>
        );
      })}
    </svg>
  );
}


// The same chart as SetChart, painted on a canvas band, with a cursor at time t (seconds).
function drawChart(g, series, reps, t, top, w, h) {
  g.fillStyle = "#111"; g.fillRect(0, top, w, h);
  if (!series?.t_ms?.length) return;
  const tMax = Math.max(series.t_ms[series.t_ms.length - 1], 1);
  const lo = Math.min(...series.angle), hi = Math.max(...series.angle), pad = h * 0.12;
  const x = (ms) => (ms / tMax) * w;
  const y = (a) => top + h - pad - ((a - lo) / Math.max(hi - lo, 1)) * (h - 2 * pad);
  g.font = `${Math.round(h * 0.16)}px sans-serif`;
  for (const r of reps) {
    g.strokeStyle = g.fillStyle = r.flags.length ? "#e5484d" : "#2fbf71";
    g.lineWidth = 1;
    g.beginPath(); g.moveTo(x(r.start * 1000), top); g.lineTo(x(r.start * 1000), top + h); g.stroke();
    g.fillText(String(r.n), x(r.start * 1000) + 3, top + h * 0.2);
  }
  g.strokeStyle = "#ddd"; g.lineWidth = 2; g.beginPath();
  series.t_ms.forEach((ms, i) => (i ? g.lineTo(x(ms), y(series.angle[i])) : g.moveTo(x(ms), y(series.angle[i]))));
  g.stroke();
  g.strokeStyle = "#fff"; g.lineWidth = 2;
  g.beginPath(); g.moveTo(x(t * 1000), top); g.lineTo(x(t * 1000), top + h); g.stroke();
}

// C2: the video with the skeleton and the chart drawn over it, recorded on the phone
// (canvas.captureStream + MediaRecorder). It never leaves the phone: the person downloads or
// shares it. Browsers that can't record a canvas don't get the option.
const RECORD_TYPES = ["video/mp4", "video/webm;codecs=vp9", "video/webm"];
export function recordType() {
  if (typeof MediaRecorder === "undefined" || typeof HTMLCanvasElement === "undefined") return null;
  if (!HTMLCanvasElement.prototype.captureStream || !MediaRecorder.isTypeSupported) return null;
  return RECORD_TYPES.find((t) => MediaRecorder.isTypeSupported(t)) || null;
}

async function recordOverlay(src, frames, series, reps, type) {
  const v = document.createElement("video");
  v.muted = true; v.playsInline = true; v.src = src;
  await new Promise((ok, bad) => { v.onloadeddata = ok; v.onerror = () => bad(new Error("Não deu para abrir o vídeo.")); });
  const scale = Math.min(1, 720 / Math.max(v.videoWidth, v.videoHeight));
  const w = Math.round(v.videoWidth * scale) & ~1, vh = Math.round(v.videoHeight * scale) & ~1;
  const ch = Math.round(w * 0.3) & ~1;
  const c = document.createElement("canvas");
  c.width = w; c.height = vh + ch;
  const g = c.getContext("2d");
  const stream = c.captureStream(30);
  const rec = new MediaRecorder(stream, { mimeType: type });
  const chunks = [];
  rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  const stopped = new Promise((ok) => { rec.onstop = ok; });
  let raf = 0;
  const paint = () => {
    g.drawImage(v, 0, 0, w, vh);
    const f = frames[Math.min(frames.length - 1, Math.round(v.currentTime * FPS))];
    if (f) drawSkeleton(g, f, w, vh);
    drawChart(g, series, reps, v.currentTime, vh, w, ch);
    raf = requestAnimationFrame(paint);
  };
  try {
    paint();
    rec.start(250);
    const ended = new Promise((ok) => { v.onended = ok; });
    await v.play();
    await ended;
  } finally {
    cancelAnimationFrame(raf);
    if (rec.state !== "inactive") rec.stop();
    await stopped;
    stream.getTracks().forEach((t) => t.stop());
    v.removeAttribute("src"); v.load();
  }
  return new Blob(chunks, { type: type.split(";")[0] });
}

function OverlayVideo({ src, frames, series, reps }) {
  const type = recordType();
  const [state, setState] = useState("idle"); // idle | recording | ready | error
  const [out, setOut] = useState(null); // {url, file}
  useEffect(() => () => { if (out) URL.revokeObjectURL(out.url); }, [out]);
  if (!type || !frames) return null;
  const ext = type.startsWith("video/mp4") ? "mp4" : "webm";
  async function record() {
    setState("recording");
    try {
      const blob = await recordOverlay(src, frames, series, reps, type);
      const file = new File([blob], `serie.${ext}`, { type: blob.type });
      setOut({ url: URL.createObjectURL(blob), file });
      setState("ready");
    } catch {
      setState("error");
    }
  }
  const canShare = out && navigator.canShare?.({ files: [out.file] });
  return (
    <p class="small overlay-video">
      {state === "idle" && <button class="link" onClick={record}>gravar o vídeo com o desenho</button>}
      {state === "recording" && <span class="muted">Gravando no celular… (dura o tempo do vídeo)</span>}
      {state === "error" && <span class="error">Este navegador não conseguiu gravar o vídeo.</span>}
      {state === "ready" && (
        <>
          <a href={out.url} download={out.file.name}>baixar o vídeo</a>
          {canShare && <> · <button class="link" onClick={() => navigator.share({ files: [out.file] }).catch(() => {})}>compartilhar</button></>}
          <span class="muted"> · fica só no seu celular</span>
        </>
      )}
    </p>
  );
}

export function FilmSet({ pose, exercise, name, filming, post, onDone, onClose, calibrating, extra, best = 0 }) {
  const [step, setStep] = useState("intro"); // intro | working | done
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [src, setSrc] = useState(null);
  const [chosen, setChosen] = useState(exercise); // the base exercise or a declared variant
  const run = useRef(null); // {frames, width, height} kept only for the overlay
  const videoEl = useRef(null);
  const canvas = useRef(null);

  useEffect(() => () => { if (src) URL.revokeObjectURL(src); run.current = null; }, [src]);

  // "Ao vivo": the frames come from the camera instead of a video; same analysis after.
  async function analyzeLive(frames, width, height) {
    return post("/api/workout/analyze", { exercise: chosen, fps: FPS, width, height, frames });
  }

  // After the live summary screen: the set's details, like a filmed one (without the video).
  function showLive(data) {
    run.current = null;
    setResult(data.set);
    setSrc(null);
    setStep("done");
    onDone(data.page);
  }

  async function choose(file) {
    if (!file) return;
    setError(""); setStep("working"); setProgress(0);
    let landmarker, video;
    try {
      video = await openVideo(file);
      if (video.duration > MAX_SECONDS) throw new Error("Vídeo longo demais: filme só uma série (até 1 min).");
      landmarker = await loadLandmarker(pose, { model: "lite", delegate: "CPU" });
      const r = await analyze(landmarker, video, { fps: FPS, method: "seek", onProgress: setProgress });
      const frames = r.frames.map((f) => (f.points ? f.points.map((p) => p.map(round)) : null));
      run.current = { frames, width: r.width, height: r.height };
      const data = await post("/api/workout/analyze", { exercise: chosen, fps: FPS, width: r.width, height: r.height, frames });
      setResult(data.set);
      setSrc(URL.createObjectURL(file));
      setStep("done");
      onDone(data.page);
    } catch (e) {
      setError(e.message || String(e));
      setStep("intro");
    } finally {
      landmarker?.close();
      closeVideo(video);
    }
  }

  function draw() {
    const v = videoEl.current, c = canvas.current, data = run.current;
    if (!v || !c || !data) return;
    c.width = v.clientWidth; c.height = v.clientHeight;
    const g = c.getContext("2d");
    g.clearRect(0, 0, c.width, c.height);
    const f = data.frames[Math.min(data.frames.length - 1, Math.round(v.currentTime * FPS))];
    if (f) drawSkeleton(g, f, c.width, c.height);
  }

  return (
    <div class="film">
      <header class="card-head"><h3>Filmar uma série · {name}</h3><button class="link" onClick={onClose}>fechar</button></header>
      {error && <p class="error">{error}</p>}
      {step === "intro" && (
        <>
          <ul class="small muted rules">
            <li>{filming?.hint || "Filme com o corpo inteiro no quadro e boa luz."}</li>
            {filming?.setup && <li>{filming.setup}</li>}
            <li>Celular parado (apoiado), uma série só, até 1 minuto.</li>
            <li>O vídeo não sai do seu celular: a análise roda aqui. O grana recebe só a posição de 12 pontos do corpo e guarda só as medidas de cada repetição.</li>
          </ul>
          {filming?.variants?.length > 0 && (
            <fieldset class="variant-pick">
              <legend class="small">Como vai ser a série?</legend>
              {[{ key: exercise, name: filming.name }, ...filming.variants].map((v) => (
                <label key={v.key} class="small">
                  <input type="radio" name="variant" checked={chosen === v.key} onChange={() => setChosen(v.key)} /> {v.name}
                </label>
              ))}
            </fieldset>
          )}
          {pose?.available ? (
            <>
              <label class="primary wide file-button">Escolher ou gravar o vídeo
                <input type="file" accept="video/*" capture="environment" hidden onChange={(e) => choose(e.currentTarget.files[0])} />
              </label>
              {filming?.live && liveSupported() && (
                <button class="wide live-button" onClick={() => { setError(""); setStep("live"); }}>
                  <span aria-hidden="true">●</span> Ao vivo: contar e corrigir na hora
                </button>
              )}
            </>
          ) : (
            <p class="empty-hint">O detector de pose ainda não foi baixado no PC: rode <code>grana-mcp web modelo-treino</code> lá.</p>
          )}
        </>
      )}
      {step === "live" && (
        <LiveSet pose={pose} cfg={filming.live} exercise={chosen} name={name} post={post} best={best}
          calibrating={calibrating} onFrames={analyzeLive} onResult={showLive} onCancel={() => setStep("intro")} />
      )}
      {step === "working" && (
        <div>
          <p>Analisando no celular… {Math.round(progress * 100)}%</p>
          <div class="bar"><span style={{ width: `${Math.round(progress * 100)}%` }} /></div>
        </div>
      )}
      {step === "done" && result && (
        <>
          {src && (
            <div class="film-video">
              <video ref={videoEl} src={src} controls playsInline muted onTimeUpdate={draw} onSeeked={draw} onLoadedData={draw} />
              <canvas ref={canvas} />
            </div>
          )}
          <SetChart series={result.series} reps={result.reps} label={wordsOf(result).angle}
            onSeek={(t) => { if (videoEl.current) { videoEl.current.currentTime = t; draw(); } }} />
          {src && <OverlayVideo src={src} frames={run.current?.frames} series={result.series} reps={result.reps} />}
          <SetResult set={result} calibrating={calibrating} />
          {extra?.(result)}
        </>
      )}
    </div>
  );
}
