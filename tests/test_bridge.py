"""Tests for Task 3: localhost BridgeServer, fallback context chain, and cross-browser manifests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx

from twixi.bridge import BridgeServer, capture_current_context

EXT_DIR = Path(__file__).resolve().parent.parent / "browser-extension" / "twixi-bridge"


def test_bridge_rejects_missing_or_wrong_token() -> None:
    async def _run() -> None:
        bridge = BridgeServer(host="127.0.0.1", port=0, token="secret-token-123", stale_s=60.0)
        await bridge.start()
        try:
            url = f"http://127.0.0.1:{bridge.bound_port}/context"
            async with httpx.AsyncClient() as client:
                r1 = await client.post(url, json={"url": "https://youtube.com/watch?v=abc", "title": "Cool Video"})
                assert r1.status_code == 401
                r2 = await client.post(
                    url,
                    headers={"X-Twixi-Token": "wrong"},
                    json={"url": "https://youtube.com/watch?v=abc", "title": "Cool Video"},
                )
                assert r2.status_code == 401
            assert bridge.latest_context() is None
        finally:
            await bridge.stop()

    asyncio.run(_run())


def test_bridge_accepts_valid_context_and_expires_when_stale() -> None:
    async def _run() -> None:
        bridge = BridgeServer(host="127.0.0.1", port=0, token="secret-token-123", stale_s=60.0)
        await bridge.start()
        try:
            base = f"http://127.0.0.1:{bridge.bound_port}"
            headers = {"X-Twixi-Token": "secret-token-123"}
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{base}/context",
                    headers=headers,
                    json={
                        "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                        "title": "Amazing Talk - YouTube",
                        "selection": "key insight",
                        "excerpt": "Short page excerpt",
                    },
                )
                assert resp.status_code == 200
                health = await client.get(f"{base}/health", headers=headers)
                assert health.status_code == 200
                assert health.json()["has_context"] is True

            ctx = bridge.latest_context()
            assert ctx is not None
            assert ctx["source"] == "browser"
            assert ctx["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
            assert ctx["title"] == "Amazing Talk - YouTube"
            assert bridge.latest_context(max_age_s=0) is None
        finally:
            await bridge.stop()

    asyncio.run(_run())


def test_capture_context_fallback_chain() -> None:
    async def _run() -> None:
        bridge = BridgeServer(host="127.0.0.1", port=0, token="tok", stale_s=60.0)
        bridge.update_context(
            {
                "url": "https://www.youtube.com/watch?v=live123",
                "title": "Live Video",
                "selection": "",
                "excerpt": "",
            }
        )

        async def ext_call(action: str, _params: dict) -> dict | None:
            if action == "get_context":
                return {
                    "ok": True,
                    "result": {"focused_window": {"wm_class": "firefox", "title": "Fallback Window"}},
                }
            return None

        # 1. Fresh browser context wins over clipboard and window
        ctx1 = await capture_current_context(bridge, ext_call, clipboard_fn=lambda: "https://clip.example")
        assert ctx1["source"] == "browser"
        assert ctx1["url"] == "https://www.youtube.com/watch?v=live123"

        # 2. Stale browser context falls back to clipboard
        bridge._latest_context["captured_at"] = 0.0  # type: ignore[index]
        ctx2 = await capture_current_context(bridge, ext_call, clipboard_fn=lambda: "https://clip.example/post")
        assert ctx2["source"] == "clipboard"
        assert ctx2["url"] == "https://clip.example/post"

        # 3. Empty clipboard falls back to GNOME focused window
        ctx3 = await capture_current_context(bridge, ext_call, clipboard_fn=lambda: "")
        assert ctx3["source"] == "window"
        assert ctx3["title"] == "Fallback Window"

    asyncio.run(_run())


def test_extension_manifests_valid_json_and_shared_files() -> None:
    for manifest_name in ("manifest.json", "manifest.firefox.json"):
        path = EXT_DIR / manifest_name
        assert path.exists(), f"Missing {path}"
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["manifest_version"] == 3
        assert "http://127.0.0.1/*" in data.get("host_permissions", [])
        assert (EXT_DIR / "background.js").exists()
        assert (EXT_DIR / "content.js").exists()
        assert (EXT_DIR / "options.html").exists()
        assert (EXT_DIR / "options.js").exists()
