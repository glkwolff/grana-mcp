"""Family memory: short facts the household told the assistant.

Each fact belongs to the house (everyone's chat sees it) or to one person (only that
person's chat sees it: ``visible``). A fact that changes is replaced, not duplicated:
the new version is a new row and the old one points to it (``superseded_by``), so only
the newest is active. Facts come from the chat (``remember``, which can replace an
old fact), from the memory page or from the old notes. The search uses SQLite FTS5
(accents ignored); no embeddings, nothing leaves the PC. Never filled from
transaction text.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from grana_mcp.privacy.redact import sanitize_text
from grana_mcp.store.db import now_utc

MAX_FACT = 200
MAX_QUOTE = 200
SOFT_MAX = 500  # active facts; above it only updates and deletes are accepted
SCOPES = ("casa", "pessoa")
KINDS = ("resposta", "gosto", "rotina", "porcao", "financas", "familia", "plano", "outro")
SOURCES = ("chat", "extracao", "manual", "migrado")
_WORD_RE = re.compile(r"\w+", re.UNICODE)
_COLS = (
    "f.id, f.scope, f.person, f.kind, f.text, f.quote, f.source, f.created_by, f.thread, "
    "f.created_at, f.updated_at, f.last_used_at, f.pinned"
)


class MemoryError_(ValueError):
    """Invalid fact (message is safe to show)."""


def _visible(viewer: str | None) -> tuple[str, tuple[Any, ...]]:
    """SQL (on alias ``f``) for the active facts ``viewer`` may see: the house's and their own.
    Without a viewer (local MCP, CLI) only the house's."""
    return (
        "f.superseded_by IS NULL AND (f.scope = 'casa' OR (f.scope = 'pessoa' AND f.person = ?))",
        (viewer or "",),
    )


def _clean(text: str | None) -> str:
    clean = sanitize_text(text, MAX_FACT) or ""
    if len(clean) < 3:
        raise MemoryError_("fato vazio")
    return clean


def _scope(scope: str, person: str | None) -> tuple[str, str | None]:
    if scope not in SCOPES:
        raise MemoryError_("escopo: casa ou pessoa")
    if scope == "pessoa":
        who = sanitize_text(person, 32)
        if not who:
            raise MemoryError_("fato pessoal sem dono")
        return scope, who.lower()
    return scope, None


def _kind(kind: str | None) -> str:
    return kind if kind in KINDS else "outro"


def _same(conn: sqlite3.Connection, text: str, scope: str, person: str | None) -> int | None:
    row = conn.execute(
        "SELECT id FROM memory_facts WHERE superseded_by IS NULL AND scope = ? "
        "AND COALESCE(person, '') = ? AND lower(text) = lower(?)",
        (scope, person or "", text),
    ).fetchone()
    return int(row[0]) if row else None


def count_active(conn: sqlite3.Connection) -> int:
    return int(
        conn.execute("SELECT COUNT(*) FROM memory_facts WHERE superseded_by IS NULL").fetchone()[0]
    )


def add(
    conn: sqlite3.Connection,
    text: str,
    *,
    scope: str = "casa",
    person: str | None = None,
    kind: str | None = None,
    source: str = "chat",
    by: str | None = None,
    thread: str | None = None,
    quote: str | None = None,
) -> tuple[int, bool]:
    """Store a fact; returns (id, created). The same text twice keeps one fact."""
    clean = _clean(text)
    scope, person = _scope(scope, person)
    found = _same(conn, clean, scope, person)
    if found is not None:
        return found, False
    if count_active(conn) >= SOFT_MAX:
        raise MemoryError_(f"memória cheia ({SOFT_MAX} fatos): apague ou junte alguns")
    now = now_utc()
    cur = conn.execute(
        "INSERT INTO memory_facts (scope, person, kind, text, quote, source, created_by, thread, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            scope, person, _kind(kind), clean, sanitize_text(quote, MAX_QUOTE),
            source if source in SOURCES else "chat", sanitize_text(by, 32) if by else None,
            thread, now, now,
        ),
    )  # fmt: skip
    conn.commit()
    return int(cur.lastrowid or 0), True


def get(conn: sqlite3.Connection, fact_id: int, viewer: str | None) -> sqlite3.Row | None:
    where, params = _visible(viewer)
    conn.row_factory = sqlite3.Row
    row: sqlite3.Row | None = conn.execute(
        f"SELECT {_COLS} FROM memory_facts f WHERE f.id = ? AND {where}",  # noqa: S608
        (int(fact_id), *params),
    ).fetchone()
    return row


def update(
    conn: sqlite3.Connection,
    fact_id: int,
    viewer: str | None,
    text: str | None = None,
    *,
    scope: str | None = None,
    kind: str | None = None,
    source: str = "chat",
    by: str | None = None,
    thread: str | None = None,
    quote: str | None = None,
) -> int | None:
    """Replace a visible fact with a new version; returns the active id (None: not found).
    A fact made personal belongs to ``viewer``."""
    old = get(conn, fact_id, viewer)
    if old is None:
        return None
    clean = _clean(text) if text is not None else str(old["text"])
    new_scope = scope or str(old["scope"])
    person = old["person"] if new_scope == old["scope"] else viewer
    new_scope, person = _scope(new_scope, person)
    new_kind = _kind(kind) if kind else str(old["kind"])
    now = now_utc()
    if clean.lower() == str(old["text"]).lower() and (new_scope, person) == (
        old["scope"],
        old["person"],
    ):
        conn.execute(
            "UPDATE memory_facts SET text = ?, kind = ?, updated_at = ? WHERE id = ?",
            (clean, new_kind, now, old["id"]),
        )
        conn.commit()
        return int(old["id"])
    conn.execute("UPDATE memory_facts SET superseded_by = -1 WHERE id = ?", (old["id"],))
    target = _same(conn, clean, new_scope, person)
    if target is None:
        cur = conn.execute(
            "INSERT INTO memory_facts (scope, person, kind, text, quote, source, created_by, "
            "thread, created_at, updated_at, pinned) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_scope, person, new_kind, clean, sanitize_text(quote, MAX_QUOTE),
                source if source in SOURCES else "chat", sanitize_text(by, 32) if by else None,
                thread or old["thread"], now, now, old["pinned"],
            ),
        )  # fmt: skip
        target = int(cur.lastrowid or 0)
    conn.execute(
        "UPDATE memory_facts SET superseded_by = ?, updated_at = ? WHERE id = ?",
        (target, now, old["id"]),
    )
    conn.commit()
    return target


def delete(conn: sqlite3.Connection, fact_id: int, viewer: str | None) -> bool:
    """Forget a visible fact and its older versions."""
    if get(conn, fact_id, viewer) is None:
        return False
    conn.execute(
        "WITH RECURSIVE chain(id) AS (SELECT ? UNION "
        "SELECT f.id FROM memory_facts f JOIN chain c ON f.superseded_by = c.id) "
        "DELETE FROM memory_facts WHERE id IN (SELECT id FROM chain)",
        (int(fact_id),),
    )
    conn.commit()
    return True


def pin(conn: sqlite3.Connection, fact_id: int, viewer: str | None, pinned: bool) -> bool:
    if get(conn, fact_id, viewer) is None:
        return False
    conn.execute(
        "UPDATE memory_facts SET pinned = ? WHERE id = ?", (1 if pinned else 0, int(fact_id))
    )
    conn.commit()
    return True


def active(conn: sqlite3.Connection, viewer: str | None) -> list[sqlite3.Row]:
    """Visible active facts, pinned first, then the most recently changed."""
    where, params = _visible(viewer)
    conn.row_factory = sqlite3.Row
    return conn.execute(
        f"SELECT {_COLS} FROM memory_facts f WHERE {where} "  # noqa: S608
        "ORDER BY f.pinned DESC, f.updated_at DESC, f.id DESC",
        params,
    ).fetchall()


def search(
    conn: sqlite3.Connection, query: str, viewer: str | None, limit: int = 10
) -> list[sqlite3.Row]:
    """Visible facts matching any word of ``query`` (prefix, accents ignored), best first."""
    words = _WORD_RE.findall(sanitize_text(query, 300) or "")[:12]
    if not words:
        return []
    match = " OR ".join(f'"{w}"*' for w in words)
    where, params = _visible(viewer)
    conn.row_factory = sqlite3.Row
    return conn.execute(
        f"SELECT {_COLS} FROM memory_facts_fts s JOIN memory_facts f ON f.id = s.rowid "  # noqa: S608
        f"WHERE memory_facts_fts MATCH ? AND {where} ORDER BY bm25(memory_facts_fts) LIMIT ?",
        (match, *params, max(1, min(limit, 20))),
    ).fetchall()


def similar(
    conn: sqlite3.Connection, text: str, viewer: str | None, k: int = 10, recent: bool = True
) -> list[sqlite3.Row]:
    """Facts that may be about the same thing as ``text``: the best word matches (words of
    4+ letters), topped up with the most recent ones when ``recent``."""
    words = [w for w in _WORD_RE.findall(text or "") if len(w) > 3]
    found = list(search(conn, " ".join(words[-12:]), viewer, k)) if words else []
    if recent and len(found) < k:
        seen = {r["id"] for r in found}
        found += [r for r in active(conn, viewer) if r["id"] not in seen][: k - len(found)]
    return found[:k]


def touch(conn: sqlite3.Connection, ids: list[int]) -> None:
    """The model used these (recall): they get priority in the snapshot."""
    if ids:
        now = now_utc()
        conn.executemany(
            "UPDATE memory_facts SET last_used_at = ? WHERE id = ?", [(now, i) for i in ids]
        )
        conn.commit()
