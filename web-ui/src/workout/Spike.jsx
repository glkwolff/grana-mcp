// Hidden performance test screen (#treino-teste): how fast does pose detection run on this
// phone? Measures lite/full × CPU/GPU × frame extraction method on a video the person picks.
// Nothing is sent anywhere: the numbers are shown here for the person to note down.
import { useEffect, useRef, useState } from "preact/hooks";
import { getJSON, Unauthorized } from "../api.js";
import { analyze, closeVideo, connections, loadLandmarker, openVideo } from "./pose.js";

const COMBOS = [];
for (const model of ["lite", "full"]) for (const delegate of ["CPU", "GPU"]) for (const method of ["seek", "rvfc"]) COMBOS.push({ model, delegate, method });

const ms = (v) => (v == null ? "—" : `${Math.round(v)} ms`);

export function Spike({ onUnauthorized }) {
  const [pose, setPose] = useState(null);
  const [error, setError] = useState("");
  const [file, setFile] = useState(null);
  const [fps, setFps] = useState(15);
  const [rows, setRows] = useState([]);
  const [running, setRunning] = useState("");
  const canvas = useRef(null);

  useEffect(() => {
    getJSON("/api/workout").then((d) => setPose(d.pose)).catch((e) => (e instanceof Unauthorized ? onUnauthorized() : setError(e.message)));
  }, []);

  async function draw(video, result) {
    const c = canvas.current;
    const lm = result?.landmarks?.[0];
    if (!c || !lm) return;
    c.width = video.videoWidth;
    c.height = video.videoHeight;
    const g = c.getContext("2d");
    g.drawImage(video, 0, 0);
    g.strokeStyle = "#2fbf71";
    g.lineWidth = Math.max(2, c.width / 200);
    for (const { start, end } of await connections()) {
      g.beginPath();
      g.moveTo(lm[start].x * c.width, lm[start].y * c.height);
      g.lineTo(lm[end].x * c.width, lm[end].y * c.height);
      g.stroke();
    }
  }

  async function runOne(combo) {
    const label = `${combo.model} · ${combo.delegate} · ${combo.method}`;
    setRunning(label);
    let landmarker, video;
    const t0 = performance.now();
    try {
      landmarker = await loadLandmarker(pose, combo);
      const load = performance.now() - t0;
      video = await openVideo(file);
      let shown = false;
      const r = await analyze(landmarker, video, {
        fps, method: combo.method,
        keepFrame: (_t, result) => { if (!shown && result.landmarks?.[0]) { shown = true; draw(video, result); } },
      });
      const withPose = r.frames.filter((f) => f.points).length;
      return { label, load, frames: r.frames.length, p50: r.p50, p95: r.p95, total: r.total, withPose: r.frames.length ? Math.round((100 * withPose) / r.frames.length) : 0, duration: video.duration };
    } catch (e) {
      return { label, error: e.message || String(e) };
    } finally {
      landmarker?.close();
      closeVideo(video);
    }
  }

  async function run(combos) {
    setRows([]);
    for (const c of combos) {
      const row = await runOne(c);
      setRows((rs) => [...rs, row]);
    }
    setRunning("");
  }

  return (
    <section class="card workout-spike">
      <h2>Teste do detector de pose</h2>
      <p class="muted">Tela de medição. O vídeo fica neste aparelho; nada é enviado. Anote os números e mande para quem pediu o teste.</p>
      {error && <p class="error">{error}</p>}
      {pose && !pose.available && <p class="error">Detector não baixado no PC: rode <code>grana-mcp web modelo-treino</code>.</p>}
      <label>Vídeo: <input type="file" accept="video/*" onChange={(e) => setFile(e.currentTarget.files[0] || null)} /></label>
      <label>fps analisados (modo seek): <input type="number" min="5" max="30" value={fps} onInput={(e) => setFps(Number(e.currentTarget.value) || 15)} /></label>
      <div class="row">
        <button disabled={!file || !pose?.available || running} onClick={() => run([{ model: "lite", delegate: "CPU", method: "seek" }])}>Medir lite · CPU</button>
        <button class="ghost" disabled={!file || !pose?.available || running} onClick={() => run(COMBOS.filter((c) => pose.models[c.model]))}>Medir todas</button>
      </div>
      {running && <p class="muted">Medindo {running}…</p>}
      {rows.length > 0 && (
        <table class="spike-table">
          <thead><tr><th>combinação</th><th>carregar</th><th>frames</th><th>p50</th><th>p95</th><th>total</th><th>com pose</th></tr></thead>
          <tbody>
            {rows.map((r) => r.error
              ? <tr key={r.label}><td>{r.label}</td><td colSpan="6" class="error">{r.error}</td></tr>
              : <tr key={r.label}><td>{r.label}</td><td>{ms(r.load)}</td><td>{r.frames}</td><td>{ms(r.p50)}</td><td>{ms(r.p95)}</td><td>{(r.total / 1000).toFixed(1).replace(".", ",")} s ({(r.total / 1000 / r.duration).toFixed(1).replace(".", ",")}×)</td><td>{r.withPose}%</td></tr>)}
          </tbody>
        </table>
      )}
      <canvas ref={canvas} class="spike-canvas" />
      <p class="muted small">{navigator.userAgent}</p>
    </section>
  );
}
