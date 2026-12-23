"""SQLite FTS5 + TF-IDF hybrid search + versioned knowledge graph store for MindVault."""

from __future__ import annotations

import datetime
import json
import math
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from mytools_common.paths import get_vault_db_path
from mytools_common.text_utils import tr_fold

_WIKILINK_RE = re.compile(r"\[\[([^\[\]|]+?)(?:\|[^\[\]]+?)?\]\]")
_INLINE_TAG_RE = re.compile(r"(?:^|\s)#([a-zA-ZçğıöşüÇĞİÖŞÜ0-9_-]{2,32})")
_WORD_RE = re.compile(r"[a-z0-9]{2,}")

_STOPWORDS = {
    "ve", "veya", "ile", "icin", "gibi", "daha", "cok", "ama", "fakat", "ancak",
    "bir", "bu", "su", "da", "de", "ki", "mi", "mu", "ne", "ya", "olarak", "olan",
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "have", "not",
}


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _tokenize(text: str) -> list[str]:
    folded = tr_fold(text)
    return [w for w in _WORD_RE.findall(folded) if w not in _STOPWORDS]


class VaultStore:
    """Local-first personal knowledge base backed by SQLite + FTS5."""

    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else get_vault_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    item_type TEXT NOT NULL DEFAULT 'note',
                    collection TEXT NOT NULL DEFAULT 'Genel',
                    source_url TEXT DEFAULT '',
                    source_path TEXT DEFAULT '',
                    language TEXT DEFAULT '',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    favorite INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0,
                    folded_text TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tags (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE
                );

                CREATE TABLE IF NOT EXISTS item_tags (
                    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
                    PRIMARY KEY (item_id, tag_id)
                );

                CREATE TABLE IF NOT EXISTS item_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    saved_at TEXT NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
                    title,
                    content,
                    summary,
                    tags_text,
                    folded_text,
                    tokenize='unicode61'
                );
                """
            )

    def _sync_fts(self, conn: sqlite3.Connection, item_id: int) -> None:
        row = conn.execute("SELECT title, content, summary, folded_text FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            return
        tags = [
            r["name"]
            for r in conn.execute(
                "SELECT t.name FROM tags t JOIN item_tags it ON t.id = it.tag_id WHERE it.item_id = ?",
                (item_id,),
            ).fetchall()
        ]
        tags_text = " ".join(tags)
        conn.execute("DELETE FROM items_fts WHERE rowid = ?", (item_id,))
        conn.execute(
            "INSERT INTO items_fts(rowid, title, content, summary, tags_text, folded_text) VALUES (?, ?, ?, ?, ?, ?)",
            (item_id, row["title"], row["content"], row["summary"], tags_text, row["folded_text"]),
        )

    def _set_tags(self, conn: sqlite3.Connection, item_id: int, tags: list[str]) -> None:
        clean = sorted({t.strip().lstrip("#").lower() for t in tags if t and t.strip()})
        conn.execute("DELETE FROM item_tags WHERE item_id = ?", (item_id,))
        for tag in clean:
            conn.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (tag,))
            tid = conn.execute("SELECT id FROM tags WHERE name = ?", (tag,)).fetchone()["id"]
            conn.execute("INSERT OR IGNORE INTO item_tags(item_id, tag_id) VALUES (?, ?)", (item_id, tid))

    def _hydrate(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["pinned"] = bool(item["pinned"])
        item["favorite"] = bool(item["favorite"])
        item["archived"] = bool(item["archived"])
        try:
            item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
        except Exception:
            item["metadata"] = {}
        item.pop("folded_text", None)
        item["tags"] = [
            r["name"]
            for r in conn.execute(
                "SELECT t.name FROM tags t JOIN item_tags it ON t.id = it.tag_id WHERE it.item_id = ? ORDER BY t.name",
                (item["id"],),
            ).fetchall()
        ]
        item["links_out"] = list(dict.fromkeys(_WIKILINK_RE.findall(item["content"] or "")))
        return item

    def create_item(
        self,
        title: str,
        content: str = "",
        *,
        summary: str = "",
        item_type: str = "note",
        collection: str = "Genel",
        tags: Optional[list[str]] = None,
        source_url: str = "",
        source_path: str = "",
        language: str = "",
        pinned: bool = False,
        favorite: bool = False,
        metadata: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        if not title or not title.strip():
            raise ValueError("Başlık boş olamaz.")
        now = _now_iso()
        extracted_tags = list(tags or []) + _INLINE_TAG_RE.findall(content or "")
        folded = tr_fold(f"{title} {summary} {content} {' '.join(extracted_tags)}")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO items(title, content, summary, item_type, collection, source_url, source_path,
                                  language, pinned, favorite, archived, folded_text, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    title.strip(),
                    content,
                    summary,
                    item_type,
                    collection.strip() or "Genel",
                    source_url,
                    source_path,
                    language,
                    int(pinned),
                    int(favorite),
                    folded,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            item_id = int(cur.lastrowid)
            self._set_tags(conn, item_id, extracted_tags)
            self._sync_fts(conn, item_id)
            row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            return self._hydrate(conn, row)

    def get_item(self, item_id: int, include_backlinks: bool = True, include_versions: bool = True) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            if not row:
                return None
            item = self._hydrate(conn, row)
            if include_backlinks:
                needle = f"[[{item['title']}]]"
                bl_rows = conn.execute(
                    "SELECT id, title, item_type FROM items WHERE id != ? AND instr(lower(content), lower(?)) > 0",
                    (item_id, needle),
                ).fetchall()
                item["backlinks"] = [dict(r) for r in bl_rows]
            if include_versions:
                v_rows = conn.execute(
                    "SELECT id, title, saved_at, length(content) as char_count FROM item_versions WHERE item_id = ? ORDER BY id DESC LIMIT 20",
                    (item_id,),
                ).fetchall()
                item["versions"] = [dict(r) for r in v_rows]
            return item

    def update_item(
        self,
        item_id: int,
        *,
        title: Optional[str] = None,
        content: Optional[str] = None,
        summary: Optional[str] = None,
        item_type: Optional[str] = None,
        collection: Optional[str] = None,
        tags: Optional[list[str]] = None,
        source_url: Optional[str] = None,
        language: Optional[str] = None,
        pinned: Optional[bool] = None,
        favorite: Optional[bool] = None,
        archived: Optional[bool] = None,
        save_version: bool = True,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            if not existing:
                raise ValueError(f"Kayıt bulunamadı: #{item_id}")

            new_title = title.strip() if title is not None else existing["title"]
            new_content = content if content is not None else existing["content"]
            new_summary = summary if summary is not None else existing["summary"]
            new_type = item_type if item_type is not None else existing["item_type"]
            new_col = (collection.strip() or "Genel") if collection is not None else existing["collection"]
            new_url = source_url if source_url is not None else existing["source_url"]
            new_lang = language if language is not None else existing["language"]
            new_pin = int(pinned) if pinned is not None else existing["pinned"]
            new_fav = int(favorite) if favorite is not None else existing["favorite"]
            new_arc = int(archived) if archived is not None else existing["archived"]

            if save_version and (new_content != existing["content"] or new_title != existing["title"]):
                conn.execute(
                    "INSERT INTO item_versions(item_id, title, content, saved_at) VALUES (?, ?, ?, ?)",
                    (item_id, existing["title"], existing["content"], _now_iso()),
                )

            if tags is not None:
                merged_tags = list(tags) + _INLINE_TAG_RE.findall(new_content or "")
                self._set_tags(conn, item_id, merged_tags)
            else:
                merged_tags = [
                    r["name"]
                    for r in conn.execute(
                        "SELECT t.name FROM tags t JOIN item_tags it ON t.id = it.tag_id WHERE it.item_id = ?",
                        (item_id,),
                    ).fetchall()
                ]

            folded = tr_fold(f"{new_title} {new_summary} {new_content} {' '.join(merged_tags)}")
            conn.execute(
                """
                UPDATE items
                SET title=?, content=?, summary=?, item_type=?, collection=?, source_url=?,
                    language=?, pinned=?, favorite=?, archived=?, folded_text=?, updated_at=?
                WHERE id=?
                """,
                (
                    new_title, new_content, new_summary, new_type, new_col, new_url,
                    new_lang, new_pin, new_fav, new_arc, folded, _now_iso(), item_id,
                ),
            )
            self._sync_fts(conn, item_id)
            row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            return self._hydrate(conn, row)

    def restore_version(self, item_id: int, version_id: int) -> dict[str, Any]:
        with self._connect() as conn:
            ver = conn.execute(
                "SELECT title, content FROM item_versions WHERE id = ? AND item_id = ?",
                (version_id, item_id),
            ).fetchone()
            if not ver:
                raise ValueError("Sürüm bulunamadı.")
        return self.update_item(item_id, title=ver["title"], content=ver["content"], save_version=True)

    def delete_item(self, item_id: int) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM items_fts WHERE rowid = ?", (item_id,))
            cur = conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
            # Clean orphan tags
            conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM item_tags)")
            return cur.rowcount > 0

    def list_items(
        self,
        *,
        item_type: Optional[str] = None,
        collection: Optional[str] = None,
        tag: Optional[str] = None,
        favorite: Optional[bool] = None,
        archived: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = ["i.archived = ?"]
        params: list[Any] = [int(archived)]
        join_sql = ""
        if item_type:
            clauses.append("i.item_type = ?")
            params.append(item_type)
        if collection:
            clauses.append("i.collection = ?")
            params.append(collection)
        if favorite is not None:
            clauses.append("i.favorite = ?")
            params.append(int(favorite))
        if tag:
            join_sql = "JOIN item_tags it ON i.id = it.item_id JOIN tags t ON t.id = it.tag_id"
            clauses.append("t.name = ?")
            params.append(tag.strip().lstrip("#").lower())

        sql = f"""
            SELECT DISTINCT i.* FROM items i {join_sql}
            WHERE {' AND '.join(clauses)}
            ORDER BY i.pinned DESC, i.updated_at DESC
            LIMIT ?
        """
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._hydrate(conn, r) for r in rows]

    def search(
        self,
        query: str,
        *,
        item_type: Optional[str] = None,
        collection: Optional[str] = None,
        tag: Optional[str] = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        q = query.strip()
        if not q:
            return self.list_items(item_type=item_type, collection=collection, tag=tag, limit=limit)

        # Build safe FTS5 match expression combining raw & Turkish-folded tokens
        tokens = [t for t in re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9_]+", q) if len(t) >= 2]
        folded_tokens = [tr_fold(t) for t in tokens]
        fts_terms = []
        for raw_t, fold_t in zip(tokens, folded_tokens):
            if raw_t.lower() != fold_t:
                fts_terms.append(f'("{raw_t}"* OR "{fold_t}"*)')
            else:
                fts_terms.append(f'"{fold_t}"*')
        fts_expr = " AND ".join(fts_terms) if fts_terms else f'"{tr_fold(q)}"*'

        with self._connect() as conn:
            results_map: dict[int, dict[str, Any]] = {}
            try:
                rows = conn.execute(
                    """
                    SELECT i.*, bm25(items_fts, 6.0, 2.0, 3.0, 4.0, 1.5) AS rank_score,
                           snippet(items_fts, 1, '<mark>', '</mark>', '...', 24) AS snippet
                    FROM items_fts
                    JOIN items i ON i.id = items_fts.rowid
                    WHERE items_fts MATCH ? AND i.archived = 0
                    ORDER BY rank_score
                    LIMIT ?
                    """,
                    (fts_expr, limit * 2),
                ).fetchall()
                for r in rows:
                    item = self._hydrate(conn, r)
                    item["snippet"] = r["snippet"]
                    item["score"] = round(-float(r["rank_score"]), 3)
                    results_map[item["id"]] = item
            except sqlite3.OperationalError:
                pass

            # Hybrid TF-IDF semantic boost/fallback for fuzzy conceptual queries
            sem_hits = self._tfidf_search(conn, q, limit=limit)
            for hit_id, sim in sem_hits:
                if hit_id in results_map:
                    results_map[hit_id]["score"] = round(results_map[hit_id]["score"] + sim * 5.0, 3)
                else:
                    row = conn.execute("SELECT * FROM items WHERE id = ? AND archived = 0", (hit_id,)).fetchone()
                    if row:
                        item = self._hydrate(conn, row)
                        item["snippet"] = (item["summary"] or item["content"] or "")[:220]
                        item["score"] = round(sim * 5.0, 3)
                        results_map[hit_id] = item

        items = list(results_map.values())
        if item_type:
            items = [i for i in items if i["item_type"] == item_type]
        if collection:
            items = [i for i in items if i["collection"] == collection]
        if tag:
            t_low = tag.strip().lstrip("#").lower()
            items = [i for i in items if t_low in i["tags"]]
        items.sort(key=lambda x: (x.get("score", 0.0), x["updated_at"]), reverse=True)
        return items[:limit]

    def _tfidf_search(self, conn: sqlite3.Connection, query: str, limit: int = 15) -> list[tuple[int, float]]:
        q_tokens = _tokenize(query)
        if not q_tokens:
            return []
        rows = conn.execute("SELECT id, folded_text FROM items WHERE archived = 0").fetchall()
        if not rows:
            return []
        doc_tfs: list[tuple[int, Counter[str]]] = []
        df: Counter[str] = Counter()
        for r in rows:
            toks = _tokenize(r["folded_text"])
            if not toks:
                continue
            c = Counter(toks)
            doc_tfs.append((int(r["id"]), c))
            for w in c.keys():
                df[w] += 1
        n_docs = max(1, len(doc_tfs))
        q_tf = Counter(q_tokens)
        q_vec = {w: (1 + math.log(cnt)) * math.log((n_docs + 1) / (df.get(w, 0) + 1)) for w, cnt in q_tf.items()}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

        scored: list[tuple[int, float]] = []
        for doc_id, c in doc_tfs:
            dot = 0.0
            d_sq = 0.0
            for w, cnt in c.items():
                w_val = (1 + math.log(cnt)) * math.log((n_docs + 1) / (df.get(w, 0) + 1))
                d_sq += w_val * w_val
                if w in q_vec:
                    dot += w_val * q_vec[w]
            if dot > 0 and d_sq > 0:
                sim = dot / (q_norm * math.sqrt(d_sq))
                if sim >= 0.05:
                    scored.append((doc_id, sim))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:limit]

    def find_related(self, item_id: int, limit: int = 6) -> list[dict[str, Any]]:
        item = self.get_item(item_id, include_backlinks=False, include_versions=False)
        if not item:
            return []
        query = f"{item['title']} {' '.join(item['tags'])} {(item['content'] or '')[:1000]}"
        with self._connect() as conn:
            hits = self._tfidf_search(conn, query, limit=limit + 2)
            out = []
            for hid, sim in hits:
                if hid == item_id:
                    continue
                row = conn.execute("SELECT id, title, item_type, collection FROM items WHERE id = ?", (hid,)).fetchone()
                if row:
                    d = dict(row)
                    d["similarity"] = round(sim, 3)
                    out.append(d)
            return out[:limit]

    def get_graph(self) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute("SELECT id, title, item_type, collection, content FROM items WHERE archived = 0").fetchall()
            items = [self._hydrate(conn, r) for r in rows]

        title_to_id = {i["title"].lower(): i["id"] for i in items}
        nodes = [
            {"id": i["id"], "title": i["title"], "type": i["item_type"], "collection": i["collection"], "tags": i["tags"]}
            for i in items
        ]
        edges: list[dict[str, Any]] = []
        seen_edges: set[tuple[int, int, str]] = set()

        # 1. Explicit [[wiki-links]]
        for i in items:
            for target_title in i["links_out"]:
                tid = title_to_id.get(target_title.strip().lower())
                if tid and tid != i["id"]:
                    key = (i["id"], tid, "link")
                    if key not in seen_edges:
                        seen_edges.add(key)
                        edges.append({"source": i["id"], "target": tid, "kind": "link"})

        # 2. Shared tags (connect items sharing tags when graph is sparse)
        tag_buckets: dict[str, list[int]] = {}
        for i in items:
            for t in i["tags"]:
                tag_buckets.setdefault(t, []).append(i["id"])
        for t, ids in tag_buckets.items():
            if 2 <= len(ids) <= 12:
                for idx in range(len(ids) - 1):
                    a, b = min(ids[idx], ids[idx + 1]), max(ids[idx], ids[idx + 1])
                    key = (a, b, "tag")
                    if key not in seen_edges:
                        seen_edges.add(key)
                        edges.append({"source": a, "target": b, "kind": "tag", "label": f"#{t}"})

        return {"nodes": nodes, "edges": edges}

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM items WHERE archived = 0").fetchone()[0]
            by_type = {
                r["item_type"]: r["c"]
                for r in conn.execute("SELECT item_type, COUNT(*) as c FROM items WHERE archived = 0 GROUP BY item_type").fetchall()
            }
            collections = [
                {"name": r["collection"], "count": r["c"]}
                for r in conn.execute(
                    "SELECT collection, COUNT(*) as c FROM items WHERE archived = 0 GROUP BY collection ORDER BY c DESC"
                ).fetchall()
            ]
            tags = [
                {"name": r["name"], "count": r["c"]}
                for r in conn.execute(
                    """
                    SELECT t.name, COUNT(it.item_id) as c FROM tags t
                    JOIN item_tags it ON t.id = it.tag_id
                    JOIN items i ON i.id = it.item_id
                    WHERE i.archived = 0
                    GROUP BY t.name ORDER BY c DESC, t.name ASC LIMIT 50
                    """
                ).fetchall()
            ]
            return {
                "db_path": str(self.db_path),
                "total_items": total,
                "by_type": by_type,
                "collections": collections,
                "tags": tags,
            }
