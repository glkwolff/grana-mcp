// "O que o grana sabe": the memory, split in what is only mine and what is the house's.
// Another person's own facts never come from /api/memory. Facts are plain text; nothing
// is rendered as HTML. Tap a fact to edit it, 📌 to keep it always in the chat, × to forget.

import { useEffect, useState } from "preact/hooks";
import { api, getJSON, Unauthorized } from "./api.js";

async function send(path, body) {
  const res = await api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `erro ${res.status}`);
  return data;
}

const SHOWN = 5;

function Fact({ f, onSave, onPin, onDelete, onOpenThread }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(f.text);
  const save = async (e) => {
    e.preventDefault();
    const t = text.trim();
    if (t && t !== f.text) await onSave(f.id, t);
    setEditing(false);
  };
  if (editing) {
    return (
      <li class="fact editing">
        <form class="note-add" onSubmit={save}>
          <input value={text} maxLength={200} autoFocus aria-label="Editar fato"
            onInput={(e) => setText(e.currentTarget.value)}
            onKeyDown={(e) => { if (e.key === "Escape") { setText(f.text); setEditing(false); } }} />
          <button type="submit" class="ghost" disabled={!text.trim()}>Salvar</button>
        </form>
      </li>
    );
  }
  return (
    <li class="fact">
      <button class="note-text fact-text" onClick={() => setEditing(true)} title="Tocar para editar">{f.text}</button>
      <span class="muted small">
        {f.by ? `${f.by} · ` : ""}{f.at.split("-").reverse().join("/")}
        {f.thread && <> · <button class="link small" onClick={() => onOpenThread(f.thread)}>ver conversa</button></>}
      </span>
      <span class="fact-actions">
        <button class={f.pinned ? "note-pin on" : "note-pin"} aria-pressed={f.pinned}
          aria-label={f.pinned ? "Desafixar" : "Fixar: sempre no chat"} onClick={() => onPin(f.id, !f.pinned)}>📌</button>
        <button class="note-del" aria-label={`Esquecer: ${f.text}`} onClick={() => onDelete(f.id)}>×</button>
      </span>
    </li>
  );
}

function Section({ title, hint, facts, ...actions }) {
  const [open, setOpen] = useState(false);
  const shown = open ? facts : facts.slice(0, SHOWN);
  return (
    <div class="fact-group">
      <h3 class="fact-title">{title} <span class="muted small">{facts.length}</span></h3>
      {facts.length === 0 && <p class="empty-hint">{hint}</p>}
      {facts.length > 0 && <ul class="notes">{shown.map((f) => <Fact key={f.id} f={f} {...actions} />)}</ul>}
      {facts.length > SHOWN && (
        <button class="link" onClick={() => setOpen(!open)}>{open ? "mostrar menos" : `ver todos (${facts.length})`}</button>
      )}
    </div>
  );
}

export function Memory({ refresh, onUnauthorized, onOpenThread }) {
  const [data, setData] = useState(null);
  const [text, setText] = useState("");
  const [about, setAbout] = useState("casa");
  const [error, setError] = useState("");

  const fail = (e) => (e instanceof Unauthorized ? onUnauthorized() : setError(e.message));
  const run = async (path, body) => {
    setError("");
    try { setData(await send(path, body)); return true; } catch (err) { fail(err); return false; }
  };

  useEffect(() => {
    getJSON("/api/memory").then(setData).catch(fail);
  }, [refresh]);

  const add = async (e) => {
    e.preventDefault();
    const t = text.trim();
    if (t && await run("/api/memory", { text: t, about })) setText("");
  };
  const actions = {
    onSave: (id, t) => run("/api/memory/update", { id, text: t }),
    onPin: (id, pinned) => run("/api/memory/pin", { id, pinned }),
    onDelete: (id) => run("/api/memory/delete", { id }),
    onOpenThread,
  };

  if (data === null) return null;
  return (
    <section class="card memory">
      <header class="card-head">
        <h2>O que o grana sabe</h2>
      </header>
      <p class="muted small fact-lead">O chat lê isto antes de responder. Toque num fato para corrigir.</p>
      <Section title="Sobre você" facts={data.mine} {...actions}
        hint='Só você vê. Conte no chat (ex.: "prefiro respostas curtas") ou anote aqui.' />
      <Section title="Da casa" facts={data.house} {...actions}
        hint='Todos da casa veem. Ex.: "a Bia recebe dia 5".' />
      <form class="note-add" onSubmit={add}>
        <input value={text} maxLength={200} placeholder="Anotar algo…" onInput={(e) => setText(e.currentTarget.value)} />
        <select value={about} aria-label="Para quem" onChange={(e) => setAbout(e.currentTarget.value)}>
          <option value="casa">casa</option>
          <option value="mim">só eu</option>
        </select>
        <button type="submit" class="ghost" disabled={!text.trim()}>Anotar</button>
      </form>
      {error && <p class="err">{error}</p>}
    </section>
  );
}
