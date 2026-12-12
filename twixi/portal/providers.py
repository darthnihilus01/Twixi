"""Uniform provider registry, secret-redacted account serialization, and safe probes for Twixi Portal."""

from __future__ import annotations

import asyncio
import imaplib
import json
import shutil
import smtplib
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from twixi.config import ensure_bridge_token, load_config, save_config
from twixi.portal.security import mask_secret, validate_service_url
from twixi.portal.storage import PortalStore
from twixi.tts import voicebox_list_profiles


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    name: str
    category: str
    auth_type: str
    summary: str
    permissions: list[str]
    fields: list[dict[str, Any]]
    syncs_local_config: bool = False
    is_preview: bool = False
    supports_live_test: bool = True
    badge: str = ""
    default_scopes: list[str] = field(default_factory=list)


PROVIDERS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        id="gmail_email",
        name="Gmail / Email (IMAP & SMTP)",
        category="Communication",
        auth_type="imap_smtp",
        summary="Read unread inbox headers and send emails or shared links in the background.",
        permissions=[
            "Read unread message headers (IMAP BODY.PEEK)",
            "Send composed emails and shared links via SMTP",
            "Discover frequent contacts from message headers",
        ],
        fields=[
            {"name": "imap_host", "label": "IMAP host", "type": "text", "placeholder": "imap.gmail.com", "default": "imap.gmail.com"},
            {"name": "imap_port", "label": "IMAP port", "type": "number", "placeholder": "993", "default": 993},
            {"name": "imap_user", "label": "Email address", "type": "email", "placeholder": "you@gmail.com", "required": True},
            {"name": "imap_password", "label": "App password", "type": "password", "placeholder": "16-char Google app password", "secret": True},
            {"name": "smtp_host", "label": "SMTP host", "type": "text", "placeholder": "smtp.gmail.com", "default": "smtp.gmail.com"},
            {"name": "smtp_port", "label": "SMTP port", "type": "number", "placeholder": "587", "default": 587},
        ],
        syncs_local_config=True,
        default_scopes=["imap.readonly", "smtp.send"],
    ),
    ProviderSpec(
        id="groq",
        name="Groq AI",
        category="Model Engine",
        auth_type="api_key",
        summary="Fast cloud tool-calling and Whisper speech transcription for Twixi.",
        permissions=[
            "Transcribe voice commands with whisper-large-v3-turbo",
            "Route complex multi-step intents with tool-calling",
        ],
        fields=[
            {"name": "api_key", "label": "Groq API key", "type": "password", "placeholder": "gsk_...", "secret": True},
            {"name": "llm_model", "label": "Preferred model", "type": "text", "placeholder": "openai/gpt-oss-20b", "default": "openai/gpt-oss-20b"},
        ],
        syncs_local_config=True,
        default_scopes=["models:read", "inference"],
    ),
    ProviderSpec(
        id="browser_bridge",
        name="Browser Context Bridge",
        category="Desktop Bridge",
        auth_type="local_service",
        summary="Connects your Chrome, Brave, or Firefox tab context directly to Twixi on 127.0.0.1.",
        permissions=[
            "Read active tab URL, title, and text selection on demand",
            "Authenticate extension pushes via X-Twixi-Token",
        ],
        fields=[
            {"name": "bridge_port", "label": "Loopback port", "type": "number", "placeholder": "17499", "default": 17499},
            {"name": "browser_name", "label": "Browser label", "type": "text", "placeholder": "Firefox / Chrome", "default": "Browser Extension"},
        ],
        syncs_local_config=True,
        default_scopes=["active_tab.read"],
    ),
    ProviderSpec(
        id="voicebox",
        name="Voicebox TTS",
        category="Voice Output",
        auth_type="local_service",
        summary="Local neural voice synthesis server running on your Fedora machine.",
        permissions=[
            "List installed Voicebox voice profiles",
            "Speak short Twixi replies locally",
        ],
        fields=[
            {"name": "voicebox_url", "label": "Voicebox URL", "type": "url", "placeholder": "http://127.0.0.1:17493", "default": "http://127.0.0.1:17493", "required": True},
            {"name": "voicebox_profile", "label": "Voice profile (optional)", "type": "text", "placeholder": "default"},
        ],
        syncs_local_config=True,
        default_scopes=["tts.local"],
    ),
    ProviderSpec(
        id="github_cli",
        name="GitHub CLI (gh)",
        category="Developer",
        auth_type="cli_session",
        summary="Uses your authenticated local gh CLI session to inspect PRs, issues, and CI runs.",
        permissions=[
            "Read pull requests, issues, and workflow status via gh",
            "Never accesses or stores your raw GitHub token",
        ],
        fields=[
            {"name": "github_handle", "label": "GitHub handle (optional)", "type": "text", "placeholder": "@your-handle"},
        ],
        syncs_local_config=False,
        default_scopes=["repo.read", "actions.read"],
    ),
    ProviderSpec(
        id="gnome_extension",
        name="GNOME Shell Companion",
        category="Desktop Bridge",
        auth_type="local_ipc",
        summary="Renders Twixi's corner clay mascot, approval buttons, and focused window context on Wayland.",
        permissions=[
            "Display state orb and speech replies on GNOME 46-50",
            "Route Approve / Deny actions over Unix domain socket",
        ],
        fields=[
            {"name": "workspace_label", "label": "Desktop label", "type": "text", "placeholder": "Fedora GNOME Wayland", "default": "Fedora GNOME Wayland"},
        ],
        syncs_local_config=False,
        default_scopes=["ipc.socket", "window.context"],
    ),
    ProviderSpec(
        id="google_workspace",
        name="Google (Gmail, Calendar & Tasks)",
        category="Productivity",
        auth_type="oauth",
        summary="Sign in with Google OAuth to connect Gmail, Google Calendar events, and Google Tasks.",
        permissions=[
            "View your Google email address and profile",
            "Read unread emails and send emails via Gmail",
            "Read and manage Google Calendar events and Google Tasks",
        ],
        fields=[
            {"name": "account_email", "label": "Google account email", "type": "email", "placeholder": "you@gmail.com", "required": True},
            {"name": "workspace_org", "label": "Workspace or personal label", "type": "text", "placeholder": "Personal Google"},
        ],
        syncs_local_config=False,
        default_scopes=[
            "openid",
            "https://www.googleapis.com/auth/userinfo.email",
            "https://www.googleapis.com/auth/userinfo.profile",
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/gmail.send",
            "https://www.googleapis.com/auth/calendar.events",
            "https://www.googleapis.com/auth/tasks",
        ],
    ),
    ProviderSpec(
        id="whatsapp",
        name="WhatsApp",
        category="Messaging",
        auth_type="preview",
        summary="Save your WhatsApp contact handle and bridge configuration for upcoming messaging support.",
        permissions=[
            "Store WhatsApp sender label locally in your portal vault",
            "Agent send-message execution is currently in Channel Preview",
        ],
        fields=[
            {"name": "phone_number", "label": "WhatsApp number", "type": "text", "placeholder": "+1 555 0140", "required": True},
            {"name": "webhook_token", "label": "Bridge / Webhook token (optional)", "type": "password", "placeholder": "Optional token", "secret": True},
        ],
        syncs_local_config=False,
        is_preview=True,
        badge="Channel Preview",
        default_scopes=["messaging.preview"],
    ),
    ProviderSpec(
        id="telegram",
        name="Telegram",
        category="Messaging",
        auth_type="preview",
        summary="Attach a Telegram handle or bot token ahead of Twixi's multi-channel messaging release.",
        permissions=[
            "Store Telegram handle or bot token redacted in portal.db",
            "Agent send-message execution is currently in Channel Preview",
        ],
        fields=[
            {"name": "telegram_handle", "label": "Telegram @username", "type": "text", "placeholder": "@your_handle", "required": True},
            {"name": "bot_token", "label": "Bot token (optional)", "type": "password", "placeholder": "123456:ABC...", "secret": True},
        ],
        syncs_local_config=False,
        is_preview=True,
        badge="Channel Preview",
        default_scopes=["bot.preview"],
    ),
)

PROVIDER_MAP: dict[str, ProviderSpec] = {p.id: p for p in PROVIDERS}


async def query_daemon_state(socket_path: str, timeout: float = 1.0) -> dict[str, Any]:
    """Query TwixiDaemon over Unix domain socket without blocking the FastAPI event loop."""
    if not socket_path or not Path(socket_path).exists():
        return {"online": False, "reason": "socket_missing"}
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(socket_path),
            timeout=timeout,
        )
        try:
            # First line is the initial state_changed broadcast
            await asyncio.wait_for(reader.readline(), timeout=timeout)
            req = {"cmd": "get_state", "req_id": "portal"}
            writer.write((json.dumps(req) + "\n").encode("utf-8"))
            await writer.drain()
            for _ in range(8):
                line = await asyncio.wait_for(reader.readline(), timeout=timeout)
                if not line:
                    break
                msg = json.loads(line.decode("utf-8"))
                if msg.get("req_id") == "portal":
                    msg["online"] = True
                    return msg
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
    except Exception as exc:
        return {"online": False, "reason": type(exc).__name__}
    return {"online": False, "reason": "no_reply"}


def _check_gh_status_sync() -> tuple[str, str]:
    if not shutil.which("gh"):
        return "unconfigured", "GitHub CLI (`gh`) is not installed on PATH."
    try:
        proc = subprocess.run(
            ["gh", "auth", "status"],
            capture_output=True,
            text=True,
            timeout=3.0,
        )
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        first_line = next((ln.strip() for ln in combined.splitlines() if ln.strip()), "")
        if proc.returncode == 0:
            return "ok", first_line or "Authenticated with GitHub CLI."
        return "disconnected", first_line or "Not logged into `gh auth login`."
    except Exception as exc:
        return "error", f"Failed to probe `gh`: {type(exc).__name__}"


def _test_email_sync(
    *,
    imap_host: str,
    imap_port: int,
    imap_user: str,
    imap_password: str,
    smtp_host: str,
    smtp_port: int,
    smtp_user: str,
    smtp_password: str,
) -> tuple[str, str]:
    if not imap_host or not imap_user or not imap_password:
        return "unconfigured", "Missing IMAP host, email address, or app password."
    t0 = time.monotonic()
    try:
        conn = imaplib.IMAP4_SSL(imap_host, int(imap_port), timeout=5.0)
        try:
            conn.login(imap_user, imap_password)
            conn.select("INBOX", readonly=True)
        finally:
            try:
                conn.logout()
            except Exception:
                pass
    except imaplib.IMAP4.error:
        return "auth_failed", "IMAP authentication failed. Verify your email and app password."
    except Exception as exc:
        return "network_unreachable", f"IMAP connection failed ({type(exc).__name__})."

    s_host = smtp_host.strip()
    s_user = smtp_user.strip() or imap_user
    s_pass = smtp_password.strip() or imap_password
    if s_host:
        try:
            if int(smtp_port) == 465:
                with smtplib.SMTP_SSL(s_host, int(smtp_port), timeout=5.0) as smtp:
                    smtp.login(s_user, s_pass)
            else:
                with smtplib.SMTP(s_host, int(smtp_port), timeout=5.0) as smtp:
                    smtp.starttls()
                    smtp.login(s_user, s_pass)
        except smtplib.SMTPAuthenticationError:
            return "auth_failed", "IMAP succeeded, but SMTP login failed."
        except Exception as exc:
            return "network_unreachable", f"IMAP succeeded, but SMTP failed ({type(exc).__name__})."

    ms = int((time.monotonic() - t0) * 1000)
    return "ok", f"IMAP and SMTP verified in {ms} ms."


class AccountLinkingService:
    """Coordinates portal linked accounts, local owner config sync, and non-leaky probes."""

    def __init__(self, store: PortalStore, config_path: Path | None = None):
        self.store = store
        self.config_path = config_path

    def _load_owner_cfg(self) -> dict[str, Any]:
        return load_config(path=self.config_path)

    def _serialize_provider(
        self,
        spec: ProviderSpec,
        *,
        user: dict[str, Any],
        stored: dict[str, Any] | None,
        cfg: dict[str, Any],
        daemon_state: dict[str, Any],
        gh_status: tuple[str, str] | None = None,
    ) -> dict[str, Any]:
        is_owner = bool(user.get("is_owner"))
        status = "available"
        configured = False
        source = "none"
        account_label = ""
        secret_hint = ""
        metadata: dict[str, Any] = {}
        scopes = list(spec.default_scopes)
        test_status = ""
        test_detail = ""
        last_tested_at = None
        updated_at = None

        if stored is not None:
            status = stored["status"]
            account_label = stored["account_label"]
            secret_hint = stored["secret_hint"]
            metadata = dict(stored["metadata"])
            scopes = stored["scopes"] or list(spec.default_scopes)
            test_status = stored["last_test_status"]
            test_detail = stored["last_test_detail"]
            last_tested_at = stored["last_tested_at"]
            updated_at = stored["updated_at"]
            configured = status == "connected" or (spec.is_preview and bool(account_label))
            source = "portal"

        # Local owner fallback/sync visibility when not explicitly disconnected in portal
        explicitly_disconnected = stored is not None and stored["status"] == "disconnected"
        if is_owner and not explicitly_disconnected:
            if spec.id == "gmail_email":
                imap_user = str(cfg.get("imap_user", "")).strip()
                imap_host = str(cfg.get("imap_host", "")).strip()
                imap_pass = str(cfg.get("imap_password", "")).strip()
                if imap_user and imap_host and imap_pass:
                    configured = True
                    status = "connected"
                    if source == "none":
                        source = "local_config"
                    account_label = account_label or imap_user
                    secret_hint = secret_hint or mask_secret(imap_pass)
                    metadata = {
                        "imap_host": imap_host,
                        "imap_port": int(cfg.get("imap_port", 993)),
                        "imap_user": imap_user,
                        "smtp_host": str(cfg.get("smtp_host", "")).strip() or "smtp.gmail.com",
                        "smtp_port": int(cfg.get("smtp_port", 587)),
                    }
            elif spec.id == "groq":
                api_key = str(cfg.get("groq_api_key", "")).strip()
                if cfg.get("groq_enabled", True) and api_key:
                    configured = True
                    status = "connected"
                    if source == "none":
                        source = "local_config"
                    account_label = account_label or f"Groq ({cfg.get('llm_model', 'openai/gpt-oss-20b')})"
                    secret_hint = secret_hint or mask_secret(api_key)
                    metadata = {"llm_model": str(cfg.get("llm_model", "openai/gpt-oss-20b"))}
            elif spec.id == "browser_bridge":
                token = str(cfg.get("bridge_token", "")).strip()
                if cfg.get("bridge_enabled", True) and (token or daemon_state.get("bridge_bound_port")):
                    configured = True
                    status = "connected"
                    if source == "none":
                        source = "local_config"
                    port = daemon_state.get("bridge_bound_port") or int(cfg.get("bridge_port", 17499))
                    account_label = account_label or f"Loopback Bridge :{port}"
                    secret_hint = mask_secret(token) if token else "auto"
                    metadata = {
                        "bridge_port": int(port),
                        "browser_name": metadata.get("browser_name", "Browser Extension"),
                        "has_active_tab": bool(daemon_state.get("bridge_has_context", False)),
                    }
            elif spec.id == "voicebox":
                v_url = str(cfg.get("voicebox_url", "")).strip()
                if v_url:
                    configured = True
                    status = "connected"
                    if source == "none":
                        source = "local_config"
                    account_label = account_label or v_url
                    metadata = {
                        "voicebox_url": v_url,
                        "voicebox_profile": str(cfg.get("voicebox_profile", "")),
                    }
            elif spec.id == "github_cli" and gh_status is not None:
                gh_code, gh_msg = gh_status
                if gh_code == "ok":
                    configured = True
                    status = "connected"
                    if source == "none":
                        source = "local_cli"
                    account_label = account_label or "gh CLI authenticated"
                    test_status = test_status or "ok"
                    test_detail = test_detail or gh_msg
            elif spec.id == "gnome_extension":
                clients = int(daemon_state.get("ipc_clients", 0) or 0)
                if daemon_state.get("online") and clients > 0:
                    configured = True
                    status = "connected"
                    if source == "none":
                        source = "local_ipc"
                    account_label = account_label or f"GNOME Shell ({clients} client)"

        if spec.is_preview and stored is not None and stored["status"] == "connected":
            status = "connected"

        return {
            "provider": spec.id,
            "name": spec.name,
            "category": spec.category,
            "auth_type": spec.auth_type,
            "summary": spec.summary,
            "permissions": spec.permissions,
            "fields": spec.fields,
            "syncs_local_config": spec.syncs_local_config,
            "is_preview": spec.is_preview,
            "supports_live_test": spec.supports_live_test,
            "badge": spec.badge,
            "status": status,
            "configured": configured,
            "source": source,
            "account_label": account_label,
            "secret_hint": secret_hint,
            "metadata": metadata,
            "scopes": scopes,
            "test_status": test_status,
            "test_detail": test_detail,
            "last_tested_at": last_tested_at,
            "updated_at": updated_at,
            "oauth_configured": bool(
                spec.id == "google_workspace"
                and str(cfg.get("google_client_id", "")).strip()
                and str(cfg.get("google_client_secret", "")).strip()
            ),
        }

    async def list_accounts(
        self,
        user: dict[str, Any],
        *,
        daemon_state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        cfg = await asyncio.to_thread(self._load_owner_cfg)
        if daemon_state is None:
            daemon_state = await query_daemon_state(str(cfg.get("socket_path", "")))
        stored_map = await asyncio.to_thread(self.store.list_linked_accounts, user["id"])
        gh_status = await asyncio.to_thread(_check_gh_status_sync) if user.get("is_owner") else None

        items = [
            self._serialize_provider(
                spec,
                user=user,
                stored=stored_map.get(spec.id),
                cfg=cfg,
                daemon_state=daemon_state,
                gh_status=gh_status,
            )
            for spec in PROVIDERS
        ]
        connected = [a for a in items if a["configured"]]
        available = [a for a in items if not a["configured"]]
        return {
            "connected": connected,
            "available": available,
            "all": items,
        }

    async def link_account(
        self,
        user: dict[str, Any],
        provider: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        spec = PROVIDER_MAP.get(provider)
        if spec is None:
            raise KeyError("unknown_provider")

        cfg = await asyncio.to_thread(self._load_owner_cfg)
        existing = await asyncio.to_thread(self.store.get_linked_account, user["id"], provider)
        is_owner = bool(user.get("is_owner"))

        secret_blob: str | None = None
        secret_hint: str | None = None
        account_label = ""
        metadata: dict[str, Any] = {}

        if provider == "gmail_email":
            imap_host = str(payload.get("imap_host") or "imap.gmail.com").strip()
            imap_port = int(payload.get("imap_port") or 993)
            imap_user = str(payload.get("imap_user") or "").strip()
            smtp_host = str(payload.get("smtp_host") or "smtp.gmail.com").strip()
            smtp_port = int(payload.get("smtp_port") or 587)
            raw_pass = str(payload.get("imap_password") or "").strip()
            if not imap_user or "@" not in imap_user:
                raise ValueError("Enter a valid email address.")
            existing_pass = ""
            if existing and existing.get("secret_blob"):
                existing_pass = str(existing["secret_blob"])
            elif is_owner:
                existing_pass = str(cfg.get("imap_password", "")).strip()
            final_pass = raw_pass or existing_pass
            if not final_pass:
                raise ValueError("App password is required when connecting Email for the first time.")
            if raw_pass:
                secret_blob = raw_pass
                secret_hint = mask_secret(raw_pass)
            elif not existing and existing_pass:
                secret_blob = existing_pass
                secret_hint = mask_secret(existing_pass)
            account_label = imap_user
            metadata = {
                "imap_host": imap_host,
                "imap_port": imap_port,
                "imap_user": imap_user,
                "smtp_host": smtp_host,
                "smtp_port": smtp_port,
            }
            if is_owner:
                cfg["imap_host"] = imap_host
                cfg["imap_port"] = imap_port
                cfg["imap_user"] = imap_user
                cfg["imap_password"] = final_pass
                cfg["smtp_host"] = smtp_host
                cfg["smtp_port"] = smtp_port
                cfg["smtp_user"] = imap_user
                cfg["smtp_password"] = final_pass
                await asyncio.to_thread(save_config, cfg, self.config_path)

        elif provider == "groq":
            raw_key = str(payload.get("api_key") or "").strip()
            model = str(payload.get("llm_model") or "openai/gpt-oss-20b").strip()
            existing_key = ""
            if existing and existing.get("secret_blob"):
                existing_key = str(existing["secret_blob"])
            elif is_owner:
                existing_key = str(cfg.get("groq_api_key", "")).strip()
            final_key = raw_key or existing_key
            if not final_key:
                raise ValueError("Groq API key is required.")
            if raw_key:
                secret_blob = raw_key
                secret_hint = mask_secret(raw_key)
            elif not existing and existing_key:
                secret_blob = existing_key
                secret_hint = mask_secret(existing_key)
            account_label = f"Groq ({model})"
            metadata = {"llm_model": model}
            if is_owner:
                cfg["groq_enabled"] = True
                cfg["groq_api_key"] = final_key
                cfg["llm_model"] = model
                await asyncio.to_thread(save_config, cfg, self.config_path)

        elif provider == "browser_bridge":
            port = int(payload.get("bridge_port") or cfg.get("bridge_port", 17499))
            if port < 1024 or port > 65535:
                raise ValueError("Bridge port must be between 1024 and 65535.")
            browser_name = str(payload.get("browser_name") or "Browser Extension").strip()
            account_label = f"Loopback Bridge :{port}"
            metadata = {"bridge_port": port, "browser_name": browser_name}
            if is_owner:
                cfg["bridge_enabled"] = True
                cfg["bridge_port"] = port
                token = await asyncio.to_thread(ensure_bridge_token, cfg, self.config_path)
                await asyncio.to_thread(save_config, cfg, self.config_path)
                secret_hint = mask_secret(token)

        elif provider == "voicebox":
            raw_url = str(payload.get("voicebox_url") or "http://127.0.0.1:17493").strip()
            ok, val = validate_service_url(raw_url, allow_private_loopback=True)
            if not ok:
                raise ValueError(val)
            profile = str(payload.get("voicebox_profile") or "").strip()
            account_label = val
            metadata = {"voicebox_url": val, "voicebox_profile": profile}
            if is_owner:
                cfg["voicebox_url"] = val
                cfg["voicebox_profile"] = profile
                cfg["tts_enabled"] = True
                await asyncio.to_thread(save_config, cfg, self.config_path)

        elif provider == "github_cli":
            handle = str(payload.get("github_handle") or "gh CLI session").strip()
            account_label = handle
            metadata = {"github_handle": handle}

        elif provider == "gnome_extension":
            ws_label = str(payload.get("workspace_label") or "Fedora GNOME Wayland").strip()
            account_label = ws_label
            metadata = {"workspace_label": ws_label}

        elif provider == "google_workspace":
            email_addr = str(payload.get("account_email") or "").strip()
            if not email_addr or "@" not in email_addr:
                raise ValueError("Enter a valid Google account email.")
            org = str(payload.get("workspace_org") or "Personal Google").strip()
            account_label = email_addr
            metadata = {"account_email": email_addr, "workspace_org": org}

        elif provider == "whatsapp":
            phone = str(payload.get("phone_number") or "").strip()
            if not phone:
                raise ValueError("Enter a WhatsApp phone number.")
            token = str(payload.get("webhook_token") or "").strip()
            if token:
                secret_blob = token
                secret_hint = mask_secret(token)
            account_label = phone
            metadata = {"phone_number": phone}

        elif provider == "telegram":
            handle = str(payload.get("telegram_handle") or "").strip()
            if not handle:
                raise ValueError("Enter a Telegram username.")
            if not handle.startswith("@"):
                handle = f"@{handle}"
            token = str(payload.get("bot_token") or "").strip()
            if token:
                secret_blob = token
                secret_hint = mask_secret(token)
            account_label = handle
            metadata = {"telegram_handle": handle}

        await asyncio.to_thread(
            self.store.upsert_linked_account,
            user["id"],
            provider,
            account_label=account_label,
            auth_type=spec.auth_type,
            status="connected",
            secret_blob=secret_blob,
            secret_hint=secret_hint,
            metadata=metadata,
            scopes=spec.default_scopes,
        )
        await asyncio.to_thread(
            self.store.record_event,
            user["id"],
            "account_linked",
            "ok",
            provider=provider,
            detail=f"Connected {account_label}",
        )
        listing = await self.list_accounts(user)
        updated = next((item for item in listing["all"] if item["provider"] == provider), None)
        assert updated is not None
        return updated

    async def revoke_google_tokens(self, user_id: int) -> None:
        stored = await asyncio.to_thread(self.store.get_linked_account, user_id, "google_workspace")
        raw_blob = str((stored or {}).get("secret_blob") or "").strip()
        if not raw_blob:
            return
        try:
            tokens = json.loads(raw_blob)
        except ValueError:
            return
        token = str(tokens.get("refresh_token") or tokens.get("access_token") or "").strip()
        if not token:
            return
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                await client.post("https://oauth2.googleapis.com/revoke", data={"token": token})
        except Exception:
            pass

    async def unlink_account(self, user: dict[str, Any], provider: str) -> None:
        spec = PROVIDER_MAP.get(provider)
        if spec is None:
            raise KeyError("unknown_provider")

        if provider == "google_workspace":
            await self.revoke_google_tokens(user["id"])

        is_owner = bool(user.get("is_owner"))
        if is_owner:
            cfg = await asyncio.to_thread(self._load_owner_cfg)
            if provider == "gmail_email":
                cfg["imap_host"] = ""
                cfg["imap_user"] = ""
                cfg["imap_password"] = ""
                cfg["smtp_host"] = ""
                cfg["smtp_user"] = ""
                cfg["smtp_password"] = ""
                await asyncio.to_thread(save_config, cfg, self.config_path)
            elif provider == "groq":
                cfg["groq_enabled"] = False
                cfg["groq_api_key"] = ""
                await asyncio.to_thread(save_config, cfg, self.config_path)
            elif provider == "browser_bridge":
                cfg["bridge_enabled"] = False
                await asyncio.to_thread(save_config, cfg, self.config_path)
            elif provider == "voicebox":
                cfg["voicebox_url"] = ""
                cfg["voicebox_profile"] = ""
                await asyncio.to_thread(save_config, cfg, self.config_path)

        await asyncio.to_thread(
            self.store.upsert_linked_account,
            user["id"],
            provider,
            account_label="",
            auth_type=spec.auth_type,
            status="disconnected",
            secret_blob="",
            secret_hint="",
            metadata={},
            scopes=[],
        )
        await asyncio.to_thread(
            self.store.record_event,
            user["id"],
            "account_unlinked",
            "ok",
            provider=provider,
            detail=f"Disconnected {spec.name}",
        )

    async def test_account(self, user: dict[str, Any], provider: str) -> dict[str, Any]:
        spec = PROVIDER_MAP.get(provider)
        if spec is None:
            raise KeyError("unknown_provider")

        cfg = await asyncio.to_thread(self._load_owner_cfg)
        stored = await asyncio.to_thread(self.store.get_linked_account, user["id"], provider)
        is_owner = bool(user.get("is_owner"))
        t_status = "unconfigured"
        t_detail = "Not configured yet."

        if provider == "groq":
            api_key = ""
            if stored and stored.get("secret_blob"):
                api_key = str(stored["secret_blob"])
            elif is_owner and cfg.get("groq_enabled", True):
                api_key = str(cfg.get("groq_api_key", "")).strip()
            if not api_key:
                t_status, t_detail = "unconfigured", "No Groq API key saved."
            else:
                t0 = time.monotonic()
                try:
                    async with httpx.AsyncClient(timeout=5.0) as client:
                        resp = await client.get(
                            "https://api.groq.com/openai/v1/models",
                            headers={"Authorization": f"Bearer {api_key}"},
                        )
                    ms = int((time.monotonic() - t0) * 1000)
                    if resp.status_code == 200:
                        count = len((resp.json() or {}).get("data", []))
                        t_status, t_detail = "ok", f"Groq verified ({count} models) in {ms} ms."
                    elif resp.status_code in (401, 403):
                        t_status, t_detail = "auth_failed", "Groq rejected the API key (401)."
                    else:
                        t_status, t_detail = "error", f"Groq returned HTTP {resp.status_code}."
                except Exception as exc:
                    t_status, t_detail = "network_unreachable", f"Could not reach Groq ({type(exc).__name__})."

        elif provider == "gmail_email":
            meta = (stored or {}).get("metadata") or {}
            imap_host = str(meta.get("imap_host") or (cfg.get("imap_host", "") if is_owner else "")).strip()
            imap_port = int(meta.get("imap_port") or (cfg.get("imap_port", 993) if is_owner else 993))
            imap_user = str(meta.get("imap_user") or (cfg.get("imap_user", "") if is_owner else "")).strip()
            imap_pass = str((stored or {}).get("secret_blob") or (cfg.get("imap_password", "") if is_owner else "")).strip()
            smtp_host = str(meta.get("smtp_host") or (cfg.get("smtp_host", "") if is_owner else "")).strip()
            smtp_port = int(meta.get("smtp_port") or (cfg.get("smtp_port", 587) if is_owner else 587))
            t_status, t_detail = await asyncio.to_thread(
                _test_email_sync,
                imap_host=imap_host,
                imap_port=imap_port,
                imap_user=imap_user,
                imap_password=imap_pass,
                smtp_host=smtp_host,
                smtp_port=smtp_port,
                smtp_user=imap_user,
                smtp_password=imap_pass,
            )

        elif provider == "browser_bridge":
            port = int(((stored or {}).get("metadata") or {}).get("bridge_port") or cfg.get("bridge_port", 17499))
            token = str(cfg.get("bridge_token", "")).strip() if is_owner else ""
            if not token:
                t_status, t_detail = "unconfigured", "Bridge token not generated yet."
            else:
                try:
                    async with httpx.AsyncClient(timeout=1.5) as client:
                        resp = await client.get(
                            f"http://127.0.0.1:{port}/health",
                            headers={"X-Twixi-Token": token},
                        )
                    if resp.status_code == 200:
                        t_status, t_detail = "ok", f"Bridge responding on 127.0.0.1:{port}."
                    else:
                        t_status, t_detail = "error", f"Bridge returned HTTP {resp.status_code}."
                except Exception:
                    t_status, t_detail = "daemon_offline", f"Bridge on 127.0.0.1:{port} is offline. Start `python3 -m twixi daemon`."

        elif provider == "voicebox":
            url = str(((stored or {}).get("metadata") or {}).get("voicebox_url") or (cfg.get("voicebox_url", "") if is_owner else "")).strip()
            ok_url, clean_or_err = validate_service_url(url, allow_private_loopback=True)
            if not ok_url:
                t_status, t_detail = "unconfigured", clean_or_err
            else:
                profiles = await asyncio.to_thread(voicebox_list_profiles, clean_or_err, 1.5)
                if profiles:
                    t_status, t_detail = "ok", f"Voicebox reachable ({len(profiles)} voice profiles)."
                else:
                    t_status, t_detail = "network_unreachable", f"No Voicebox server responded at {clean_or_err}."

        elif provider == "github_cli":
            t_status, t_detail = await asyncio.to_thread(_check_gh_status_sync)

        elif provider == "gnome_extension":
            dstate = await query_daemon_state(str(cfg.get("socket_path", "")))
            if not dstate.get("online"):
                t_status, t_detail = "daemon_offline", "Twixi daemon is not running on IPC socket."
            elif int(dstate.get("ipc_clients", 0) or 0) > 0:
                t_status, t_detail = "ok", "GNOME Shell companion is connected to Twixi IPC."
            else:
                t_status, t_detail = "disconnected", "Daemon is running, but no GNOME Shell client is connected."

        elif provider == "google_workspace":
            if not stored or stored.get("status") != "connected":
                t_status, t_detail = "unconfigured", "Google account is not linked yet."
            else:
                t_status, t_detail = await self._test_google_oauth(user["id"], stored, cfg)

        elif provider in {"whatsapp", "telegram"}:
            if stored and stored.get("status") == "connected":
                if spec.is_preview:
                    t_status, t_detail = "preview", f"{spec.name} credentials saved for Channel Preview."
                else:
                    t_status, t_detail = "ok", f"{spec.name} profile linked ({stored.get('account_label', '')})."
            else:
                t_status, t_detail = "unconfigured", f"{spec.name} is not linked yet."

        if stored is not None:
            await asyncio.to_thread(
                self.store.update_account_test_result,
                user["id"],
                provider,
                test_status=t_status,
                test_detail=t_detail,
            )
        await asyncio.to_thread(
            self.store.record_event,
            user["id"],
            "account_tested",
            t_status,
            provider=provider,
            detail=t_detail,
        )
        return {"provider": provider, "test_status": t_status, "test_detail": t_detail}

    async def _test_google_oauth(
        self, user_id: int, stored: dict[str, Any], cfg: dict[str, Any]
    ) -> tuple[str, str]:
        raw_blob = str(stored.get("secret_blob") or "").strip()
        if not raw_blob:
            return "ok", f"Google profile saved ({stored.get('account_label', '')}); authorize with Google OAuth to test Gmail, Calendar, and Tasks."
        try:
            tokens = json.loads(raw_blob)
        except ValueError:
            return "error", "Stored Google token payload could not be parsed."

        access_token = str(tokens.get("access_token", "")).strip()
        refresh_token = str(tokens.get("refresh_token", "")).strip()
        expires_at = float(tokens.get("expires_at", 0) or 0)

        if (not access_token or time.time() >= expires_at - 30) and refresh_token:
            client_id = str(cfg.get("google_client_id", "")).strip()
            client_secret = str(cfg.get("google_client_secret", "")).strip()
            if client_id and client_secret:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    ref_resp = await client.post(
                        "https://oauth2.googleapis.com/token",
                        data={
                            "client_id": client_id,
                            "client_secret": client_secret,
                            "refresh_token": refresh_token,
                            "grant_type": "refresh_token",
                        },
                    )
                if ref_resp.status_code == 200:
                    rj = ref_resp.json()
                    access_token = str(rj.get("access_token", "")).strip()
                    tokens["access_token"] = access_token
                    tokens["expires_at"] = time.time() + float(rj.get("expires_in", 3600))
                    await asyncio.to_thread(
                        self.store.upsert_linked_account,
                        user_id,
                        "google_workspace",
                        account_label=stored.get("account_label", ""),
                        auth_type="oauth",
                        status="connected",
                        secret_blob=json.dumps(tokens),
                        secret_hint=mask_secret(refresh_token or access_token),
                        metadata=stored.get("metadata") or {},
                        scopes=stored.get("scopes") or PROVIDER_MAP["google_workspace"].default_scopes,
                    )

        if not access_token:
            return "auth_failed", "No active Google access token; click Reconnect Google."

        headers = {"Authorization": f"Bearer {access_token}"}
        async with httpx.AsyncClient(timeout=8.0) as client:
            gmail_r, cal_r, tasks_r = await asyncio.gather(
                client.get("https://gmail.googleapis.com/gmail/v1/users/me/profile", headers=headers),
                client.get("https://www.googleapis.com/calendar/v3/users/me/calendarList?maxResults=5", headers=headers),
                client.get("https://tasks.googleapis.com/tasks/v1/users/@me/lists?maxResults=5", headers=headers),
            )
        if gmail_r.status_code == 401:
            return "auth_failed", "Google OAuth token expired or revoked. Click Reconnect Google."
        parts = []
        if gmail_r.status_code == 200:
            parts.append(f"Gmail ({gmail_r.json().get('emailAddress', 'ok')})")
        else:
            parts.append(f"Gmail HTTP {gmail_r.status_code}")
        if cal_r.status_code == 200:
            parts.append(f"{len(cal_r.json().get('items', []))} calendars")
        else:
            parts.append(f"Calendar HTTP {cal_r.status_code}")
        if tasks_r.status_code == 200:
            parts.append(f"{len(tasks_r.json().get('items', []))} task lists")
        else:
            parts.append(f"Tasks HTTP {tasks_r.status_code}")
        ok_all = gmail_r.status_code == 200 and cal_r.status_code == 200 and tasks_r.status_code == 200
        return ("ok" if ok_all else "error"), "Verified " + ", ".join(parts) + "."

    def is_google_oauth_configured(self) -> bool:
        cfg = self._load_owner_cfg()
        return bool(
            str(cfg.get("google_client_id", "")).strip()
            and str(cfg.get("google_client_secret", "")).strip()
        )

    async def build_google_oauth_url(self, redirect_uri: str, state: str) -> str:
        from urllib.parse import urlencode

        cfg = await asyncio.to_thread(self._load_owner_cfg)
        client_id = str(cfg.get("google_client_id", "")).strip()
        client_secret = str(cfg.get("google_client_secret", "")).strip()
        if not client_id or not client_secret:
            raise ValueError("Google OAuth client credentials are not configured.")
        scopes = " ".join(PROVIDER_MAP["google_workspace"].default_scopes)
        params = urlencode(
            {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": scopes,
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
                "state": state,
            }
        )
        return f"https://accounts.google.com/o/oauth2/v2/auth?{params}"

    async def exchange_google_oauth_code(self, *, code: str, redirect_uri: str) -> dict[str, Any]:
        cfg = await asyncio.to_thread(self._load_owner_cfg)
        client_id = str(cfg.get("google_client_id", "")).strip()
        client_secret = str(cfg.get("google_client_secret", "")).strip()
        if not client_id or not client_secret:
            raise ValueError("Google OAuth client credentials are not configured.")

        async with httpx.AsyncClient(timeout=10.0) as client:
            tok_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            if tok_resp.status_code != 200:
                raise ValueError(f"Google token exchange failed (HTTP {tok_resp.status_code}).")
            tok = tok_resp.json()
            access_token = str(tok.get("access_token", "")).strip()
            refresh_token = str(tok.get("refresh_token", "")).strip()
            if not access_token:
                raise ValueError("Google did not return an access token.")

            info_resp = await client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            info = info_resp.json() if info_resp.status_code == 200 else {}

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": float(tok.get("expires_in", 3600)),
            "token_type": str(tok.get("token_type", "Bearer")),
            "email": str(info.get("email") or "").strip().lower(),
            "email_verified": info.get("email_verified", True) is not False,
            "display_name": str(info.get("name") or "").strip(),
            "granted_scopes": str(tok.get("scope") or "").split() or PROVIDER_MAP["google_workspace"].default_scopes,
        }

    async def save_google_oauth_tokens(self, user: dict[str, Any], oauth_data: dict[str, Any]) -> dict[str, Any]:
        email_addr = str(oauth_data.get("email") or user["email"]).strip().lower()
        display_name = str(oauth_data.get("display_name") or "").strip()
        access_token = str(oauth_data.get("access_token") or "")
        refresh_token = str(oauth_data.get("refresh_token") or "")
        granted_scopes = list(oauth_data.get("granted_scopes") or PROVIDER_MAP["google_workspace"].default_scopes)

        existing = await asyncio.to_thread(self.store.get_linked_account, user["id"], "google_workspace")
        if not refresh_token and existing and existing.get("secret_blob"):
            try:
                refresh_token = str(json.loads(str(existing["secret_blob"])).get("refresh_token", ""))
            except ValueError:
                pass

        token_payload = {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": time.time() + float(oauth_data.get("expires_in", 3600)),
            "token_type": str(oauth_data.get("token_type", "Bearer")),
        }
        acct = await asyncio.to_thread(
            self.store.upsert_linked_account,
            user["id"],
            "google_workspace",
            account_label=email_addr,
            auth_type="oauth",
            status="connected",
            secret_blob=json.dumps(token_payload),
            secret_hint=mask_secret(refresh_token or access_token),
            metadata={"account_email": email_addr, "google_name": display_name, "oauth_connected": True},
            scopes=granted_scopes,
        )
        await asyncio.to_thread(
            self.store.record_event,
            user["id"],
            "account_linked",
            "ok",
            provider="google_workspace",
            detail=f"Connected Google OAuth ({email_addr})",
        )
        return acct

    async def complete_google_oauth(
        self, user: dict[str, Any], *, code: str, redirect_uri: str
    ) -> dict[str, Any]:
        oauth_data = await self.exchange_google_oauth_code(code=code, redirect_uri=redirect_uri)
        return await self.save_google_oauth_tokens(user, oauth_data)

    async def reveal_bridge_token(self, user: dict[str, Any]) -> str:
        if not user.get("is_owner"):
            raise PermissionError("Only the local desktop owner can view the browser bridge token.")
        cfg = await asyncio.to_thread(self._load_owner_cfg)
        token = await asyncio.to_thread(ensure_bridge_token, cfg, self.config_path)
        await asyncio.to_thread(
            self.store.record_event,
            user["id"],
            "bridge_token_revealed",
            "ok",
            provider="browser_bridge",
            detail="Revealed local bridge token to owner session",
        )
        return token
