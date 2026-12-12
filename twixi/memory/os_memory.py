"""MemoryOS three-tier hierarchical memory engine for Twixi.

Implements the architecture from Kang et al., "Memory OS of AI Agent" (arXiv:2506.06326):
- Short-Term Memory (STM): fixed-capacity FIFO queue of dialogue pages with meta_chain.
- Mid-Term Memory (MTM): segmented paging grouped by F_score = cos(e_s, e_p) + Jaccard(K_s, K_p),
  with Heat = alpha * N_visit + beta * L_interaction + gamma * exp(-dt / mu).
  Evicts lowest-Heat segments when exceeding max_segments; promotes Heat > tau to LPM
  and resets L_interaction to 0.
- Long-Term Personal Memory (LPM): User KB, User Traits, Agent Traits (FIFO capacity),
  paired with static User Profile (reusing MemoryStore.profile).
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from typing import Any, Callable

from twixi.memory.store import MemoryStore

EmbedFn = Callable[[str], dict[str, float]]

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do",
        "for", "from", "get", "go", "got", "has", "have", "he", "her", "hey",
        "hi", "him", "his", "how", "i", "if", "in", "is", "it", "its", "just",
        "me", "my", "no", "not", "of", "ok", "okay", "on", "or", "our", "out",
        "please", "she", "so", "some", "tell", "that", "the", "their", "them",
        "then", "there", "these", "they", "this", "to", "too", "twixi", "up",
        "us", "use", "was", "we", "were", "what", "when", "where", "which",
        "who", "will", "with", "would", "you", "your",
    }
)


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]


def default_embed(text: str) -> dict[str, float]:
    """Zero-dependency normalized term-frequency embedding vector."""
    tokens = _tokenize(text)
    if not tokens:
        return {}
    counts = Counter(tokens)
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {k: v / norm for k, v in counts.items()}


def extract_keywords(text: str, limit: int = 8) -> list[str]:
    """Extract top stopword-filtered keywords for Jaccard topic matching."""
    tokens = _tokenize(text)
    if not tokens:
        return []
    return [w for w, _ in Counter(tokens).most_common(limit)]


def cosine_similarity(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(val * b.get(k, 0.0) for k, val in a.items())
    na = math.sqrt(sum(v * v for v in a.values())) or 1.0
    nb = math.sqrt(sum(v * v for v in b.values())) or 1.0
    return dot / (na * nb)


def jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _merge_vectors(base: dict[str, float], new: dict[str, float]) -> dict[str, float]:
    combined: dict[str, float] = dict(base)
    for k, v in new.items():
        combined[k] = combined.get(k, 0.0) + v
    norm = math.sqrt(sum(v * v for v in combined.values())) or 1.0
    return {k: v / norm for k, v in combined.items()}


class MemoryOS:
    """Three-tier STM / MTM / LPM memory manager backed by MemoryStore's SQLite DB."""

    def __init__(
        self,
        store: MemoryStore,
        *,
        cfg: dict[str, Any] | None = None,
        embed_fn: EmbedFn | None = None,
    ):
        self.store = store
        cfg = cfg or {}
        self.stm_size = max(1, int(cfg.get("memoryos_stm_size", 7)))
        self.max_segments = max(1, int(cfg.get("memoryos_mtm_max_segments", 200)))
        self.lpm_capacity = max(1, int(cfg.get("memoryos_lpm_capacity", 100)))
        self.heat_threshold = float(cfg.get("memoryos_heat_threshold", 5.0))
        self.theta = float(cfg.get("memoryos_theta", 0.6))
        self.mu = float(cfg.get("memoryos_mu", 1e7))
        self.alpha = float(cfg.get("memoryos_alpha", 1.0))
        self.beta = float(cfg.get("memoryos_beta", 1.0))
        self.gamma = float(cfg.get("memoryos_gamma", 1.0))
        self.embed_fn = embed_fn or default_embed
        self._init_schema()

    def _init_schema(self) -> None:
        with self.store._lock, self.store._conn:
            self.store._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS mem_stm_pages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query TEXT NOT NULL,
                    response TEXT NOT NULL,
                    meta_chain TEXT NOT NULL DEFAULT '',
                    timestamp REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS mem_mtm_segments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    summary TEXT NOT NULL,
                    keywords_json TEXT NOT NULL DEFAULT '[]',
                    vector_json TEXT NOT NULL DEFAULT '{}',
                    n_visit INTEGER NOT NULL DEFAULT 0,
                    l_interaction INTEGER NOT NULL DEFAULT 0,
                    last_access REAL NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS mem_mtm_pages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    segment_id INTEGER NOT NULL,
                    query TEXT NOT NULL,
                    response TEXT NOT NULL,
                    meta_chain TEXT NOT NULL DEFAULT '',
                    keywords_json TEXT NOT NULL DEFAULT '[]',
                    vector_json TEXT NOT NULL DEFAULT '{}',
                    timestamp REAL NOT NULL,
                    FOREIGN KEY(segment_id) REFERENCES mem_mtm_segments(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS mem_lpm_user_kb (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    vector_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS mem_lpm_user_traits (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS mem_lpm_agent_traits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    vector_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL
                );
                """
            )

    def f_score(
        self,
        seg_vec: dict[str, float],
        page_vec: dict[str, float],
        seg_keywords: set[str],
        page_keywords: set[str],
    ) -> float:
        return cosine_similarity(seg_vec, page_vec) + jaccard_similarity(seg_keywords, page_keywords)

    def compute_heat(
        self,
        n_visit: int,
        l_interaction: int,
        last_access: float,
        now: float | None = None,
    ) -> float:
        ref = time.time() if now is None else now
        dt = max(0.0, ref - last_access)
        recency = math.exp(-dt / self.mu) if self.mu > 0 else 0.0
        return self.alpha * n_visit + self.beta * l_interaction + self.gamma * recency

    def _build_meta_chain(self, query: str, response: str, prev_meta: str, prev_vec: dict[str, float]) -> str:
        cur_vec = self.embed_fn(f"{query} {response}")
        snippet = f"{query[:80]} -> {response[:80]}".strip()
        if prev_meta and cosine_similarity(prev_vec, cur_vec) >= 0.25:
            return f"{prev_meta} | {snippet}"[-400:]
        return snippet[:400]

    def add_dialogue(self, query: str, response: str, *, timestamp: float | None = None) -> dict[str, Any]:
        ts = time.time() if timestamp is None else float(timestamp)
        with self.store._lock:
            prev = self.store._conn.execute(
                "SELECT query, response, meta_chain FROM mem_stm_pages ORDER BY id DESC LIMIT 1"
            ).fetchone()
        prev_meta = str(prev["meta_chain"]) if prev else ""
        prev_vec = self.embed_fn(f"{prev['query']} {prev['response']}") if prev else {}
        meta_chain = self._build_meta_chain(query, response, prev_meta, prev_vec)

        with self.store._lock, self.store._conn:
            cur = self.store._conn.execute(
                "INSERT INTO mem_stm_pages (query, response, meta_chain, timestamp) VALUES (?, ?, ?, ?)",
                (query, response, meta_chain, ts),
            )
            page_id = int(cur.lastrowid)
            stm_rows = self.store._conn.execute(
                "SELECT id, query, response, meta_chain, timestamp FROM mem_stm_pages ORDER BY id ASC"
            ).fetchall()

        migrated: list[dict[str, Any]] = []
        overflow = len(stm_rows) - self.stm_size
        if overflow > 0:
            to_move = stm_rows[:overflow]
            for row in to_move:
                with self.store._lock, self.store._conn:
                    self.store._conn.execute("DELETE FROM mem_stm_pages WHERE id = ?", (row["id"],))
                seg_id = self._insert_into_mtm(
                    query=str(row["query"]),
                    response=str(row["response"]),
                    meta_chain=str(row["meta_chain"]),
                    timestamp=float(row["timestamp"]),
                )
                migrated.append({"stm_id": int(row["id"]), "segment_id": seg_id})

        return {"page_id": page_id, "meta_chain": meta_chain, "migrated": migrated}

    def _insert_into_mtm(self, *, query: str, response: str, meta_chain: str, timestamp: float) -> int:
        text = f"{query} {response}"
        page_vec = self.embed_fn(text)
        page_kw = extract_keywords(text)
        page_kw_set = set(page_kw)

        with self.store._lock:
            segments = self.store._conn.execute("SELECT * FROM mem_mtm_segments").fetchall()

        best_seg = None
        best_score = -1.0
        for seg in segments:
            seg_vec = json.loads(seg["vector_json"])
            seg_kw = set(json.loads(seg["keywords_json"]))
            score = self.f_score(seg_vec, page_vec, seg_kw, page_kw_set)
            if score > best_score:
                best_score = score
                best_seg = seg

        if best_seg is not None and best_score > self.theta:
            seg_id = int(best_seg["id"])
            merged_vec = _merge_vectors(json.loads(best_seg["vector_json"]), page_vec)
            merged_kw = list(dict.fromkeys(json.loads(best_seg["keywords_json"]) + page_kw))[:16]
            new_l = int(best_seg["l_interaction"]) + 1
            summary = f"{best_seg['summary']} | {query[:80]}"[-500:]
            with self.store._lock, self.store._conn:
                self.store._conn.execute(
                    """
                    UPDATE mem_mtm_segments
                    SET summary = ?, keywords_json = ?, vector_json = ?, l_interaction = ?, last_access = ?
                    WHERE id = ?
                    """,
                    (summary, json.dumps(merged_kw), json.dumps(merged_vec), new_l, timestamp, seg_id),
                )
        else:
            summary = f"{query[:120]}: {response[:120]}".strip()
            with self.store._lock, self.store._conn:
                cur = self.store._conn.execute(
                    """
                    INSERT INTO mem_mtm_segments
                    (summary, keywords_json, vector_json, n_visit, l_interaction, last_access, created_at)
                    VALUES (?, ?, ?, 0, 1, ?, ?)
                    """,
                    (summary, json.dumps(page_kw), json.dumps(page_vec), timestamp, timestamp),
                )
                seg_id = int(cur.lastrowid)

        with self.store._lock, self.store._conn:
            self.store._conn.execute(
                """
                INSERT INTO mem_mtm_pages
                (segment_id, query, response, meta_chain, keywords_json, vector_json, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (seg_id, query, response, meta_chain, json.dumps(page_kw), json.dumps(page_vec), timestamp),
            )

        self._maybe_promote_segment(seg_id)
        self._evict_cold_segments()
        return seg_id

    def _maybe_promote_segment(self, seg_id: int) -> bool:
        with self.store._lock:
            seg = self.store._conn.execute("SELECT * FROM mem_mtm_segments WHERE id = ?", (seg_id,)).fetchone()
        if not seg:
            return False
        heat = self.compute_heat(int(seg["n_visit"]), int(seg["l_interaction"]), float(seg["last_access"]))
        if heat <= self.heat_threshold:
            return False

        self.add_user_kb(str(seg["summary"]))
        with self.store._lock, self.store._conn:
            self.store._conn.execute(
                "UPDATE mem_mtm_segments SET l_interaction = 0 WHERE id = ?",
                (seg_id,),
            )
        return True

    def _evict_cold_segments(self) -> int:
        with self.store._lock:
            segs = self.store._conn.execute("SELECT id, n_visit, l_interaction, last_access FROM mem_mtm_segments").fetchall()
        overflow = len(segs) - self.max_segments
        if overflow <= 0:
            return 0
        now = time.time()
        scored = [
            (self.compute_heat(int(s["n_visit"]), int(s["l_interaction"]), float(s["last_access"]), now=now), int(s["id"]))
            for s in segs
        ]
        scored.sort(key=lambda pair: pair[0])
        to_drop = [seg_id for _, seg_id in scored[:overflow]]
        with self.store._lock, self.store._conn:
            for seg_id in to_drop:
                self.store._conn.execute("DELETE FROM mem_mtm_pages WHERE segment_id = ?", (seg_id,))
                self.store._conn.execute("DELETE FROM mem_mtm_segments WHERE id = ?", (seg_id,))
        return len(to_drop)

    def add_user_kb(self, content: str) -> int:
        vec = self.embed_fn(content)
        now = time.time()
        with self.store._lock, self.store._conn:
            cur = self.store._conn.execute(
                "INSERT INTO mem_lpm_user_kb (content, vector_json, created_at) VALUES (?, ?, ?)",
                (content.strip(), json.dumps(vec), now),
            )
            row_id = int(cur.lastrowid)
            cnt = self.store._conn.execute("SELECT COUNT(*) AS c FROM mem_lpm_user_kb").fetchone()["c"]
            if int(cnt) > self.lpm_capacity:
                drop = int(cnt) - self.lpm_capacity
                self.store._conn.execute(
                    "DELETE FROM mem_lpm_user_kb WHERE id IN (SELECT id FROM mem_lpm_user_kb ORDER BY id ASC LIMIT ?)",
                    (drop,),
                )
        return row_id

    def add_agent_trait(self, content: str) -> int:
        vec = self.embed_fn(content)
        now = time.time()
        with self.store._lock, self.store._conn:
            cur = self.store._conn.execute(
                "INSERT INTO mem_lpm_agent_traits (content, vector_json, created_at) VALUES (?, ?, ?)",
                (content.strip(), json.dumps(vec), now),
            )
            row_id = int(cur.lastrowid)
            cnt = self.store._conn.execute("SELECT COUNT(*) AS c FROM mem_lpm_agent_traits").fetchone()["c"]
            if int(cnt) > self.lpm_capacity:
                drop = int(cnt) - self.lpm_capacity
                self.store._conn.execute(
                    "DELETE FROM mem_lpm_agent_traits WHERE id IN (SELECT id FROM mem_lpm_agent_traits ORDER BY id ASC LIMIT ?)",
                    (drop,),
                )
        return row_id

    def set_user_trait(self, key: str, value: str) -> None:
        with self.store._lock, self.store._conn:
            self.store._conn.execute(
                """
                INSERT INTO mem_lpm_user_traits (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key.strip(), value.strip(), time.time()),
            )

    def retrieve(self, query: str, *, top_m: int = 5, top_k: int = 10) -> dict[str, Any]:
        q_vec = self.embed_fn(query)
        q_kw = set(extract_keywords(query))
        now = time.time()

        # 1. STM: return all recent dialogue pages
        with self.store._lock:
            stm_rows = self.store._conn.execute(
                "SELECT id, query, response, meta_chain, timestamp FROM mem_stm_pages ORDER BY id ASC"
            ).fetchall()
            seg_rows = self.store._conn.execute("SELECT * FROM mem_mtm_segments").fetchall()
            kb_rows = self.store._conn.execute("SELECT id, content, vector_json, created_at FROM mem_lpm_user_kb").fetchall()
            utrait_rows = self.store._conn.execute("SELECT key, value FROM mem_lpm_user_traits ORDER BY key").fetchall()
            atrait_rows = self.store._conn.execute(
                "SELECT id, content, vector_json, created_at FROM mem_lpm_agent_traits"
            ).fetchall()

        stm_pages = [dict(r) for r in stm_rows]

        # 2. MTM two-stage retrieval: top-m segments via F_score, then top-k pages via cosine similarity
        scored_segs: list[tuple[float, Any]] = []
        for seg in seg_rows:
            s_vec = json.loads(seg["vector_json"])
            s_kw = set(json.loads(seg["keywords_json"]))
            score = self.f_score(s_vec, q_vec, s_kw, q_kw)
            if score > 0:
                scored_segs.append((score, seg))
        scored_segs.sort(key=lambda pair: pair[0], reverse=True)
        top_segs = scored_segs[:top_m]

        mtm_pages: list[dict[str, Any]] = []
        if top_segs:
            hit_ids = [int(seg["id"]) for _, seg in top_segs]
            with self.store._lock, self.store._conn:
                for sid in hit_ids:
                    self.store._conn.execute(
                        "UPDATE mem_mtm_segments SET n_visit = n_visit + 1, last_access = ? WHERE id = ?",
                        (now, sid),
                    )
                placeholders = ",".join("?" for _ in hit_ids)
                p_rows = self.store._conn.execute(
                    f"SELECT id, segment_id, query, response, meta_chain, vector_json, timestamp FROM mem_mtm_pages WHERE segment_id IN ({placeholders})",
                    hit_ids,
                ).fetchall()
            for sid in hit_ids:
                self._maybe_promote_segment(sid)

            scored_pages = [
                (cosine_similarity(json.loads(p["vector_json"]), q_vec), p) for p in p_rows
            ]
            scored_pages.sort(key=lambda pair: pair[0], reverse=True)
            mtm_pages = [
                {
                    "id": int(p["id"]),
                    "segment_id": int(p["segment_id"]),
                    "query": str(p["query"]),
                    "response": str(p["response"]),
                    "meta_chain": str(p["meta_chain"]),
                    "timestamp": float(p["timestamp"]),
                }
                for _, p in scored_pages[:top_k]
            ]

        # 3. LPM: top-10 semantically relevant KB & agent traits + full profile & user traits
        kb_scored = sorted(
            ((cosine_similarity(json.loads(r["vector_json"]), q_vec), r) for r in kb_rows),
            key=lambda pair: pair[0],
            reverse=True,
        )
        atrait_scored = sorted(
            ((cosine_similarity(json.loads(r["vector_json"]), q_vec), r) for r in atrait_rows),
            key=lambda pair: pair[0],
            reverse=True,
        )

        return {
            "stm_pages": stm_pages,
            "mtm_pages": mtm_pages,
            "lpm_kb": [str(r["content"]) for _, r in kb_scored[:10]],
            "lpm_user_traits": {str(r["key"]): str(r["value"]) for r in utrait_rows},
            "lpm_agent_traits": [str(r["content"]) for _, r in atrait_scored[:10]],
            "profile": self.store.all_profile(),
        }

    def stats(self) -> dict[str, int]:
        with self.store._lock:
            c = self.store._conn
            return {
                "stm_pages": int(c.execute("SELECT COUNT(*) FROM mem_stm_pages").fetchone()[0]),
                "mtm_segments": int(c.execute("SELECT COUNT(*) FROM mem_mtm_segments").fetchone()[0]),
                "mtm_pages": int(c.execute("SELECT COUNT(*) FROM mem_mtm_pages").fetchone()[0]),
                "lpm_kb": int(c.execute("SELECT COUNT(*) FROM mem_lpm_user_kb").fetchone()[0]),
                "lpm_user_traits": int(c.execute("SELECT COUNT(*) FROM mem_lpm_user_traits").fetchone()[0]),
                "lpm_agent_traits": int(c.execute("SELECT COUNT(*) FROM mem_lpm_agent_traits").fetchone()[0]),
            }
