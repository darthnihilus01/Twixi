"""Unit tests for SQLite + FTS5 MemoryStore."""

from __future__ import annotations

from pathlib import Path

from twixi.memory.store import MemoryStore


def test_profile_and_fts_episodes(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        store.set_profile("preferred_name", "Alex")
        assert store.get_profile("preferred_name") == "Alex"
        assert store.all_profile() == {"preferred_name": "Alex"}

        store.add_episode("note", "Quarterly tax deadline is April fifteenth")
        store.add_episode("note", "Favorite coffee is oat milk latte")

        hits = store.search_episodes("tax deadline")
        assert len(hits) == 1
        assert "tax" in hits[0]["content"].lower()
    finally:
        store.close()


def test_job_and_approval_lifecycle(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        job_id = store.create_job("delete old file", tool_name="delete_file")
        job = store.get_job(job_id)
        assert job is not None and job["status"] == "queued"

        store.update_job(job_id, status="needs_approval")
        approval_id = store.create_approval(
            job_id, "delete_file", {"path": "/tmp/a"}, "Confirm deletion"
        )
        pending = store.list_pending_approvals()
        assert len(pending) == 1 and pending[0]["id"] == approval_id

        resolved = store.resolve_approval(approval_id, approved=True)
        assert resolved is not None and resolved["status"] == "approved"
        assert store.list_pending_approvals() == []
        # Resolving a second time returns None
        assert store.resolve_approval(approval_id, approved=False) is None
    finally:
        store.close()


def test_reminders(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    try:
        rid = store.add_reminder("Buy milk", due_at="tonight")
        items = store.list_reminders()
        assert len(items) == 1
        assert items[0]["id"] == rid
        assert items[0]["text"] == "Buy milk"
    finally:
        store.close()
