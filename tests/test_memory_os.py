"""Tests for Task 2: MemoryOS three-tier storage engine (STM, MTM, LPM)."""

from __future__ import annotations

import time
from pathlib import Path

from twixi.memory.os_memory import MemoryOS
from twixi.memory.store import MemoryStore


def test_stm_fifo_migrates_oldest_to_mtm(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        mem = MemoryOS(store, cfg={"memoryos_stm_size": 3})
        for i in range(5):
            mem.add_dialogue(f"query {i}", f"response {i}", timestamp=1000.0 + i)

        stats = mem.stats()
        assert stats["stm_pages"] == 3
        assert stats["mtm_pages"] == 2
        res = mem.retrieve("query")
        assert [p["query"] for p in res["stm_pages"]] == ["query 2", "query 3", "query 4"]
    finally:
        store.close()


def test_mtm_merges_similar_topic_and_splits_unrelated(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        mem = MemoryOS(store, cfg={"memoryos_stm_size": 1, "memoryos_theta": 0.5})
        mem.add_dialogue("python asyncio event loop", "use asyncio run for tasks")
        mem.add_dialogue("python asyncio tasks", "gather runs coroutines concurrently")
        mem.add_dialogue("italian pasta recipe", "boil salted water and add basil")
        # Flush last page from STM to MTM
        mem.add_dialogue("weekend hiking trail", "bring water and boots")

        stats = mem.stats()
        # asyncio pages should merge into 1 segment; pasta is separate -> 2 segments total in MTM
        assert stats["mtm_segments"] == 2
        assert stats["mtm_pages"] == 3
    finally:
        store.close()


def test_heat_promotion_to_lpm_resets_l_interaction(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        mem = MemoryOS(
            store,
            cfg={
                "memoryos_stm_size": 1,
                "memoryos_theta": 0.4,
                "memoryos_heat_threshold": 3.0,
            },
        )
        now = time.time()
        mem.add_dialogue("aditya youtube rust video", "sent rust video link to aditya", timestamp=now)
        mem.add_dialogue("aditya rust tutorial video", "shared rust tutorial with aditya", timestamp=now + 1)
        mem.add_dialogue("aditya rust video notes", "saved rust notes for aditya", timestamp=now + 2)
        mem.add_dialogue("unrelated topic", "ok", timestamp=now + 3)

        # Trigger retrieval to push heat over threshold if not already promoted
        res = mem.retrieve("aditya rust video")
        assert len(res["lpm_kb"]) >= 1

        with store._lock:
            row = store._conn.execute(
                "SELECT l_interaction FROM mem_mtm_segments WHERE keywords_json LIKE '%rust%'"
            ).fetchone()
        assert row is not None
        assert int(row["l_interaction"]) == 0
    finally:
        store.close()


def test_mtm_evicts_lowest_heat_not_oldest(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        mem = MemoryOS(
            store,
            cfg={
                "memoryos_stm_size": 1,
                "memoryos_mtm_max_segments": 3,
                "memoryos_theta": 0.9,
            },
        )
        now = time.time()
        mem.add_dialogue("alpha quantum physics", "notes on quantum", timestamp=now)
        mem.add_dialogue("beta gardening soil", "compost tips", timestamp=now + 1)
        mem.add_dialogue("gamma astronomy stars", "telescope guide", timestamp=now + 2)
        # Flush gamma into MTM via delta; first heat up alpha so alpha is NOT lowest heat
        for _ in range(5):
            mem.retrieve("alpha quantum physics")
        mem.add_dialogue("delta chess openings", "sicilian defense", timestamp=now + 3)
        # Now flush delta into MTM -> triggers eviction of coldest (beta or gamma), NOT alpha
        mem.add_dialogue("epsilon placeholder", "flush", timestamp=now + 4)

        assert mem.stats()["mtm_segments"] == 3
        with store._lock:
            summaries = [
                r["summary"] for r in store._conn.execute("SELECT summary FROM mem_mtm_segments").fetchall()
            ]
        assert any("quantum" in s for s in summaries)
    finally:
        store.close()


def test_lpm_fifo_capacity_enforced(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        mem = MemoryOS(store, cfg={"memoryos_lpm_capacity": 5})
        for i in range(7):
            mem.add_user_kb(f"fact {i}")
        with store._lock:
            rows = store._conn.execute("SELECT content FROM mem_lpm_user_kb ORDER BY id ASC").fetchall()
        assert len(rows) == 5
        assert [r["content"] for r in rows] == [f"fact {i}" for i in range(2, 7)]
    finally:
        store.close()


def test_retrieve_returns_all_three_tiers(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        store.set_profile("preferred_name", "Tinchu")
        mem = MemoryOS(store, cfg={"memoryos_stm_size": 2})
        mem.add_dialogue("hello twixi", "hi there")
        mem.add_user_kb("prefers dark mode")
        mem.add_agent_trait("concise and friendly")

        res = mem.retrieve("hello")
        assert set(res.keys()) == {
            "stm_pages",
            "mtm_pages",
            "lpm_kb",
            "lpm_user_traits",
            "lpm_agent_traits",
            "profile",
        }
        assert res["profile"]["preferred_name"] == "Tinchu"
        assert len(res["stm_pages"]) == 1
        assert len(res["lpm_kb"]) == 1
        assert len(res["lpm_agent_traits"]) == 1
    finally:
        store.close()
