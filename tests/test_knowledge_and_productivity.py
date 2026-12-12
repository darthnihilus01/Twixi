"""Tests for local notes RAG, journal, email drafts/SMTP, git/gh/shell tools, and TTS mute."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from twixi.agent.router import route_locally
from twixi.agent.tools.base import ToolRegistry
from twixi.agent.tools.email import register_email_tools
from twixi.agent.tools.knowledge import register_knowledge_tools
from twixi.agent.tools.productivity import register_productivity_tools
from twixi.agent.worker import JobWorker, PlannedAction
from twixi.config import DEFAULT_CONFIG
from twixi.daemon import TwixiDaemon
from twixi.memory.store import MemoryStore


def _setup(tmp_path: Path):
    docs = tmp_path / "docs"
    docs.mkdir()
    drafts = tmp_path / "drafts"
    cfg = {
        **DEFAULT_CONFIG,
        "allowed_dirs": [str(docs)],
        "notes_dirs": [str(docs)],
        "drafts_dir": str(drafts),
        "memory_db_path": str(tmp_path / "memory.db"),
        "socket_path": str(tmp_path / "twixi.sock"),
        "smtp_host": "smtp.example.com",
        "smtp_port": 587,
        "smtp_user": "me@example.com",
        "smtp_password": "app-password",
        "email_require_approval": True,
    }
    store = MemoryStore(cfg["memory_db_path"])
    registry = ToolRegistry()
    ext_calls: list[tuple[str, dict]] = []

    async def fake_ext(action: str, params: dict):
        ext_calls.append((action, params))
        if action == "prepare_sandbox_launch":
            return {"ok": True, "result": {"twixi_workspace": 1, "user_workspace": 0, "token": params["token"]}}
        if action == "attach_sandbox_pid":
            return {"ok": True, "result": {"attached": True}}
        return {"ok": True, "result": {}}

    register_knowledge_tools(registry, store, cfg)
    register_email_tools(registry, cfg)
    register_productivity_tools(registry, cfg, fake_ext)
    return store, registry, docs, drafts, ext_calls, cfg


def test_local_router_knowledge_and_dev_routes(tmp_path: Path) -> None:
    store, _reg, _docs, _drafts, _calls, _cfg = _setup(tmp_path)
    try:
        assert route_locally("index my notes", store).tool_name == "index_notes"
        ask = route_locally("search my notes for kubernetes", store)
        assert ask.tool_name == "ask_notes"
        assert ask.args["query"] == "kubernetes"

        j = route_locally("what did i do yesterday", store)
        assert j.tool_name == "journal_summary"
        assert j.args["when"] == "yesterday"

        assert route_locally("check git status", store).tool_name == "git_status"
        gh = route_locally("show github prs", store)
        assert gh.tool_name == "github_status"
        assert gh.args["kind"] == "prs"

        cmd = route_locally("run command pytest -q", store)
        assert cmd.tool_name == "run_command_safe"
        assert cmd.args["command"] == "pytest -q"
        assert cmd.args["in_twixi_workspace"] is True
    finally:
        store.close()


def test_notes_rag_index_search_entity_and_journal(tmp_path: Path) -> None:
    async def _run() -> None:
        store, registry, docs, _drafts, _calls, _cfg = _setup(tmp_path)
        try:
            (docs / "architecture.md").write_text(
                "# Twixi Architecture\n\nTwixi isolates background apps onto Workspace 2 using GNOME Shell.\n",
                encoding="utf-8",
            )
            idx_out = await registry.get("index_notes").handler({})
            assert "Indexed 1 updated/new file(s)" in idx_out

            # Second run skips unchanged file
            idx_out_2 = await registry.get("index_notes").handler({})
            assert "Indexed 0 updated/new file(s)" in idx_out_2

            ans = await registry.get("ask_notes").handler({"query": "Workspace"})
            assert "Twixi Architecture" in ans
            assert "architecture.md" in ans

            ent = await registry.get("track_entity").handler(
                {"kind": "person", "name": "Alex", "note": "Prefers async updates"}
            )
            assert "Saved person note for Alex" in ent
            assert "Alex" in store.get_profile("person:alex")

            store.create_job("what time is it", tool_name="get_time")
            journal = await registry.get("journal_summary").handler({"when": "today"})
            assert "Journal for" in journal
            assert "Alex: Prefers async updates" in journal
        finally:
            store.close()

    asyncio.run(_run())


def test_email_draft_and_approval_gated_smtp_send(tmp_path: Path) -> None:
    async def _run() -> None:
        store, registry, _docs, drafts, _calls, _cfg = _setup(tmp_path)
        async def on_event(_ev: dict) -> None:
            pass

        worker = JobWorker(store, registry, on_event, approval_timeout_s=5.0)
        try:
            draft_out = await registry.get("draft_email").handler(
                {"to": "sam@example.com", "subject": "Status", "body": "All green!"}
            )
            assert "Saved email draft" in draft_out
            assert len(list(drafts.glob("draft-*.txt"))) == 1

            smtp_mock = MagicMock()
            with patch("twixi.agent.tools.email.smtplib.SMTP", return_value=smtp_mock) as smtp_cls:
                job_id = await worker.submit(
                    "send email to sam",
                    PlannedAction(
                        tool_name="send_email",
                        args={"to": "sam@example.com", "subject": "Status", "body": "All green!"},
                        reason="Send email to sam@example.com?",
                    ),
                )
                await asyncio.sleep(0.05)
                assert smtp_cls.call_count == 0
                pending = store.list_pending_approvals()
                assert len(pending) == 1
                await worker.resolve_approval(pending[0]["id"], approved=True)
                job = await worker.wait_for_job(job_id)
                assert job is not None and job["status"] == "done"
                smtp_cls.assert_called_once()
                smtp_mock.__enter__().send_message.assert_called_once()
        finally:
            store.close()

    asyncio.run(_run())


def test_git_github_and_run_command_safe(tmp_path: Path) -> None:
    async def _run() -> None:
        store, registry, docs, _drafts, ext_calls, _cfg = _setup(tmp_path)
        async def on_event(_ev: dict) -> None:
            pass

        worker = JobWorker(store, registry, on_event, approval_timeout_s=5.0)
        try:
            with patch("twixi.agent.tools.productivity.shutil.which", return_value="/usr/bin/git"), \
                 patch("twixi.agent.tools.productivity._run_sync", return_value=(0, "## main", "")):
                git_out = await registry.get("git_status").handler({"repo": str(docs)})
            assert "## main" in git_out

            # Outside allowlist is refused
            bad_git = await registry.get("git_status").handler({"repo": "/etc"})
            assert "Refused" in bad_git

            with patch("twixi.agent.tools.productivity.shutil.which", return_value="/usr/bin/gh"), \
                 patch("twixi.agent.tools.productivity._run_sync", return_value=(0, "#12 Add workspace isolation", "")):
                gh_out = await registry.get("github_status").handler({"kind": "prs"})
            assert "#12 Add workspace isolation" in gh_out

            # Approved isolated terminal run
            fake_proc = SimpleNamespace(pid=5432)
            with patch("twixi.agent.tools.productivity.shutil.which", side_effect=lambda x: "/usr/bin/ptyxis" if x == "ptyxis" else None), \
                 patch("twixi.agent.tools.productivity.subprocess.Popen", return_value=fake_proc):
                job_id = await worker.submit(
                    "run command ls",
                    PlannedAction(
                        tool_name="run_command_safe",
                        args={"command": "ls", "in_twixi_workspace": True},
                        reason="Run ls?",
                    ),
                )
                await asyncio.sleep(0.05)
                pending = store.list_pending_approvals()
                await worker.resolve_approval(pending[0]["id"], approved=True)
                job = await worker.wait_for_job(job_id)
                assert job is not None and job["status"] == "done"
                assert "Workspace 2" in job["summary"]
                assert [c[0] for c in ext_calls] == ["prepare_sandbox_launch", "attach_sandbox_pid"]
        finally:
            store.close()

    asyncio.run(_run())


def test_daemon_tts_mute_toggle(tmp_path: Path) -> None:
    async def _run() -> None:
        cfg = {
            **DEFAULT_CONFIG,
            "allowed_dirs": [str(tmp_path)],
            "memory_db_path": str(tmp_path / "memory.db"),
            "socket_path": str(tmp_path / "twixi.sock"),
            "tts_enabled": True,
            "proactive_nudges": False,
        }
        daemon = TwixiDaemon(cfg)
        try:
            assert daemon._tts_muted is False
            resp = await daemon._handle_ipc_command({"cmd": "toggle_tts"})
            assert resp == {"ok": True, "tts_muted": True}
            with patch("twixi.tts.speak_async") as speak_mock:
                daemon._speak("hello")
                speak_mock.assert_not_called()

            resp2 = await daemon._handle_ipc_command({"cmd": "set_tts_muted", "muted": False})
            assert resp2 == {"ok": True, "tts_muted": False}
            with patch("twixi.tts.speak_async") as speak_mock:
                daemon._speak("hello")
                speak_mock.assert_called_once()
        finally:
            await daemon.shutdown()

    asyncio.run(_run())
