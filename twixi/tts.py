"""TTS integration for Twixi using jamiepine/voicebox (local REST API).

Voicebox exposes `POST /speak` (default http://127.0.0.1:17493) which generates
speech in a cloned/preset voice profile and plays it locally.
"""

from __future__ import annotations

import shutil
import subprocess
import threading
from typing import Any

import httpx

DEFAULT_VOICEBOX_URL = "http://127.0.0.1:17493"


def voicebox_speak_sync(
    text: str,
    *,
    base_url: str = DEFAULT_VOICEBOX_URL,
    profile: str = "",
    personality: bool = False,
    client_id: str = "twixi",
    timeout: float = 15.0,
) -> bool:
    """Send text to Voicebox `POST /speak`. Returns True on HTTP 2xx, False otherwise."""
    clean = text.strip()
    if not clean:
        return False

    url = base_url.rstrip("/") + "/speak"
    payload: dict[str, Any] = {"text": clean[:1000]}
    if profile.strip():
        payload["profile"] = profile.strip()
    if personality:
        payload["personality"] = True

    try:
        resp = httpx.post(
            url,
            json=payload,
            headers={"X-Voicebox-Client-Id": client_id},
            timeout=timeout,
        )
        return 200 <= resp.status_code < 300
    except httpx.HTTPError:
        return False


def voicebox_list_profiles(base_url: str = DEFAULT_VOICEBOX_URL, timeout: float = 4.0) -> list[dict[str, Any]]:
    """Return Voicebox profiles from `GET /profiles`, or empty list if unreachable."""
    url = base_url.rstrip("/") + "/profiles"
    try:
        resp = httpx.get(url, timeout=timeout)
        if 200 <= resp.status_code < 300:
            data = resp.json()
            return data if isinstance(data, list) else data.get("profiles", [])
    except (httpx.HTTPError, ValueError):
        pass
    return []


def speak_async(text: str, cfg: dict[str, Any]) -> None:
    """Non-blocking TTS dispatch respecting `tts_engine` in config."""
    if not cfg.get("tts_enabled", False):
        return
    clean = text.strip()
    if not clean:
        return

    engine = str(cfg.get("tts_engine", "voicebox")).strip().lower()
    if engine == "voicebox":
        base_url = str(cfg.get("voicebox_url", DEFAULT_VOICEBOX_URL)).strip() or DEFAULT_VOICEBOX_URL
        profile = str(cfg.get("voicebox_profile", "")).strip()
        personality = bool(cfg.get("voicebox_personality", False))

        def _run() -> None:
            ok = voicebox_speak_sync(
                clean,
                base_url=base_url,
                profile=profile,
                personality=personality,
            )
            if not ok:
                print(f"[twixi] Voicebox unreachable at {base_url}; start Voicebox to hear replies", flush=True)

        threading.Thread(target=_run, daemon=True).start()
        return

    if engine == "espeak-ng" and shutil.which("espeak-ng"):
        subprocess.Popen(
            ["espeak-ng", clean[:240]],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
