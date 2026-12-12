"""Isolated SQLite persistence for Twixi Web Portal users, sessions, linked accounts, and audit events."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from twixi.portal.security import generate_token, hash_token


class PortalStore:
    """Thread-safe SQLite store for portal authentication and per-user linked accounts."""

    SCHEMA_VERSION = 1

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
                f"""
                PRAGMA journal_mode=WAL;
                PRAGMA busy_timeout=5000;
                PRAGMA foreign_keys=ON;

                CREATE TABLE IF NOT EXISTS portal_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT UNIQUE NOT NULL,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    is_owner INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS portal_sessions (
                    token_hash TEXT PRIMARY KEY,
                    session_id TEXT UNIQUE NOT NULL,
                    user_id INTEGER NOT NULL REFERENCES portal_users(id) ON DELETE CASCADE,
                    csrf_token TEXT NOT NULL,
                    user_agent TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    last_seen_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_portal_sessions_user ON portal_sessions(user_id);

                CREATE TABLE IF NOT EXISTS linked_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES portal_users(id) ON DELETE CASCADE,
                    provider TEXT NOT NULL,
                    account_label TEXT NOT NULL DEFAULT '',
                    auth_type TEXT NOT NULL DEFAULT 'api_key',
                    status TEXT NOT NULL DEFAULT 'connected',
                    secret_blob TEXT NOT NULL DEFAULT '',
                    secret_hint TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{{}}',
                    scopes_json TEXT NOT NULL DEFAULT '[]',
                    last_tested_at REAL,
                    last_test_status TEXT NOT NULL DEFAULT '',
                    last_test_detail TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL,
                    UNIQUE(user_id, provider)
                );

                CREATE TABLE IF NOT EXISTS portal_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER REFERENCES portal_users(id) ON DELETE SET NULL,
                    event_type TEXT NOT NULL,
                    provider TEXT NOT NULL DEFAULT '',
                    outcome TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                );

                PRAGMA user_version={self.SCHEMA_VERSION};
                """
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- Users ---

    def count_users(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS c FROM portal_users").fetchone()
            return int(row["c"]) if row else 0

    def create_user(self, email: str, display_name: str, password_hash: str) -> dict[str, Any]:
        norm_email = email.strip().lower()
        clean_name = display_name.strip() or norm_email.split("@", 1)[0]
        now = time.time()
        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT id FROM portal_users WHERE email = ?", (norm_email,)
            ).fetchone()
            if existing is not None:
                raise ValueError("email_exists")
            count_row = self._conn.execute("SELECT COUNT(*) AS c FROM portal_users").fetchone()
            is_owner = 1 if (count_row and int(count_row["c"]) == 0) else 0
            cur = self._conn.execute(
                """
                INSERT INTO portal_users (email, display_name, password_hash, is_owner, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (norm_email, clean_name, password_hash, is_owner, now, now),
            )
            uid = int(cur.lastrowid)
        user = self.get_user_by_id(uid)
        assert user is not None
        return user

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        norm = email.strip().lower()
        with self._lock:
            row = self._conn.execute("SELECT * FROM portal_users WHERE email = ?", (norm,)).fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM portal_users WHERE id = ?", (int(user_id),)).fetchone()
            return dict(row) if row else None

    def delete_user(self, user_id: int) -> bool:
        uid = int(user_id)
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM portal_events WHERE user_id = ?", (uid,))
            cur = self._conn.execute("DELETE FROM portal_users WHERE id = ?", (uid,))
            return cur.rowcount > 0

    # --- Sessions ---

    def create_session(
        self,
        user_id: int,
        *,
        user_agent: str = "",
        ttl_s: float = 7 * 86400.0,
    ) -> tuple[str, dict[str, Any]]:
        raw_token = generate_token(32)
        token_hash = hash_token(raw_token)
        session_id = generate_token(12)
        csrf_token = generate_token(24)
        now = time.time()
        expires_at = now + ttl_s
        ua = (user_agent or "")[:240]
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO portal_sessions
                (token_hash, session_id, user_id, csrf_token, user_agent, created_at, last_seen_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (token_hash, session_id, int(user_id), csrf_token, ua, now, now, expires_at),
            )
        return raw_token, {
            "session_id": session_id,
            "user_id": int(user_id),
            "csrf_token": csrf_token,
            "user_agent": ua,
            "created_at": now,
            "last_seen_at": now,
            "expires_at": expires_at,
        }

    def get_session_with_user(self, raw_token: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        if not raw_token:
            return None
        thash = hash_token(raw_token)
        now = time.time()
        with self._lock, self._conn:
            row = self._conn.execute(
                """
                SELECT s.*, u.id AS u_id, u.email AS u_email, u.display_name AS u_display_name,
                       u.is_owner AS u_is_owner, u.created_at AS u_created_at
                FROM portal_sessions s
                JOIN portal_users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                """,
                (thash,),
            ).fetchone()
            if row is None:
                return None
            if float(row["expires_at"]) <= now:
                self._conn.execute("DELETE FROM portal_sessions WHERE token_hash = ?", (thash,))
                return None
            self._conn.execute(
                "UPDATE portal_sessions SET last_seen_at = ? WHERE token_hash = ?",
                (now, thash),
            )
        session = {
            "session_id": row["session_id"],
            "user_id": int(row["user_id"]),
            "csrf_token": row["csrf_token"],
            "user_agent": row["user_agent"],
            "created_at": float(row["created_at"]),
            "last_seen_at": now,
            "expires_at": float(row["expires_at"]),
        }
        user = {
            "id": int(row["u_id"]),
            "email": row["u_email"],
            "display_name": row["u_display_name"],
            "is_owner": bool(row["u_is_owner"]),
            "created_at": float(row["u_created_at"]),
        }
        return session, user

    def delete_session_by_token(self, raw_token: str) -> None:
        if not raw_token:
            return
        thash = hash_token(raw_token)
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM portal_sessions WHERE token_hash = ?", (thash,))

    def list_user_sessions(self, user_id: int) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM portal_sessions WHERE expires_at <= ?", (now,))
            rows = self._conn.execute(
                """
                SELECT session_id, user_agent, created_at, last_seen_at, expires_at
                FROM portal_sessions
                WHERE user_id = ?
                ORDER BY last_seen_at DESC
                """,
                (int(user_id),),
            ).fetchall()
        return [dict(r) for r in rows]

    def revoke_session(self, user_id: int, session_id: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM portal_sessions WHERE user_id = ? AND session_id = ?",
                (int(user_id), session_id),
            )
            return cur.rowcount > 0

    # --- Linked Accounts ---

    def list_linked_accounts(self, user_id: int) -> dict[str, dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM linked_accounts WHERE user_id = ?",
                (int(user_id),),
            ).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = dict(row)
            item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
            item["scopes"] = json.loads(item.pop("scopes_json") or "[]")
            out[item["provider"]] = item
        return out

    def get_linked_account(self, user_id: int, provider: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM linked_accounts WHERE user_id = ? AND provider = ?",
                (int(user_id), provider),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
        item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
        item["scopes"] = json.loads(item.pop("scopes_json") or "[]")
        return item

    def upsert_linked_account(
        self,
        user_id: int,
        provider: str,
        *,
        account_label: str,
        auth_type: str,
        status: str,
        secret_blob: str | None = None,
        secret_hint: str | None = None,
        metadata: dict[str, Any] | None = None,
        scopes: list[str] | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        meta_json = json.dumps(metadata or {})
        scopes_json = json.dumps(scopes or [])
        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT secret_blob, secret_hint FROM linked_accounts WHERE user_id = ? AND provider = ?",
                (int(user_id), provider),
            ).fetchone()
            final_blob = existing["secret_blob"] if (secret_blob is None and existing) else (secret_blob or "")
            final_hint = existing["secret_hint"] if (secret_hint is None and existing) else (secret_hint or "")
            self._conn.execute(
                """
                INSERT INTO linked_accounts
                (user_id, provider, account_label, auth_type, status, secret_blob, secret_hint, metadata_json, scopes_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, provider) DO UPDATE SET
                    account_label = excluded.account_label,
                    auth_type = excluded.auth_type,
                    status = excluded.status,
                    secret_blob = excluded.secret_blob,
                    secret_hint = excluded.secret_hint,
                    metadata_json = excluded.metadata_json,
                    scopes_json = excluded.scopes_json,
                    updated_at = excluded.updated_at
                """,
                (
                    int(user_id),
                    provider,
                    account_label,
                    auth_type,
                    status,
                    final_blob,
                    final_hint,
                    meta_json,
                    scopes_json,
                    now,
                ),
            )
        acct = self.get_linked_account(user_id, provider)
        assert acct is not None
        return acct

    def update_account_test_result(
        self,
        user_id: int,
        provider: str,
        *,
        test_status: str,
        test_detail: str,
        status: str | None = None,
    ) -> None:
        now = time.time()
        with self._lock, self._conn:
            if status is not None:
                self._conn.execute(
                    """
                    UPDATE linked_accounts
                    SET last_tested_at = ?, last_test_status = ?, last_test_detail = ?, status = ?, updated_at = ?
                    WHERE user_id = ? AND provider = ?
                    """,
                    (now, test_status, test_detail[:300], status, now, int(user_id), provider),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE linked_accounts
                    SET last_tested_at = ?, last_test_status = ?, last_test_detail = ?, updated_at = ?
                    WHERE user_id = ? AND provider = ?
                    """,
                    (now, test_status, test_detail[:300], now, int(user_id), provider),
                )

    def delete_linked_account(self, user_id: int, provider: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM linked_accounts WHERE user_id = ? AND provider = ?",
                (int(user_id), provider),
            )
            return cur.rowcount > 0

    # --- Audit Events ---

    def record_event(
        self,
        user_id: int | None,
        event_type: str,
        outcome: str,
        *,
        provider: str = "",
        detail: str = "",
    ) -> None:
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO portal_events (user_id, event_type, provider, outcome, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, event_type, provider, outcome, detail[:240], now),
            )

    def list_events(self, user_id: int, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, event_type, provider, outcome, detail, created_at
                FROM portal_events
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (int(user_id), int(limit)),
            ).fetchall()
        return [dict(r) for r in rows]
