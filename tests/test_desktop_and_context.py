"""Tests for desktop/workspace isolation, context tools, routing, and proactive nudges."""

from __future__ import annotations

import asyncio
import datetime
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from twixi.agent.router import route_locally
from twixi.agent.tools.base import ToolRegistry
from twixi.agent.tools.context import register_context_tools
from twixi.agent.tools.desktop import register_desktop_tools
from twixi.agent.worker import JobWorker, PlannedAction
from twixi.config import DEFAULT_CONFIG
from twixi.daemon import TwixiDaemon
from twixi.memory.store import MemoryStore


def _setup(tmp_path: Path):
    allowed = tmp_path / "docs"
    allowed.mkdir()
    cfg = {
        **DEFAULT_CONFIG,
        "allowed_dirs": [str(allowed)],
        "memory_db_path": str(tmp_path / "memory.db"),
        "socket_path": str(tmp_path / "twixi.sock"),
        "desktop_notifications": False,
        "tts_enabled": False,
    }
    store = MemoryStore(cfg["memory_db_path"])
    registry = ToolRegistry()
    calls: list[tuple[str, dict]] = []

    async def fake_ext(action: str, params: dict) -> dict | None:
        calls.append((action, params))
        if action == "prepare_sandbox_launch":
            return {"ok": True, "result": {"twixi_workspace": 1, "user_workspace": 0, "token": params["token"]}}
        if action == "attach_sandbox_pid":
            return {"ok": True, "result": {"attached": True}}
        if action == "get_context":
            return {
                "ok": True,
                "result": {
                    "active_workspace": 0,
                    "total_workspaces": 2,
                    "twixi_workspace": 1,
                    "focused_window": {"title": "Twixi Chat", "wm_class": "Antigravity", "pid": 42},
                    "twixi_windows": [{"title": "notes.md", "wm_class": "gnome-text-editor", "workspace": 1}],
                },
            }
        if action == "switch_workspace":
            idx = 1 if params.get("target") == "twixi" else int(params.get("index", 1))
            return {"ok": True, "result": {"active_workspace": idx, "total_workspaces": 2}}
        if action == "bring_twixi_windows":
            return {"ok": True, "result": {"moved": 1, "active_workspace": 0}}
        if action == "close_twixi_windows":
            return {"ok": True, "result": {"closed": 1}}
        return {"ok": False, "result": {}}

    register_desktop_tools(registry, cfg, fake_ext)
    register_context_tools(registry, store, cfg, fake_ext)
    return store, registry, allowed, calls, cfg


def test_local_router_desktop_and_context_routes(tmp_path: Path) -> None:
    store, _registry, _allowed, _calls, _cfg = _setup(tmp_path)
    try:
        assert route_locally("Hey Twixi open firefox", store).tool_name == "launch_app"
        assert route_locally("open firefox", store).args["isolate"] is True

        peek = route_locally("switch to twixi workspace", store)
        assert peek.tool_name == "workspace_control"
        assert peek.args["action"] == "peek_twixi"

        bring = route_locally("bring that window here", store)
        assert bring.tool_name == "workspace_control"
        assert bring.args["action"] == "bring_here"

        sw = route_locally("switch to workspace 2", store)
        assert sw.tool_name == "workspace_control"
        assert sw.args == {"action": "switch", "target": "2"}

        assert route_locally("close twixi windows", store).tool_name == "close_twixi_windows"
        assert route_locally("turn up volume", store).args == {"action": "up"}
        assert route_locally("set volume to 45%", store).args == {"action": "set", "level": 45}
        assert route_locally("mute", store).args == {"action": "mute"}
        assert route_locally("pause music", store).args == {"action": "pause"}
        assert route_locally("next track", store).args == {"action": "next"}
        assert route_locally("take a window screenshot", store).args == {"mode": "window"}
        assert route_locally("what is my active window", store).tool_name == "get_active_context"
        assert route_locally("give me my daily briefing", store).tool_name == "daily_briefing"
    finally:
        store.close()


def test_launch_app_isolates_in_second_workspace(tmp_path: Path) -> None:
    async def _run() -> None:
        store, registry, _allowed, calls, _cfg = _setup(tmp_path)
        try:
            tool = registry.get("launch_app")
            assert tool is not None
            fake_proc = SimpleNamespace(pid=9876)
            with patch("twixi.agent.tools.desktop.find_desktop_entry", return_value=("firefox.desktop", "Firefox", ["firefox"])), \
                 patch("twixi.agent.tools.desktop.shutil.which", return_value="/usr/bin/gtk-launch"), \
                 patch("twixi.agent.tools.desktop.subprocess.Popen", return_value=fake_proc) as popen_mock:
                out = await tool.handler({"app_name": "firefox"})

            assert "Workspace 2" in out
            assert "without disturbing your current window" in out
            popen_mock.assert_called_once()
            assert [c[0] for c in calls] == ["prepare_sandbox_launch", "attach_sandbox_pid"]
            assert calls[1][1]["pid"] == 9876
        finally:
            store.close()

    asyncio.run(_run())


def test_edit_file_requires_approval_and_updates_allowlisted(tmp_path: Path) -> None:
    async def _run() -> None:
        store, registry, allowed, _calls, _cfg = _setup(tmp_path)
        target = allowed / "note.txt"
        target.write_text("hello world", encoding="utf-8")

        async def on_event(_ev: dict) -> None:
            pass

        worker = JobWorker(store, registry, on_event, approval_timeout_s=5.0)
        try:
            job_id = await worker.submit(
                "edit note.txt",
                PlannedAction(
                    tool_name="edit_file",
                    args={"path": str(target), "find_text": "world", "replace_text": "twixi"},
                    reason="Edit note.txt?",
                ),
            )
            await asyncio.sleep(0.05)
            assert target.read_text(encoding="utf-8") == "hello world"
            pending = store.list_pending_approvals()
            assert len(pending) == 1
            await worker.resolve_approval(pending[0]["id"], approved=True)
            job = await worker.wait_for_job(job_id)
            assert job is not None and job["status"] == "done"
            assert target.read_text(encoding="utf-8") == "hello twixi"
        finally:
            store.close()

    asyncio.run(_run())


def test_context_and_briefing_tools(tmp_path: Path) -> None:
    async def _run() -> None:
        store, registry, _allowed, _calls, _cfg = _setup(tmp_path)
        try:
            store.add_reminder("Review PRs", due_at="2026-12-12 16:00")
            store.add_episode("note", "Working on Twixi workspace isolation")

            ctx_out = await registry.get("get_active_context").handler({})
            assert "Active workspace: 1/2" in ctx_out
            assert "Antigravity" in ctx_out
            assert "Twixi workspace: Workspace 2 (1 window(s))" in ctx_out

            brief_out = await registry.get("daily_briefing").handler({})
            assert "Review PRs" in brief_out
            assert "1 background window(s) open" in brief_out
        finally:
            store.close()

    asyncio.run(_run())


def test_media_volume_screenshot_tools(tmp_path: Path) -> None:
    async def _run() -> None:
        store, registry, _allowed, _calls, _cfg = _setup(tmp_path)
        try:
            with patch("twixi.agent.tools.desktop.shutil.which", return_value="/usr/bin/wpctl"), \
                 patch("twixi.agent.tools.desktop._run_cmd_sync", return_value=(0, "Volume: 0.50", "")):
                vol_out = await registry.get("volume_control").handler({"action": "status"})
            assert "Volume: 0.50" in vol_out

            with patch("twixi.agent.tools.desktop.shutil.which", return_value="/usr/bin/playerctl"), \
                 patch("twixi.agent.tools.desktop._run_cmd_sync", return_value=(0, "", "")):
                med_out = await registry.get("media_control").handler({"action": "pause"})
            assert "Media: pause" in med_out

            with patch("twixi.agent.tools.desktop.shutil.which", side_effect=lambda x: "/usr/bin/gnome-screenshot" if x == "gnome-screenshot" else None), \
                 patch("twixi.agent.tools.desktop._run_cmd_sync", return_value=(0, "", "")):
                shot_out = await registry.get("take_screenshot").handler({"mode": "screen"})
            assert "Saved screenshot to" in shot_out
        finally:
            store.close()

    asyncio.run(_run())


def test_daemon_extension_bridge_and_proactive_nudges(tmp_path: Path) -> None:
    async def _run() -> None:
        cfg = {
            **DEFAULT_CONFIG,
            "allowed_dirs": [str(tmp_path)],
            "memory_db_path": str(tmp_path / "memory.db"),
            "socket_path": str(tmp_path / "twixi.sock"),
            "desktop_notifications": False,
            "tts_enabled": False,
            "proactive_nudges": False,
        }
        daemon = TwixiDaemon(cfg)
        await daemon.ipc.start()
        try:
            # Simulate GNOME extension connecting to socket and answering extension_request
            reader, writer = await asyncio.open_unix_connection(cfg["socket_path"])
            _greeting = await reader.readline()

            async def _fake_extension_loop():
                while True:
                    line = await reader.readline()
                    if not line:
                        break
                    ev = json.loads(line.decode("utf-8"))
                    if ev.get("event") == "extension_request":
                        reply = {
                            "cmd": "extension_response",
                            "req_id": ev["req_id"],
                            "ok": True,
                            "result": {"active_workspace": 0, "total_workspaces": 2},
                        }
                        writer.write((json.dumps(reply) + "\n").encode("utf-8"))
                        await writer.drain()
                        break

            ext_task = asyncio.create_task(_fake_extension_loop())
            resp = await daemon.request_extension("get_context", {}, timeout=2.0)
            await ext_task
            assert resp is not None and resp["ok"] is True
            assert resp["result"]["total_workspaces"] == 2

            # Proactive nudge triggers once for past due reminder
            past = (datetime.datetime.now() - datetime.timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M")
            daemon.store.add_reminder("Drink water", due_at=past)
            first = await daemon.check_proactive_nudges()
            second = await daemon.check_proactive_nudges()
            assert first == ["Drink water"]
            assert second == []

            writer.close()
            await writer.wait_closed()
        finally:
            await daemon.shutdown()

    asyncio.run(_run())
