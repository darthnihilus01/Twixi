"""SQLite + FTS5 local memory store for Twixi.

Stores:
- profile: key/value facts and preferences about the user
- episodes: searchable summaries of past commands, replies, and notes
- jobs: lifecycle of background worker jobs
- approvals: pending/resolved permission gates for confirm_required actions
- reminders: user-scheduled reminders
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any


class MemoryStore:
    """Thread-safe local SQLite store with FTS5 search over episodes."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False, timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA busy_timeout=5000;

                CREATE TABLE IF NOT EXISTS profile (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts USING fts5(
                    content,
                    content='episodes',
                    content_rowid='id'
                );

                CREATE TRIGGER IF NOT EXISTS episodes_ai AFTER INSERT ON episodes BEGIN
                    INSERT INTO episodes_fts(rowid, content) VALUES (new.id, new.content);
                END;

                CREATE TRIGGER IF NOT EXISTS episodes_ad AFTER DELETE ON episodes BEGIN
                    INSERT INTO episodes_fts(episodes_fts, rowid, content)
                    VALUES ('delete', old.id, old.content);
                END;

                CREATE TRIGGER IF NOT EXISTS episodes_au AFTER UPDATE ON episodes BEGIN
                    INSERT INTO episodes_fts(episodes_fts, rowid, content)
                    VALUES ('delete', old.id, old.content);
                    INSERT INTO episodes_fts(rowid, content) VALUES (new.id, new.content);
                END;

                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    prompt TEXT NOT NULL,
                    status TEXT NOT NULL,
                    tool_name TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS approvals (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    args_json TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    resolved_at REAL
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    due_at TEXT NOT NULL DEFAULT '',
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notes_index (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    mtime REAL NOT NULL,
                    indexed_at REAL NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
                    title,
                    content,
                    content='notes_index',
                    content_rowid='id'
                );

                CREATE TRIGGER IF NOT EXISTS notes_ai AFTER INSERT ON notes_index BEGIN
                    INSERT INTO notes_fts(rowid, title, content) VALUES (new.id, new.title, new.content);
                END;

                CREATE TRIGGER IF NOT EXISTS notes_ad AFTER DELETE ON notes_index BEGIN
                    INSERT INTO notes_fts(notes_fts, rowid, title, content)
                    VALUES ('delete', old.id, old.title, old.content);
                END;

                CREATE TRIGGER IF NOT EXISTS notes_au AFTER UPDATE ON notes_index BEGIN
                    INSERT INTO notes_fts(notes_fts, rowid, title, content)
                    VALUES ('delete', old.id, old.title, old.content);
                    INSERT INTO notes_fts(rowid, title, content) VALUES (new.id, new.title, new.content);
                END;

                CREATE TABLE IF NOT EXISTS contacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    name_lower TEXT UNIQUE NOT NULL,
                    email TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    aliases_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL
                );
                """
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- Profile ---

    def set_profile(self, key: str, value: str) -> None:
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO profile (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key.strip(), value.strip(), now),
            )

    def get_profile(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM profile WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def all_profile(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM profile ORDER BY key").fetchall()
        return {row["key"]: row["value"] for row in rows}

    # --- Episodes & FTS5 search ---

    def add_episode(self, kind: str, content: str, metadata: dict[str, Any] | None = None) -> int:
        now = time.time()
        meta_json = json.dumps(metadata or {})
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO episodes (kind, content, metadata_json, created_at) VALUES (?, ?, ?, ?)",
                (kind, content, meta_json, now),
            )
            return int(cur.lastrowid)

    def search_episodes(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        tokens = [t.strip() for t in query.split() if t.strip().isalnum()]
        if not tokens:
            return self.recent_episodes(limit=limit)
        fts_query = " OR ".join(f'"{t}"*' for t in tokens[:8])
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT e.id, e.kind, e.content, e.metadata_json, e.created_at
                FROM episodes_fts f
                JOIN episodes e ON e.id = f.rowid
                WHERE episodes_fts MATCH ?
                ORDER BY bm25(episodes_fts), e.created_at DESC
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "kind": r["kind"],
                "content": r["content"],
                "metadata": json.loads(r["metadata_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def recent_episodes(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, kind, content, metadata_json, created_at FROM episodes ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "kind": r["kind"],
                "content": r["content"],
                "metadata": json.loads(r["metadata_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    # --- Jobs ---

    def create_job(self, prompt: str, tool_name: str = "") -> str:
        job_id = uuid.uuid4().hex[:10]
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO jobs (id, prompt, status, tool_name, summary, error, created_at, updated_at)
                VALUES (?, ?, 'queued', ?, '', '', ?, ?)
                """,
                (job_id, prompt, tool_name, now, now),
            )
        return job_id

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        tool_name: str | None = None,
        summary: str | None = None,
        error: str | None = None,
    ) -> None:
        fields: list[str] = ["updated_at = ?"]
        values: list[Any] = [time.time()]
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if tool_name is not None:
            fields.append("tool_name = ?")
            values.append(tool_name)
        if summary is not None:
            fields.append("summary = ?")
            values.append(summary)
        if error is not None:
            fields.append("error = ?")
            values.append(error)
        values.append(job_id)
        with self._lock, self._conn:
            self._conn.execute(f"UPDATE jobs SET {', '.join(fields)} WHERE id = ?", values)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

    def list_jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # --- Approvals ---

    def create_approval(
        self, job_id: str, tool_name: str, args: dict[str, Any], reason: str
    ) -> str:
        approval_id = uuid.uuid4().hex[:10]
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO approvals (id, job_id, tool_name, args_json, reason, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'pending', ?)
                """,
                (approval_id, job_id, tool_name, json.dumps(args), reason, now),
            )
        return approval_id

    def resolve_approval(self, approval_id: str, approved: bool) -> dict[str, Any] | None:
        new_status = "approved" if approved else "denied"
        now = time.time()
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT * FROM approvals WHERE id = ?", (approval_id,)
            ).fetchone()
            if not row or row["status"] != "pending":
                return None
            self._conn.execute(
                "UPDATE approvals SET status = ?, resolved_at = ? WHERE id = ?",
                (new_status, now, approval_id),
            )
        data = dict(row)
        data["status"] = new_status
        data["resolved_at"] = now
        return data

    def list_pending_approvals(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM approvals WHERE status = 'pending' ORDER BY created_at ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    # --- Reminders ---

    def add_reminder(self, text: str, due_at: str = "") -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO reminders (text, due_at, done, created_at) VALUES (?, ?, 0, ?)",
                (text.strip(), due_at.strip(), time.time()),
            )
            return int(cur.lastrowid)

    def list_reminders(self, include_done: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM reminders"
        if not include_done:
            query += " WHERE done = 0"
        query += " ORDER BY created_at DESC"
        with self._lock:
            rows = self._conn.execute(query).fetchall()
        return [dict(r) for r in rows]

    # --- Journal & Local Notes RAG ---

    def episodes_between(self, start_ts: float, end_ts: float, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, kind, content, metadata_json, created_at
                FROM episodes
                WHERE created_at >= ? AND created_at < ?
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (start_ts, end_ts, limit),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "kind": r["kind"],
                "content": r["content"],
                "metadata": json.loads(r["metadata_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def jobs_between(self, start_ts: float, end_ts: float, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM jobs
                WHERE created_at >= ? AND created_at < ?
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (start_ts, end_ts, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_note_mtime(self, path: str) -> float | None:
        with self._lock:
            row = self._conn.execute("SELECT mtime FROM notes_index WHERE path = ?", (path,)).fetchone()
        return float(row["mtime"]) if row else None

    def upsert_note_doc(self, path: str, title: str, content: str, mtime: float) -> None:
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO notes_index (path, title, content, mtime, indexed_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    title=excluded.title,
                    content=excluded.content,
                    mtime=excluded.mtime,
                    indexed_at=excluded.indexed_at
                """,
                (path, title, content, mtime, now),
            )

    def search_notes(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        tokens = [t.strip() for t in query.split() if any(ch.isalnum() for ch in t)]
        if not tokens:
            return []
        cleaned = ["".join(ch for ch in t if ch.isalnum() or ch in {"_", "-"}) for t in tokens[:8]]
        cleaned = [t for t in cleaned if t]
        if not cleaned:
            return []
        fts_query = " OR ".join(f'"{t}"*' for t in cleaned)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT n.path, n.title, snippet(notes_fts, 1, '[', ']', '...', 24) AS excerpt
                FROM notes_fts
                JOIN notes_index n ON n.id = notes_fts.rowid
                WHERE notes_fts MATCH ?
                ORDER BY bm25(notes_fts)
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()
        return [{"path": r["path"], "title": r["title"], "excerpt": r["excerpt"]} for r in rows]

    def count_notes(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM notes_index").fetchone()
        return int(row["cnt"]) if row else 0

    # --- Contacts ---

    @staticmethod
    def _row_to_contact(row: sqlite3.Row) -> dict[str, Any]:
        try:
            aliases = json.loads(row["aliases_json"])
            if not isinstance(aliases, list):
                aliases = []
        except ValueError:
            aliases = []
        return {
            "id": int(row["id"]),
            "name": str(row["name"]),
            "email": str(row["email"]),
            "phone": str(row["phone"]),
            "aliases": [str(a) for a in aliases],
            "notes": str(row["notes"]),
            "updated_at": float(row["updated_at"]),
        }

    def upsert_contact(
        self,
        name: str,
        email: str = "",
        phone: str = "",
        aliases: list[str] | None = None,
        notes: str = "",
    ) -> int:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Contact name cannot be empty")
        name_lower = clean_name.lower()
        now = time.time()
        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT id, email, phone, aliases_json, notes FROM contacts WHERE name_lower = ?",
                (name_lower,),
            ).fetchone()
            if existing:
                new_email = email.strip() or str(existing["email"])
                new_phone = phone.strip() or str(existing["phone"])
                new_notes = notes.strip() or str(existing["notes"])
                if aliases is not None:
                    merged_aliases = [a.strip() for a in aliases if a.strip()]
                    aliases_json = json.dumps(merged_aliases)
                else:
                    aliases_json = str(existing["aliases_json"])
                self._conn.execute(
                    """
                    UPDATE contacts
                    SET email = ?, phone = ?, aliases_json = ?, notes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_email, new_phone, aliases_json, new_notes, now, existing["id"]),
                )
                return int(existing["id"])

            clean_aliases = [a.strip() for a in (aliases or []) if a.strip()]
            cur = self._conn.execute(
                """
                INSERT INTO contacts (name, name_lower, email, phone, aliases_json, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (clean_name, name_lower, email.strip(), phone.strip(), json.dumps(clean_aliases), notes.strip(), now),
            )
            return int(cur.lastrowid)

    def find_contacts(self, query: str) -> list[dict[str, Any]]:
        q = query.strip().lower()
        if not q:
            return []
        with self._lock:
            rows = self._conn.execute("SELECT * FROM contacts ORDER BY name_lower ASC").fetchall()
        contacts = [self._row_to_contact(r) for r in rows]

        exact = [
            c
            for c in contacts
            if c["name"].lower() == q or any(a.lower() == q for a in c["aliases"])
        ]
        if exact:
            return exact

        return [
            c
            for c in contacts
            if q in c["name"].lower()
            or any(q in a.lower() for a in c["aliases"])
            or (c["email"] and q == c["email"].lower())
        ]

    def list_contacts(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM contacts ORDER BY name_lower ASC").fetchall()
        return [self._row_to_contact(r) for r in rows]

    def delete_contact(self, name_or_id: str | int) -> bool:
        with self._lock, self._conn:
            if isinstance(name_or_id, int) or str(name_or_id).isdigit():
                cur = self._conn.execute("DELETE FROM contacts WHERE id = ?", (int(name_or_id),))
            else:
                cur = self._conn.execute(
                    "DELETE FROM contacts WHERE name_lower = ?",
                    (str(name_or_id).strip().lower(),),
                )
            return cur.rowcount > 0
