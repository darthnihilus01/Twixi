"""Newline-delimited JSON IPC over a Unix domain socket.

Used by the GNOME Shell extension and the CLI (`twixi status`, `twixi ask`,
`twixi approve`) to communicate with the Twixi daemon.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any, Awaitable, Callable

CommandHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class IPCServer:
    """Async Unix socket server that supports request/response and event broadcasts."""

    def __init__(self, socket_path: str, on_command: CommandHandler):
        self.socket_path = socket_path
        self.on_command = on_command
        self._server: asyncio.AbstractServer | None = None
        self._clients: set[asyncio.StreamWriter] = set()
        self._last_state: dict[str, Any] = {"event": "state_changed", "state": "idle", "message": ""}

    async def start(self) -> None:
        sock = Path(self.socket_path)
        sock.parent.mkdir(parents=True, exist_ok=True)
        if sock.exists():
            sock.unlink()
        self._server = await asyncio.start_unix_server(
            self._handle_client, path=self.socket_path
        )
        os.chmod(self.socket_path, 0o600)

    async def stop(self) -> None:
        for writer in list(self._clients):
            writer.close()
        self._clients.clear()
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        try:
            os.unlink(self.socket_path)
        except OSError:
            pass

    async def broadcast(self, event: dict[str, Any]) -> None:
        if event.get("event") == "state_changed":
            self._last_state = event
        payload = (json.dumps(event) + "\n").encode("utf-8")
        dead: list[asyncio.StreamWriter] = []
        for writer in list(self._clients):
            try:
                writer.write(payload)
                await writer.drain()
            except (ConnectionError, OSError):
                dead.append(writer)
        for writer in dead:
            self._clients.discard(writer)
            try:
                writer.close()
            except Exception:
                pass

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self._clients.add(writer)
        try:
            # Send initial state so a freshly connected GNOME extension syncs immediately
            writer.write((json.dumps(self._last_state) + "\n").encode("utf-8"))
            await writer.drain()

            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line.decode("utf-8"))
                except ValueError:
                    resp = {"ok": False, "error": "invalid_json"}
                else:
                    if not isinstance(msg, dict):
                        resp = {"ok": False, "error": "expected_object"}
                    else:
                        try:
                            resp = await self.on_command(msg)
                        except Exception as exc:
                            resp = {"ok": False, "error": str(exc)}
                if isinstance(msg, dict) and "req_id" in msg:
                    resp["req_id"] = msg["req_id"]
                writer.write((json.dumps(resp) + "\n").encode("utf-8"))
                await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            self._clients.discard(writer)
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


def send_ipc_command(socket_path: str, payload: dict[str, Any], timeout: float = 5.0) -> dict[str, Any]:
    """Synchronous helper used by the CLI to send one command and read its matching response."""
    import socket
    import uuid

    req_id = payload.get("req_id") or uuid.uuid4().hex[:8]
    req = dict(payload)
    req["req_id"] = req_id

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(socket_path)
        f = s.makefile("rwb")
        # Consume initial state_changed greeting
        _ = f.readline()
        f.write((json.dumps(req) + "\n").encode("utf-8"))
        f.flush()
        while True:
            line = f.readline()
            if not line:
                raise RuntimeError("No response from Twixi daemon")
            msg = json.loads(line.decode("utf-8"))
            if msg.get("req_id") == req_id:
                return msg

