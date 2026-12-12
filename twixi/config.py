"""Configuration management for Twixi.

Saves settings to ~/.config/twixi/config.json with mode 0600 because it may
contain API keys or email credentials.
"""

from __future__ import annotations

import fcntl
import json
import os
import secrets
from pathlib import Path
from typing import Any

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "twixi"
CONFIG_PATH = CONFIG_DIR / "config.json"

DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "twixi"
MEMORY_DB_PATH = DATA_DIR / "memory.db"
PORTAL_DB_PATH = DATA_DIR / "portal.db"


def default_socket_path() -> str:
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/twixi-{os.getuid()}"
    return os.path.join(runtime_dir, "twixi.sock")


DEFAULT_CONFIG: dict[str, Any] = {
    # Voice pipeline (reuses adityapokuri229/yap whisper_core.py conventions)
    "groq_api_key": "",
    "groq_enabled": True,
    "force_local": False,
    "model_path": os.path.expanduser("~/whisper.cpp/models/ggml-small.en.bin"),
    "threads": 4,
    "whisper_prompt": "",
    "use_llm": False,  # Always False for agent commands; skip dictation formatting
    "wake_word_enabled": True,
    "wake_word": "hey twixi",
    "vad_rms_threshold": 450,
    "vad_silence_ms": 900,
    "vad_max_utterance_s": 10.0,
    "wake_follow_up_s": 6.0,
    # Agent LLM
    "llm_provider": "groq",  # "groq" or "local_only"
    "llm_model": "openai/gpt-oss-20b",
    "persona": "friendly",  # "friendly", "concise", or "playful"
    # Notifications & TTS (jamiepine/voicebox)
    "desktop_notifications": False,
    "tts_enabled": True,
    "tts_engine": "voicebox",  # "voicebox" or "espeak-ng"
    "voicebox_url": "http://127.0.0.1:17493",
    "voicebox_profile": "",  # optional profile name or id; empty uses Voicebox default/binding
    "voicebox_personality": False,
    # Background worker safety
    "job_timeout_s": 120,
    "approval_timeout_s": 120,
    "allowed_dirs": [str(Path.home() / "Documents"), str(Path.home() / "Downloads")],
    "notes_dirs": [],  # empty = falls back to allowed_dirs for local RAG indexing
    # Optional IMAP/SMTP email (for Gmail use smtp_host="smtp.gmail.com", smtp_port=587, STARTTLS + app password)
    "email_require_approval": False,
    "email_default_provider": "smtp",
    "imap_host": "",
    "imap_port": 993,
    "imap_user": "",
    "imap_password": "",
    "imap_mailbox": "INBOX",
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_user": "",
    "smtp_password": "",
    "smtp_use_ssl": False,
    # Localhost browser context bridge
    "bridge_enabled": True,
    "bridge_port": 17499,
    "bridge_token": "",
    "bridge_stale_s": 60,
    # Optional Google OAuth client credentials (loaded from config.json or env)
    "google_client_id": "",
    "google_client_secret": "",
    # Web portal defaults (loopback-only)
    "portal_host": "127.0.0.1",
    "portal_port": 8420,
    # MemoryOS hierarchical storage defaults (arXiv:2506.06326)
    "memoryos_stm_size": 7,
    "memoryos_mtm_max_segments": 200,
    "memoryos_lpm_capacity": 100,
    "memoryos_heat_threshold": 5.0,
    "memoryos_theta": 0.6,
    "memoryos_mu": 1e7,
    # Workspace isolation & proactive companion
    "isolate_twixi_workspace": True,
    "twixi_workspace_index": -1,  # -1 = auto-select/create dedicated Twixi workspace
    "proactive_nudges": True,
    "proactive_check_interval_s": 60,
    # IPC
    "socket_path": default_socket_path(),
    "memory_db_path": str(MEMORY_DB_PATH),
}


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    """Load config merged with defaults and environment overrides."""
    cfg_path = Path(path) if path else CONFIG_PATH
    cfg = dict(DEFAULT_CONFIG)
    if cfg_path.exists():
        try:
            with cfg_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
        except (OSError, ValueError):
            pass

    # Always keep dictation LLM cleanup disabled for agent command transcription
    cfg["use_llm"] = False

    # Allow env var fallback for Groq API key unless explicitly disabled
    if cfg.get("groq_enabled", True) and not cfg.get("groq_api_key"):
        env_key = os.environ.get("GROQ_API_KEY", "").strip()
        if env_key:
            cfg["groq_api_key"] = env_key

    if not cfg.get("google_client_id"):
        cid = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
        if cid:
            cfg["google_client_id"] = cid
    if not cfg.get("google_client_secret"):
        csec = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
        if csec:
            cfg["google_client_secret"] = csec

    return cfg


def save_config(cfg: dict[str, Any], path: Path | str | None = None) -> Path:
    """Atomically write config JSON with 0600 permissions on POSIX under an advisory file lock."""
    cfg_path = Path(path) if path else CONFIG_PATH
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = cfg_path.with_suffix(".json.lock")
    tmp = cfg_path.with_suffix(".json.tmp")
    with lock_path.open("a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
            if os.name != "nt":
                os.chmod(tmp, 0o600)
            os.replace(tmp, cfg_path)
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    return cfg_path


def ensure_bridge_token(cfg: dict[str, Any], path: Path | str | None = None) -> str:
    """Return the configured bridge_token, generating and persisting one if missing."""
    token = str(cfg.get("bridge_token", "")).strip()
    if token:
        return token
    token = secrets.token_urlsafe(32)
    cfg["bridge_token"] = token
    # Only persist when explicitly directed or when operating on the real config
    if path is not None:
        save_config(cfg, path=path)
    elif CONFIG_PATH.exists() and cfg.get("socket_path", default_socket_path()) == default_socket_path():
        try:
            with CONFIG_PATH.open("r", encoding="utf-8") as f:
                disk_cfg = json.load(f)
            if isinstance(disk_cfg, dict):
                disk_cfg["bridge_token"] = token
                save_config(disk_cfg, path=CONFIG_PATH)
        except (OSError, ValueError):
            pass
    return token
