"""Loopback-only HTTP bridge receiving active browser tab context for Twixi.

Listens strictly on 127.0.0.1 and authenticates every request with X-Twixi-Token.
Provides `capture_current_context` with fallback chain:
  1. Fresh browser tab context from the extension bridge
  2. Wayland clipboard via wl-paste (if installed and non-empty)
  3. GNOME Shell focused window title / wm_class
"""

from __future__ import annotations

import asyncio
import hmac
import json
import shutil
import subprocess
import time
from typing import Any, Awaitable, Callable

ExtensionCaller = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any] | None]]

_MAX_BODY_BYTES = 128 * 1024


def read_clipboard_sync() -> str:
    """Read Wayland clipboard via wl-paste if available; return empty string otherwise."""
    if not shutil.which("wl-paste"):
        return ""
    try:
        proc = subprocess.run(
            ["wl-paste", "--no-newline"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


class BridgeServer:
    """Minimal asyncio HTTP/1.1 server bound to 127.0.0.1 for browser tab context."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 17499,
        token: str = "",
        stale_s: float = 60.0,
    ):
        if host != "127.0.0.1":
            raise ValueError("BridgeServer must bind strictly to 127.0.0.1")
        self.host = host
        self.port = int(port)
        self.token = str(token)
        self.stale_s = float(stale_s)
        self._server: asyncio.AbstractServer | None = None
        self._latest_context: dict[str, Any] | None = None

    @property
    def bound_port(self) -> int:
        if not self._server or not self._server.sockets:
            return self.port
        return int(self._server.sockets[0].getsockname()[1])

    def update_context(self, payload: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
        ts = time.time() if now is None else float(now)
        ctx = {
            "url": str(payload.get("url", "")).strip()[:2048],
            "title": str(payload.get("title", "")).strip()[:512],
            "selection": str(payload.get("selection", "")).strip()[:2000],
            "excerpt": str(payload.get("excerpt", "")).strip()[:2000],
            "captured_at": ts,
            "source": "browser",
        }
        self._latest_context = ctx
        return ctx

    def latest_context(self, *, max_age_s: float | None = None) -> dict[str, Any] | None:
        if not self._latest_context:
            return None
        limit = self.stale_s if max_age_s is None else float(max_age_s)
        age = time.time() - float(self._latest_context.get("captured_at", 0.0))
        if limit <= 0 or age > limit:
            return None
        return dict(self._latest_context)

    async def start(self) -> None:
        if self._server is not None:
            return
        self._server = await asyncio.start_server(self._handle_client, self.host, self.port)

    async def stop(self) -> None:
        if self._server is None:
            return
        self._server.close()
        await self._server.wait_closed()
        self._server = None

    async def _send_response(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        reason: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        headers = [
            f"HTTP/1.1 {status} {reason}",
            "Content-Type: application/json",
            f"Content-Length: {len(body)}",
            "Access-Control-Allow-Origin: *",
            "Access-Control-Allow-Headers: Content-Type, X-Twixi-Token",
            "Access-Control-Allow-Methods: GET, POST, OPTIONS",
            "Connection: close",
            "",
            "",
        ]
        writer.write("\r\n".join(headers).encode("ascii") + body)
        await writer.drain()

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request_line = await asyncio.wait_for(reader.readline(), timeout=3.0)
            if not request_line:
                return
            parts = request_line.decode("ascii", errors="replace").strip().split()
            if len(parts) < 2:
                await self._send_response(writer, 400, "Bad Request", {"ok": False, "error": "bad_request"})
                return
            method, path = parts[0].upper(), parts[1].split("?", 1)[0]

            headers: dict[str, str] = {}
            while True:
                line = await asyncio.wait_for(reader.readline(), timeout=3.0)
                if not line or line in (b"\r\n", b"\n"):
                    break
                decoded = line.decode("latin-1", errors="replace").strip()
                if ":" in decoded:
                    k, v = decoded.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            if method == "OPTIONS":
                await self._send_response(writer, 204, "No Content")
                return

            supplied = headers.get("x-twixi-token", "")
            if not self.token or not hmac.compare_digest(supplied, self.token):
                await self._send_response(writer, 401, "Unauthorized", {"ok": False, "error": "unauthorized"})
                return

            content_len = int(headers.get("content-length", "0") or "0")
            if content_len < 0 or content_len > _MAX_BODY_BYTES:
                await self._send_response(writer, 413, "Payload Too Large", {"ok": False, "error": "too_large"})
                return
            body = await asyncio.wait_for(reader.readexactly(content_len), timeout=3.0) if content_len else b""

            if method == "GET" and path == "/health":
                await self._send_response(
                    writer,
                    200,
                    "OK",
                    {"ok": True, "has_context": self.latest_context() is not None},
                )
                return

            if method == "POST" and path == "/context":
                try:
                    data = json.loads(body.decode("utf-8"))
                    if not isinstance(data, dict):
                        raise ValueError("Expected JSON object")
                except (UnicodeDecodeError, ValueError):
                    await self._send_response(writer, 400, "Bad Request", {"ok": False, "error": "invalid_json"})
                    return
                self.update_context(data)
                await self._send_response(writer, 200, "OK", {"ok": True})
                return

            await self._send_response(writer, 404, "Not Found", {"ok": False, "error": "not_found"})
        except Exception:
            try:
                await self._send_response(writer, 400, "Bad Request", {"ok": False, "error": "bad_request"})
            except Exception:
                pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


async def capture_current_context(
    bridge: BridgeServer | None,
    extension_call: ExtensionCaller | None = None,
    *,
    clipboard_fn: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """Capture what the user is currently viewing using the bridge -> clipboard -> window chain."""
    if bridge is not None:
        browser_ctx = bridge.latest_context()
        if browser_ctx and (browser_ctx.get("url") or browser_ctx.get("title") or browser_ctx.get("selection")):
            return browser_ctx

    reader = clipboard_fn or read_clipboard_sync
    clip = (reader() or "").strip()
    if clip:
        is_url = clip.startswith("http://") or clip.startswith("https://")
        return {
            "url": clip if is_url else "",
            "title": "",
            "selection": "" if is_url else clip[:2000],
            "excerpt": "",
            "captured_at": time.time(),
            "source": "clipboard",
        }

    if extension_call is not None:
        resp = await extension_call("get_context", {})
        if resp and resp.get("ok"):
            focus = (resp.get("result") or {}).get("focused_window") or {}
            title = str(focus.get("title", "")).strip()
            wm_class = str(focus.get("wm_class", "")).strip()
            if title or wm_class:
                return {
                    "url": "",
                    "title": title,
                    "selection": "",
                    "excerpt": f"Active app: {wm_class}" if wm_class else "",
                    "captured_at": time.time(),
                    "source": "window",
                }

    return {}
