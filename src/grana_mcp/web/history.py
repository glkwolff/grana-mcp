"""Chat history: threads and messages per web user, in the local database.

Each thread keeps the id of its Claude Code session (``session_id``, at first the
thread id itself), so ``--resume`` keeps the conversation going after a restart; a
conversation that grew too long moves to a new session with a summary as a bridge,
and stays the same thread for the person. Users only ever see their own threads,
and only search their own messages.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any

from grana_mcp.privacy.redact import sanitize_text


def now_utc() -> str:
    """Microseconds, so threads touched within the same second still sort right."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


MAX_THREADS = 100  # per user; the oldest go first
MAX_TEXT = 40_000
LIST_LIMIT = 50
SEARCH_LIMIT = 8
_WORD_RE = re.compile(r"\w+", re.UNICODE)


def title_of(message: str) -> str:
    first = message.strip().splitlines()[0] if message.strip() else ""
    return sanitize_text(first, 60) or "Conversa"


def create(conn: sqlite3.Connection, user: str, first_message: str) -> str:
    tid = str(uuid.uuid4())
    now = now_utc()
    conn.execute(
        "INSERT INTO chat_threads (id, user, title, created_at, updated_at, session_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (tid, user, title_of(first_message), now, now, tid),
    )
    old = conn.execute(
        "SELECT id FROM chat_threads WHERE user = ? ORDER BY updated_at DESC LIMIT -1 OFFSET ?",
        (user, MAX_THREADS),
    ).fetchall()
    conn.executemany("DELETE FROM chat_threads WHERE id = ?", old)
    conn.commit()
    return tid


def get(conn: sqlite3.Connection, user: str, tid: str) -> sqlite3.Row | None:
    conn.row_factory = sqlite3.Row
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM chat_threads WHERE id = ? AND user = ?", (tid, user)
    ).fetchone()
    return row


def mark_started(conn: sqlite3.Connection, tid: str) -> None:
    conn.execute("UPDATE chat_threads SET started = 1 WHERE id = ?", (tid,))
    conn.commit()


def add(
    conn: sqlite3.Connection,
    tid: str,
    role: str,
    text: str,
    meta: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    now = now_utc()
    conn.execute(
        "INSERT INTO chat_messages (thread, role, text, meta, error, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (tid, role, text[:MAX_TEXT], json.dumps(meta) if meta else None, error, now),
    )
    conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (now, tid))
    conn.commit()


def threads(conn: sqlite3.Connection, user: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT t.id, t.title, t.updated_at, COUNT(m.id) FROM chat_threads t "
        "LEFT JOIN chat_messages m ON m.thread = t.id WHERE t.user = ? "
        "GROUP BY t.id ORDER BY t.updated_at DESC LIMIT ?",
        (user, LIST_LIMIT),
    ).fetchall()
    return [{"id": r[0], "title": r[1], "updated_at": r[2], "messages": r[3]} for r in rows]


def messages(conn: sqlite3.Connection, tid: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT role, text, meta, error FROM chat_messages WHERE thread = ? ORDER BY id", (tid,)
    ).fetchall()
    return [
        {"role": r[0], "text": r[1], "meta": json.loads(r[2]) if r[2] else None, "error": r[3]}
        for r in rows
    ]


def delete(conn: sqlite3.Connection, user: str, tid: str) -> bool:
    cur = conn.execute("DELETE FROM chat_threads WHERE id = ? AND user = ?", (tid, user))
    conn.commit()
    return cur.rowcount > 0


# --- summaries, long conversations and search ---


def session_of(row: sqlite3.Row) -> str:
    return str(row["session_id"] or row["id"])


def messages_since(conn: sqlite3.Connection, tid: str, after: int) -> list[sqlite3.Row]:
    conn.row_factory = sqlite3.Row
    return conn.execute(
        "SELECT id, role, text FROM chat_messages WHERE thread = ? AND id > ? ORDER BY id",
        (tid, after),
    ).fetchall()


def to_summarize(conn: sqlite3.Connection, quiet_since: str) -> list[str]:
    """Threads with messages not yet summarized and nothing new since ``quiet_since``."""
    rows = conn.execute(
        "SELECT t.id FROM chat_threads t WHERE t.updated_at < ? AND EXISTS ("
        "SELECT 1 FROM chat_messages m WHERE m.thread = t.id AND m.id > t.extracted_upto) "
        "ORDER BY t.updated_at",
        (quiet_since,),
    ).fetchall()
    return [str(r[0]) for r in rows]


def set_summary(conn: sqlite3.Connection, tid: str, upto: int, summary: str | None) -> None:
    conn.execute(
        "UPDATE chat_threads SET extracted_upto = ?, summary = ? WHERE id = ?",
        (upto, summary, tid),
    )
    conn.commit()


def set_long(conn: sqlite3.Connection, tid: str) -> None:
    conn.execute("UPDATE chat_threads SET long = 1 WHERE id = ?", (tid,))
    conn.commit()


def new_session(conn: sqlite3.Connection, tid: str) -> str:
    """Same conversation, fresh Claude Code session (not started yet)."""
    sid = str(uuid.uuid4())
    conn.execute(
        "UPDATE chat_threads SET session_id = ?, started = 0, long = 0 WHERE id = ?", (sid, tid)
    )
    conn.commit()
    return sid


def bridge(conn: sqlite3.Connection, tid: str, last: int = 4, each: int = 500) -> str:
    """What a new session needs to go on: the summary and the last few messages."""
    row = conn.execute("SELECT summary FROM chat_threads WHERE id = ?", (tid,)).fetchone()
    rows = conn.execute(
        "SELECT role, text FROM chat_messages WHERE thread = ? AND error IS NULL "
        "ORDER BY id DESC LIMIT ?",
        (tid, last),
    ).fetchall()
    lines = []
    if row and row[0]:
        lines.append(f"Resumo: {sanitize_text(str(row[0]), 300)}")
    for role, text in reversed(rows):
        who = "Pessoa" if role == "me" else "Assistente"
        lines.append(f"{who}: {sanitize_text(str(text), each)}")
    return "\n".join(lines)


def search(conn: sqlite3.Connection, user: str, query: str) -> list[dict[str, Any]]:
    """The user's own conversations matching any word of ``query`` (accents ignored),
    best first: one entry per conversation, with a short snippet."""
    words = _WORD_RE.findall(sanitize_text(query, 200) or "")[:8]
    if not words:
        return []
    match = " OR ".join(f'"{w}"*' for w in words)
    rows = conn.execute(
        "SELECT t.id, t.title, t.updated_at, t.summary, "
        "snippet(chat_fts, 0, '', '', '…', 16) AS snip FROM chat_fts f "
        "JOIN chat_messages m ON m.id = f.rowid JOIN chat_threads t ON t.id = m.thread "
        "WHERE chat_fts MATCH ? AND t.user = ? ORDER BY bm25(chat_fts) LIMIT 60",
        (match, user),
    ).fetchall()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r[0] in out:
            continue
        out[r[0]] = {
            "title": sanitize_text(str(r[1]), 60),
            "date": str(r[2])[:10],
            "summary": sanitize_text(str(r[3]), 200) if r[3] else None,
            "snippet": sanitize_text(str(r[4]), 160),
        }
        if len(out) >= SEARCH_LIMIT:
            break
    return list(out.values())
