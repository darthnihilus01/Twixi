"""Unit tests for IntentRouter and JobWorker approval gating."""

from __future__ import annotations

import asyncio
from pathlib import Path

from twixi.agent.router import route_locally
from twixi.agent.tools.base import ToolRegistry
from twixi.agent.tools.email import register_email_tools
from twixi.agent.tools.system import register_system_tools
from twixi.agent.worker import JobWorker, PlannedAction
from twixi.memory.store import MemoryStore


def _setup(tmp_path: Path):
    allowed = tmp_path / "docs"
    allowed.mkdir()
    cfg = {"allowed_dirs": [str(allowed)], "imap_host": "", "imap_user": "", "imap_password": ""}
    store = MemoryStore(tmp_path / "memory.db")
    registry = ToolRegistry()
    register_system_tools(registry, store, cfg)
    register_email_tools(registry, cfg)
    return store, registry, allowed


def test_local_router_strips_wake_word_and_routes(tmp_path: Path) -> None:
    store, _registry, _allowed = _setup(tmp_path)
    try:
        assert route_locally("Hey Twixi, read my emails", store).tool_name == "list_unread_emails"
        assert route_locally("ok twixi what time is it", store).tool_name == "get_time"
        rem = route_locally("Hey Twixi remind me to call Sam", store)
        assert rem.tool_name == "add_reminder"
        assert "call Sam" in rem.args["text"]
        assert route_locally("show my reminders", store).tool_name == "list_reminders"
        assert route_locally("find report.pdf", store).tool_name == "search_files"
        assert route_locally("delete /tmp/foo.txt", store).tool_name == "delete_file"
    finally:
        store.close()


def test_confirm_required_blocks_until_approved(tmp_path: Path) -> None:
    async def _run() -> None:
        store, registry, allowed = _setup(tmp_path)
        target = allowed / "secret.txt"
        target.write_text("hello", encoding="utf-8")
        events: list[dict] = []

        async def on_event(ev: dict) -> None:
            events.append(ev)

        worker = JobWorker(store, registry, on_event, approval_timeout_s=5.0)
        try:
            job_id = await worker.submit(
                f"delete {target}",
                PlannedAction(tool_name="delete_file", args={"path": str(target)}, reason="Delete test file?"),
            )
            # Yield so worker reaches approval_required gate
            await asyncio.sleep(0.05)
            assert target.exists(), "File must NOT be deleted before approval"
            pending = store.list_pending_approvals()
            assert len(pending) == 1

            # Approve
            ok = await worker.resolve_approval(pending[0]["id"], approved=True)
            assert ok is True
            job = await worker.wait_for_job(job_id)
            assert job is not None and job["status"] == "done"
            assert not target.exists()
            assert any(e["event"] == "approval_required" for e in events)
        finally:
            store.close()

    asyncio.run(_run())


def test_confirm_required_denied_preserves_file(tmp_path: Path) -> None:
    async def _run() -> None:
        store, registry, allowed = _setup(tmp_path)
        target = allowed / "keep.txt"
        target.write_text("keep me", encoding="utf-8")

        async def on_event(_ev: dict) -> None:
            pass

        worker = JobWorker(store, registry, on_event, approval_timeout_s=5.0)
        try:
            job_id = await worker.submit(
                f"delete {target}",
                PlannedAction(tool_name="delete_file", args={"path": str(target)}, reason="Delete keep?"),
            )
            await asyncio.sleep(0.05)
            pending = store.list_pending_approvals()
            assert len(pending) == 1

            await worker.resolve_approval(pending[0]["id"], approved=False)
            job = await worker.wait_for_job(job_id)
            assert job is not None and job["status"] == "cancelled"
            assert target.exists()
        finally:
            store.close()

    asyncio.run(_run())
