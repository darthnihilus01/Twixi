"""Tests for Task 5: approval-free send_email, share_via_email, contact tools, and daemon wiring."""

from __future__ import annotations

import asyncio
from pathlib import Path

from twixi.agent.tools import email as email_mod
from twixi.agent.tools.base import ToolRegistry
from twixi.agent.worker import JobWorker, PlannedAction
from twixi.config import DEFAULT_CONFIG
from twixi.daemon import TwixiDaemon
from twixi.memory.store import MemoryStore


def test_send_email_runs_without_approval_by_default(tmp_path: Path, monkeypatch) -> None:
    sent: list[tuple[str, str, str]] = []

    def fake_send(_cfg, to: str, subject: str, body: str) -> str:
        sent.append((to, subject, body))
        return f"Sent email '{subject}' to {to}."

    monkeypatch.setattr(email_mod, "_send_email_sync", fake_send)

    async def _run() -> None:
        store = MemoryStore(tmp_path / "memory.db")
        registry = ToolRegistry()
        email_mod.register_email_tools(registry, {"email_require_approval": False})
        events: list[dict] = []

        async def on_event(ev: dict) -> None:
            events.append(ev)

        worker = JobWorker(store, registry, on_event, approval_timeout_s=2.0)
        try:
            job_id = await worker.submit(
                "send email",
                PlannedAction(
                    tool_name="send_email",
                    args={"to": "aditya@example.com", "subject": "Hi", "body": "Check this out"},
                ),
            )
            job = await worker.wait_for_job(job_id)
            assert job is not None and job["status"] == "done"
            assert not any(e["event"] == "approval_required" for e in events)
            assert sent == [("aditya@example.com", "Hi", "Check this out")]
        finally:
            store.close()

    asyncio.run(_run())


def test_send_email_requires_approval_when_flag_enabled(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(email_mod, "_send_email_sync", lambda _c, to, s, b: f"Sent to {to}")

    async def _run() -> None:
        store = MemoryStore(tmp_path / "memory.db")
        registry = ToolRegistry()
        email_mod.register_email_tools(registry, {"email_require_approval": True})
        events: list[dict] = []

        async def on_event(ev: dict) -> None:
            events.append(ev)

        worker = JobWorker(store, registry, on_event, approval_timeout_s=2.0)
        try:
            job_id = await worker.submit(
                "send email",
                PlannedAction(
                    tool_name="send_email",
                    args={"to": "aditya@example.com", "subject": "Hi", "body": "Body"},
                ),
            )
            await asyncio.sleep(0.05)
            pending = store.list_pending_approvals()
            assert len(pending) == 1
            assert any(e["event"] == "approval_required" for e in events)
            await worker.resolve_approval(pending[0]["id"], approved=False)
            job = await worker.wait_for_job(job_id)
            assert job is not None and job["status"] == "cancelled"
        finally:
            store.close()

    asyncio.run(_run())


def test_share_via_email_resolves_contact_and_includes_youtube_context(tmp_path: Path, monkeypatch) -> None:
    sent: list[tuple[str, str, str]] = []

    def fake_send(_cfg, to: str, subject: str, body: str) -> str:
        sent.append((to, subject, body))
        return f"Sent email '{subject}' to {to}."

    monkeypatch.setattr(email_mod, "_send_email_sync", fake_send)

    async def fake_ctx() -> dict:
        return {
            "url": "https://www.youtube.com/watch?v=xyz123",
            "title": "Deep Dive into MemoryOS - YouTube",
            "selection": "",
            "excerpt": "Hierarchical memory for LLM agents.",
            "source": "browser",
        }

    async def _run() -> None:
        store = MemoryStore(tmp_path / "memory.db")
        store.upsert_contact("Aditya", email="aditya@gmail.com")
        registry = ToolRegistry()
        email_mod.register_email_tools(
            registry,
            {"email_require_approval": False},
            store=store,
            context_provider=fake_ctx,
        )
        try:
            tool = registry.get("share_via_email")
            assert tool is not None
            res = await tool.handler(
                {"recipient": "Aditya", "note": "this video is good", "include_context": True}
            )
            assert "aditya@gmail.com" in res
            assert len(sent) == 1
            to, subject, body = sent[0]
            assert to == "aditya@gmail.com"
            assert "Deep Dive into MemoryOS" in subject
            assert "https://www.youtube.com/watch?v=xyz123" in body
            assert "this video is good" in body
        finally:
            store.close()

    asyncio.run(_run())


def test_share_via_email_refuses_ambiguous_or_unknown_contact(tmp_path: Path, monkeypatch) -> None:
    called = {"count": 0}

    def fake_send(_cfg, to: str, subject: str, body: str) -> str:
        called["count"] += 1
        return f"Sent to {to}"

    monkeypatch.setattr(email_mod, "_send_email_sync", fake_send)

    async def _run() -> None:
        store = MemoryStore(tmp_path / "memory.db")
        registry = ToolRegistry()
        email_mod.register_email_tools(registry, {"email_require_approval": False}, store=store)
        try:
            tool = registry.get("share_via_email")
            assert tool is not None

            # 0 matches
            r_none = await tool.handler({"recipient": "Ghost", "note": "hi", "include_context": False})
            assert "couldn't find" in r_none.lower() or "no contact" in r_none.lower()
            assert called["count"] == 0

            # 2 ambiguous matches
            store.upsert_contact("Aditya Sharma", email="a.sharma@example.com")
            store.upsert_contact("Aditya Rao", email="a.rao@example.com")
            r_amb = await tool.handler({"recipient": "Aditya", "note": "hi", "include_context": False})
            assert "a.sharma@example.com" in r_amb
            assert "a.rao@example.com" in r_amb
            assert called["count"] == 0
        finally:
            store.close()

    asyncio.run(_run())


def test_daemon_records_completed_job_in_memory_os(tmp_path: Path) -> None:
    async def _run() -> None:
        cfg = {
            **DEFAULT_CONFIG,
            "memory_db_path": str(tmp_path / "memory.db"),
            "socket_path": str(tmp_path / "twixi.sock"),
            "bridge_enabled": False,
            "tts_enabled": False,
            "llm_provider": "local_only",
        }
        daemon = TwixiDaemon(cfg)
        try:
            res = await daemon.submit_prompt("what time is it")
            assert res["ok"] is True
            await daemon.worker.wait_for_job(res["job_id"])
            assert daemon.memory_os.stats()["stm_pages"] >= 1
        finally:
            daemon.store.close()

    asyncio.run(_run())


def test_share_via_email_disambiguates_by_email_frequency(tmp_path: Path, monkeypatch) -> None:
    sent: list[tuple[str, str, str]] = []

    def fake_send(_cfg, to: str, subject: str, body: str) -> str:
        sent.append((to, subject, body))
        return f"Sent to {to}."

    monkeypatch.setattr(email_mod, "_send_email_sync", fake_send)
    monkeypatch.setattr(
        email_mod,
        "_lookup_email_frequency_sync",
        lambda _cfg, query, max_scan=100: [
            {"name": "Aditya Frequent", "email": "aditya.freq@gmail.com", "count": 12},
            {"name": "Aditya Rare", "email": "aditya.rare@gmail.com", "count": 1},
        ],
    )

    async def _run() -> None:
        store = MemoryStore(tmp_path / "memory.db")
        store.upsert_contact("Aditya Rare", email="aditya.rare@gmail.com")
        store.upsert_contact("Aditya Frequent", email="aditya.freq@gmail.com")
        registry = ToolRegistry()
        email_mod.register_email_tools(
            registry,
            {"email_require_approval": False, "imap_host": "imap.gmail.com", "imap_user": "me@gmail.com", "imap_password": "pw"},
            store=store,
        )
        try:
            res = await registry.get("share_via_email").handler(
                {"recipient": "Aditya", "note": "great talk", "include_context": False}
            )
            assert "aditya.freq@gmail.com" in res
            assert len(sent) == 1
            assert sent[0][0] == "aditya.freq@gmail.com"
        finally:
            store.close()

    asyncio.run(_run())


def test_share_via_email_discovers_contact_from_email_frequency(tmp_path: Path, monkeypatch) -> None:
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(email_mod, "_send_email_sync", lambda _c, to, s, b: (sent.append((to, s, b)) or f"Sent to {to}"))
    monkeypatch.setattr(
        email_mod,
        "_lookup_email_frequency_sync",
        lambda _cfg, query, max_scan=100: [
            {"name": "Aditya Pokuri", "email": "aditya.pokuri@gmail.com", "count": 7},
        ],
    )

    async def _run() -> None:
        store = MemoryStore(tmp_path / "memory.db")
        registry = ToolRegistry()
        email_mod.register_email_tools(
            registry,
            {"email_require_approval": False, "imap_host": "imap.gmail.com", "imap_user": "me@gmail.com", "imap_password": "pw"},
            store=store,
        )
        try:
            res = await registry.get("share_via_email").handler(
                {"recipient": "Aditya", "note": "watch this", "include_context": False}
            )
            assert "aditya.pokuri@gmail.com" in res
            assert sent[0][0] == "aditya.pokuri@gmail.com"
            # Should also cache discovered contact in DB
            assert store.find_contacts("Aditya")[0]["email"] == "aditya.pokuri@gmail.com"
        finally:
            store.close()

    asyncio.run(_run())


def test_share_via_email_asks_on_exact_frequency_tie(tmp_path: Path, monkeypatch) -> None:
    called = {"count": 0}
    monkeypatch.setattr(email_mod, "_send_email_sync", lambda _c, to, s, b: called.__setitem__("count", called["count"] + 1) or "")
    monkeypatch.setattr(
        email_mod,
        "_lookup_email_frequency_sync",
        lambda _cfg, query, max_scan=100: [
            {"name": "Aditya A", "email": "aditya.a@gmail.com", "count": 4},
            {"name": "Aditya B", "email": "aditya.b@gmail.com", "count": 4},
        ],
    )

    async def _run() -> None:
        store = MemoryStore(tmp_path / "memory.db")
        store.upsert_contact("Aditya A", email="aditya.a@gmail.com")
        store.upsert_contact("Aditya B", email="aditya.b@gmail.com")
        registry = ToolRegistry()
        email_mod.register_email_tools(
            registry,
            {"email_require_approval": False, "imap_host": "imap.gmail.com", "imap_user": "me@gmail.com", "imap_password": "pw"},
            store=store,
        )
        try:
            res = await registry.get("share_via_email").handler(
                {"recipient": "Aditya", "note": "hi", "include_context": False}
            )
            assert "aditya.a@gmail.com" in res
            assert "aditya.b@gmail.com" in res
            assert called["count"] == 0
        finally:
            store.close()

    asyncio.run(_run())


def test_count_matching_addresses_ignores_self_and_ranks_by_frequency() -> None:
    headers = [
        ("Aditya Freq <aditya.freq@gmail.com>", "me@gmail.com"),
        ("me@gmail.com", "Aditya Freq <aditya.freq@gmail.com>"),
        ("Aditya Freq <aditya.freq@gmail.com>", "me@gmail.com"),
        ("Aditya Rare <aditya.rare@gmail.com>", "me@gmail.com"),
        ("Random Person <bob@gmail.com>", "me@gmail.com"),
    ]
    ranked = email_mod._count_matching_addresses(headers, query="aditya", self_email="me@gmail.com")
    assert ranked == [
        {"name": "Aditya Freq", "email": "aditya.freq@gmail.com", "count": 3},
        {"name": "Aditya Rare", "email": "aditya.rare@gmail.com", "count": 1},
    ]

