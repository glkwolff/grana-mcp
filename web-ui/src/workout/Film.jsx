// Filming a set: the person picks or records a video, the pose detector runs on the phone,
// and only 12 landmarks per frame go to the grana, which counts the reps and returns advice.
// The video never leaves the phone; the landmarks stay in memory here only to draw the
// skeleton over the video, and are dropped when this closes.
import { useEffect, useRef, useState } from "preact/hooks";
import { analyze, closeVideo, loadLandmarker, openVideo } from "./pose.js";

const FPS = 15; // frames analysed per second (docs/treino-spike.md)
const MAX_SECONDS = 62;
// Lines between the 12 landmarks kept (pose.js KEEP): shoulders, arms, trunk, hips, legs.
const BONES = [[0, 1], [0, 2], [2, 4], [1, 3], [3, 5], [0, 6], [1, 7], [6, 7], [6, 8], [8, 10], [7, 9], [9, 11]];
const round = (v) => Math.round(v * 10000) / 10000;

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
          </li>
        ))}
      </ol>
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

// The elbow angle over the set (from the analysis, never stored), one mark per rep: green
// when clean, red with an alert. Tapping a rep seeks the video to its start. Reps show up
// one by one, as a simple animation over a result that is already complete.
export function SetChart({ series, reps, onSeek }) {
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
    <svg class="set-chart" viewBox={`0 0 ${W} ${H + 14}`} role="img" aria-label="Ângulo do cotovelo durante a série">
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

export function FilmSet({ pose, exercise, name, filming, post, onDone, onClose, calibrating }) {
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
    if (!f) return;
    g.strokeStyle = "#2fbf71"; g.lineWidth = 3;
    for (const [a, b] of BONES) {
      if (f[a][2] < 0.5 || f[b][2] < 0.5) continue;
      g.beginPath();
      g.moveTo(f[a][0] * c.width, f[a][1] * c.height);
      g.lineTo(f[b][0] * c.width, f[b][1] * c.height);
      g.stroke();
    }
  }

  return (
    <div class="film">
      <header class="card-head"><h3>Filmar uma série · {name}</h3><button class="link" onClick={onClose}>fechar</button></header>
      {error && <p class="error">{error}</p>}
      {step === "intro" && (
        <>
          <ul class="small muted rules">
            <li>{filming?.hint || "Filme com o corpo inteiro no quadro e boa luz."}</li>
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
            <label class="primary wide file-button">Escolher ou gravar o vídeo
              <input type="file" accept="video/*" capture="environment" hidden onChange={(e) => choose(e.currentTarget.files[0])} />
            </label>
          ) : (
            <p class="empty-hint">O detector de pose ainda não foi baixado no PC: rode <code>grana-mcp web modelo-treino</code> lá.</p>
          )}
        </>
      )}
      {step === "working" && (
        <div>
          <p>Analisando no celular… {Math.round(progress * 100)}%</p>
          <div class="bar"><span style={{ width: `${Math.round(progress * 100)}%` }} /></div>
        </div>
      )}
      {step === "done" && result && (
        <>
          <div class="film-video">
            <video ref={videoEl} src={src} controls playsInline muted onTimeUpdate={draw} onSeeked={draw} onLoadedData={draw} />
            <canvas ref={canvas} />
          </div>
          <SetChart series={result.series} reps={result.reps}
            onSeek={(t) => { if (videoEl.current) { videoEl.current.currentTime = t; draw(); } }} />
          <SetResult set={result} calibrating={calibrating} />
        </>
      )}
    </div>
  );
}
