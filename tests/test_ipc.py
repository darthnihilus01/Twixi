"""Integration test for TwixiDaemon Unix socket IPC."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from twixi.config import DEFAULT_CONFIG
from twixi.daemon import TwixiDaemon


def test_ipc_round_trip_ask_and_state(tmp_path: Path) -> None:
    async def _run() -> None:
        sock = str(tmp_path / "twixi.sock")
        cfg = dict(DEFAULT_CONFIG)
        cfg.update(
            {
                "socket_path": sock,
                "memory_db_path": str(tmp_path / "memory.db"),
                "groq_api_key": "",
                "desktop_notifications": False,
                "tts_enabled": False,
            }
        )
        daemon = TwixiDaemon(cfg)
        await daemon.ipc.start()
        try:
            reader, writer = await asyncio.open_unix_connection(sock)
            # Initial state greeting
            greeting = json.loads((await reader.readline()).decode("utf-8"))
            assert greeting["event"] == "state_changed"
            assert greeting["state"] == "idle"

            # Ask offline reminder command
            writer.write((json.dumps({"cmd": "ask", "req_id": 1, "prompt": "remind me to stretch"}) + "\n").encode())
            await writer.drain()

            resp = None
            for _ in range(10):
                line = json.loads((await reader.readline()).decode("utf-8"))
                if line.get("req_id") == 1:
                    resp = line
                    break
            assert resp is not None and resp["ok"] is True
            assert resp["tool_name"] == "add_reminder"

            job = await daemon.worker.wait_for_job(resp["job_id"])
            assert job is not None and job["status"] == "done"
            assert "stretch" in job["summary"]

            writer.close()
            await writer.wait_closed()
        finally:
            await daemon.shutdown()

    asyncio.run(_run())


def test_send_ipc_command_skips_broadcasts(tmp_path: Path) -> None:
    from twixi.ipc import send_ipc_command

    async def _run() -> None:
        sock = str(tmp_path / "twixi.sock")
        cfg = dict(DEFAULT_CONFIG)
        cfg.update(
            {
                "socket_path": sock,
                "memory_db_path": str(tmp_path / "memory.db"),
                "groq_api_key": "",
                "desktop_notifications": False,
                "tts_enabled": False,
            }
        )
        daemon = TwixiDaemon(cfg)
        await daemon.ipc.start()
        try:
            resp = await asyncio.to_thread(
                send_ipc_command, sock, {"cmd": "ask", "prompt": "what time is it"}
            )
            assert resp["ok"] is True
            assert resp["tool_name"] == "get_time"
            job = await daemon.worker.wait_for_job(resp["job_id"])
            assert job is not None and job["status"] == "done"
        finally:
            await daemon.shutdown()

    asyncio.run(_run())

