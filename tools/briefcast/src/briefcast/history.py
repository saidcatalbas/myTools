"""SQLite history store for BriefCast + direct integration bridge into MindVault."""

from __future__ import annotations

import datetime
import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from mytools_common.paths import get_app_data_dir, get_vault_db_path
from mytools_common.text_utils import format_duration, tr_fold


class BriefHistory:
    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else (get_app_data_dir("briefcast") / "history.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT '',
                    media_path TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT '',
                    duration_sec REAL NOT NULL DEFAULT 0,
                    template TEXT NOT NULL DEFAULT 'meeting',
                    provider_used TEXT NOT NULL DEFAULT '',
                    summary_markdown TEXT NOT NULL DEFAULT '',
                    transcript_text TEXT NOT NULL DEFAULT '',
                    segments_json TEXT NOT NULL DEFAULT '[]',
                    keywords_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                )
                """
            )

    def save_session(self, data: dict[str, Any]) -> dict[str, Any]:
        now = datetime.datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO sessions(title, source, media_path, language, duration_sec, template,
                                     provider_used, summary_markdown, transcript_text, segments_json,
                                     keywords_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data.get("title") or "Kayıt",
                    data.get("source") or "",
                    data.get("media_path") or "",
                    data.get("language") or "",
                    float(data.get("duration_sec") or 0),
                    data.get("template") or "meeting",
                    data.get("provider_used") or "",
                    data.get("summary_markdown") or "",
                    data.get("text") or data.get("transcript_text") or "",
                    json.dumps(data.get("segments") or [], ensure_ascii=False),
                    json.dumps(data.get("keywords") or [], ensure_ascii=False),
                    now,
                ),
            )
            sid = int(cur.lastrowid)
        return self.get_session(sid) or {"id": sid}

    def _hydrate(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["segments"] = json.loads(d.pop("segments_json") or "[]")
        d["keywords"] = json.loads(d.pop("keywords_json") or "[]")
        return d

    def list_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, source, language, duration_sec, template, provider_used, created_at FROM sessions ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_session(self, session_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            return self._hydrate(row) if row else None

    def delete_session(self, session_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            return cur.rowcount > 0


def save_brief_to_mindvault(
    session: dict[str, Any],
    *,
    vault_db: Optional[str | Path] = None,
    collection: str = "Toplantı & Medya Özetleri",
    extra_tags: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Save a BriefCast summary + timestamped transcript directly into MindVault SQLite DB."""
    db_path = Path(vault_db) if vault_db else get_vault_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    title = session.get("title") or "Medya Özeti"
    summary_md = session.get("summary_markdown") or ""
    segs = session.get("segments") or []
    transcript_block = "\n".join(f"- **[{format_duration(s['start'])}]** {s['text']}" for s in segs) or (
        session.get("transcript_text") or session.get("text") or ""
    )
    full_md = (
        f"{summary_md}\n\n---\n\n"
        f"## Tam Transkript\n\n"
        f"- **Kaynak:** {session.get('source', '-')}\n"
        f"- **Süre:** {format_duration(float(session.get('duration_sec') or 0))}\n"
        f"- **Motor:** {session.get('provider_used', '-')}\n\n"
        f"{transcript_block}"
    )
    tags = sorted(set(["briefcast", session.get("template") or "ozet"] + (session.get("keywords") or [])[:5] + (extra_tags or [])))

    # Use MindVault VaultStore if importable, otherwise write via compatible schema
    try:
        from mindvault.store import VaultStore

        store = VaultStore(db_path=db_path)
        item = store.create_item(
            title=title,
            content=full_md,
            summary=summary_md[:360],
            item_type="meeting",
            collection=collection,
            tags=tags,
            source_url=session.get("source", "") if str(session.get("source", "")).startswith("http") else "",
            source_path="" if str(session.get("source", "")).startswith("http") else str(session.get("source", "")),
        )
        return {"saved": True, "vault_item_id": item["id"], "vault_db": str(db_path)}
    except ImportError:
        # Standalone BriefCast EXE fallback writing directly to MindVault's schema
        now = datetime.datetime.now().isoformat(timespec="seconds")
        folded = tr_fold(f"{title} {full_md} {' '.join(tags)}")
        with sqlite3.connect(db_path) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, content TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '', item_type TEXT NOT NULL DEFAULT 'note',
                    collection TEXT NOT NULL DEFAULT 'Genel', source_url TEXT DEFAULT '', source_path TEXT DEFAULT '',
                    language TEXT DEFAULT '', pinned INTEGER NOT NULL DEFAULT 0, favorite INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0, folded_text TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tags (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE);
                CREATE TABLE IF NOT EXISTS item_tags (item_id INTEGER NOT NULL, tag_id INTEGER NOT NULL, PRIMARY KEY (item_id, tag_id));
                CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(title, content, summary, tags_text, folded_text, tokenize='unicode61');
                """
            )
            cur = conn.execute(
                """
                INSERT INTO items(title, content, summary, item_type, collection, source_url, source_path,
                                  language, pinned, favorite, archived, folded_text, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, 'meeting', ?, ?, ?, ?, 0, 0, 0, ?, '{}', ?, ?)
                """,
                (
                    title, full_md, summary_md[:360], collection,
                    session.get("source", "") if str(session.get("source", "")).startswith("http") else "",
                    "" if str(session.get("source", "")).startswith("http") else str(session.get("source", "")),
                    session.get("language", ""), folded, now, now,
                ),
            )
            iid = int(cur.lastrowid)
            for t in tags:
                conn.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (t.lower(),))
                tid = conn.execute("SELECT id FROM tags WHERE name = ?", (t.lower(),)).fetchone()[0]
                conn.execute("INSERT OR IGNORE INTO item_tags(item_id, tag_id) VALUES (?, ?)", (iid, tid))
            conn.execute(
                "INSERT INTO items_fts(rowid, title, content, summary, tags_text, folded_text) VALUES (?, ?, ?, ?, ?, ?)",
                (iid, title, full_md, summary_md[:360], " ".join(tags), folded),
            )
            return {"saved": True, "vault_item_id": iid, "vault_db": str(db_path)}
