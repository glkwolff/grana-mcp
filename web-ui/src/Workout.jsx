// "Treino": each person's weekly plan, today's workout, the household's score (everyone
// adds to the same total), and each person's grade and streak in weeks.
// Everything comes from /api/workout as text and numbers; nothing is rendered as HTML.
// People are shown in the order the server sends them: never sorted or compared.

import { useEffect, useState } from "preact/hooks";
import { api, getJSON, Unauthorized } from "./api.js";
import { Score } from "./Kitchen.jsx";
import { ExplainButton, FilmSet, LabelButtons, SetReport, SetResult } from "./workout/Film.jsx";

async function post(path, body) {
  const res = await api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `erro ${res.status}`);
  return data;
}

const ASK_PLAN = "Quero combinar meu plano de treino da semana";
const weeks = (n) => `${n} semana${n === 1 ? "" : "s"}`;
const sets = (e) => `${e.sets} × ${e.reps || "—"}`;

export function Workout({ onAsk, onUnauthorized, refresh }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [film, setFilm] = useState(null); // {exercise, name} being filmed
  const [openSet, setOpenSet] = useState(null);

  const fail = (e) => (e instanceof Unauthorized ? onUnauthorized() : setError(e.message));
  useEffect(() => { getJSON("/api/workout").then(setData).catch(fail); }, [refresh]);
  // While a written report is being made, check every few seconds.
  const writing = data?.my_sets?.some((s) => s.report_state === "gerando");
  useEffect(() => {
    if (!writing) return undefined;
    const id = setInterval(() => getJSON("/api/workout").then(setData).catch(() => {}), 4000);
    return () => clearInterval(id);
  }, [writing]);

  const mark = async (done) => {
    setError(""); setBusy(true);
    try { setData(await post("/api/workout/done", { done })); } catch (e) { fail(e); } finally { setBusy(false); }
  };

  const setAction = async (action, body) => {
    setError(""); setBusy(true);
    try { setData(await post(`/api/workout/set/${action}`, body)); } catch (e) { fail(e); } finally { setBusy(false); }
  };

  if (error && !data) return <div class="board"><div class="card error">{error}</div></div>;
  if (!data) return <div class="board"><div class="card skeleton" /><div class="card skeleton" /></div>;

  const me = data.people.find((p) => p.me);
  const anyPlan = data.people.some((p) => p.days.length > 0);

  return (
    <div class="board workout">
      {error && <div class="card error">{error}</div>}

      {me && (
        <section class="card">
          <header class="card-head">
            <h2>Hoje</h2>
            <span class="muted small">{me.today ? (me.today.name || "treino do plano") : me.days.length ? "descanso" : "sem plano"}</span>
          </header>
          {me.today ? (
            <>
              <ExerciseList items={me.today.exercises} onFilm={(e) => setFilm({ exercise: e.analysis, name: e.exercise })} />
              {film && (
                <FilmSet key={film.exercise} pose={data.pose} exercise={film.exercise} name={film.name} post={post}
                  best={Math.max(0, ...data.my_sets.filter((s) => s.exercise === film.exercise).map((s) => s.reps.length))}
                  filming={data.analyses?.[film.exercise]}
                  calibrating={!data.clean_points} onDone={setData} onClose={() => setFilm(null)}
                  extra={(r) => {
                    const s = data.my_sets.find((x) => x.id === r.id);
                    return s && (
                      <>
                        <SetReport set={s} busy={busy} onReport={(id) => setAction("report", { id })} />
                        <ExplainButton set={s} onAsk={onAsk} />
                      </>
                    );
                  }} />
              )}
              {me.done_today ? (
                <p class="empty-hint">Treino de hoje feito ✓ {" "}
                  <button class="link" disabled={busy} onClick={() => mark(false)}>desfazer</button></p>
              ) : (
                <button class="primary wide" disabled={busy} onClick={() => mark(true)}>Fiz o treino de hoje</button>
              )}
            </>
          ) : me.days.length ? (
            <p class="empty-hint">Hoje é dia de descanso no seu plano. Descanso faz parte: não tira ponto nem quebra a sequência.</p>
          ) : (
            <p class="empty-hint">Você ainda não tem um plano de treino. {" "}
              <button class="link" onClick={() => onAsk(ASK_PLAN)}>combinar o plano no chat</button></p>
          )}
        </section>
      )}

      {data.next_session?.items.length > 0 && (
        <section class="card">
          <header class="card-head">
            <h2>Próximo treino</h2>
            <span class="muted small">{data.next_session.in_days === 1 ? "amanhã" : data.next_session.day}{data.next_session.name ? ` · ${data.next_session.name}` : ""} · só você vê</span>
          </header>
          <ul class="next-tips">
            {data.next_session.items.map((it) => (
              <li key={it.exercise}>
                <strong>{it.exercise}</strong>
                <span class="muted small"> · da última série ({it.set_day.slice(8, 10)}/{it.set_day.slice(5, 7)})</span>
                {it.tips.length ? (
                  <ol class="small">{it.tips.map((t) => <li key={t}>{t}</li>)}</ol>
                ) : (
                  <p class="small muted">Nada a corrigir na última série.</p>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {anyPlan && <Score s={data.week_score} last={data.last_week_points} sub="a casa soma junta" />}

      {data.my_sets.length > 0 && (
        <section class="card">
          <header class="card-head"><h2>Minhas séries filmadas</h2><span class="muted small">só você vê</span></header>
          <ul class="my-sets">
            {data.my_sets.map((s) => (
              <li key={s.id}>
                <button class="row link-row" onClick={() => setOpenSet(openSet === s.id ? null : s.id)}>
                  <span>{s.day.slice(8, 10)}/{s.day.slice(5, 7)} · {s.name}</span>
                  <span class="muted small">{s.reps.length} reps{s.flagged ? ` · ${s.flagged} com alerta` : ""}{s.label ? ` · ${s.label.replace("_", " ")}` : ""}</span>
                </button>
                {openSet === s.id && (
                  <>
                    <SetResult set={s} calibrating={!data.clean_points} />
                    <LabelButtons set={s} busy={busy} onLabel={(id, label) => setAction("label", { id, label })} />
                    <SetReport set={s} busy={busy} onReport={(id) => setAction("report", { id })} />
                    <ExplainButton set={s} onAsk={onAsk} />
                    <button class="link danger" disabled={busy} onClick={() => setAction("delete", { id: s.id })}>apagar esta série</button>
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section class="people-grid">
        {data.people.map((p) => <PersonCard key={p.person} p={p} />)}
      </section>

      <section class="card">
        <header class="card-head"><h2>Como os pontos funcionam</h2></header>
        <ul class="rules small muted">
          <li>Cada dia do plano feito vale 3 pontos; a semana inteira cumprida vale mais 5.</li>
          <li>Treino fora do plano fica anotado, mas não soma: cumprir o combinado conta, exagerar não.</li>
          <li>A sequência é contada em semanas, então dia de descanso nunca quebra nada.</li>
          <li>A nota é a % dos pontos que dava para fazer até hoje.</li>
          <li>Filmar uma série de um exercício do plano do dia dá +1 ponto de bônus (até 2 por dia), mesmo com alerta. O bônus soma no placar da casa, mas fica fora da nota.</li>
          <li>Os alertas da filmagem são só para você e estão em calibração: ainda não valem ponto.</li>
        </ul>
        <p class="empty-hint"><button class="link" onClick={() => onAsk(ASK_PLAN)}>combinar o plano no chat</button></p>
      </section>
    </div>
  );
}

function ExerciseList({ items, onFilm }) {
  return (
    <ul class="exercises">
      {items.map((e, i) => (
        <li key={i}>
          <span>{e.exercise}{e.note ? <span class="muted small"> · {e.note}</span> : null}
            {onFilm && e.analysis ? <> {" "}<button class="link" onClick={() => onFilm(e)}>🎥 filmar uma série</button></> : null}</span>
          <span class="num muted">{sets(e)}</span>
        </li>
      ))}
    </ul>
  );
}

function PersonCard({ p }) {
  return (
    <section class="card person-card">
      <header class="card-head">
        <h2>{p.person}</h2>
        {p.streak_weeks > 0 && (
          <span class="small">🔥 {weeks(p.streak_weeks)}
            {p.streak_best > p.streak_weeks ? <span class="muted"> · recorde {p.streak_best}</span> : null}</span>
        )}
      </header>
      {p.days.length === 0 ? (
        <p class="empty-hint">Sem plano de treino: {p.note}.</p>
      ) : (
        <>
          <div class="week-dots" aria-label="Dias desta semana">
            {p.week.map((d) => (
              <span key={d.day} class="week-day">
                <span class={`dot-day ${d.done && d.planned ? "yes" : d.planned ? "plan" : ""} ${d.today ? "now" : ""}`}
                  title={`${d.day}: ${d.planned ? (d.done ? "feito" : "no plano") : d.done ? "treino extra (não soma)" : "descanso"}`}>
                  {d.done ? "✓" : ""}
                </span>
                <span class="muted">{d.day}</span>
              </span>
            ))}
          </div>
          {p.grade == null ? (
            <p class="empty-hint">O primeiro treino da semana ainda não chegou.</p>
          ) : (
            <>
              <div class="score">
                <span class="big num">{p.grade}%</span>
                <span class="muted small">dos pontos possíveis até hoje ({p.points} de {p.max_so_far}){p.bonus ? ` · +${p.bonus} de bônus` : ""}</span>
              </div>
              <ul class="breakdown">
                {p.breakdown.map((b) => <li key={b.what}><span>{b.what}</span><span class="num">{b.points} pts</span></li>)}
              </ul>
            </>
          )}
          <details class="plan">
            <summary>Plano da semana</summary>
            {p.days.map((d) => (
              <div key={d.weekday} class="plan-day">
                <h3>{d.day}{d.name ? ` · ${d.name}` : ""}</h3>
                <ExerciseList items={d.exercises} />
              </div>
            ))}
          </details>
        </>
      )}
    </section>
  );
}
