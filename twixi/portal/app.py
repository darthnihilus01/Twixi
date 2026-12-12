"""FastAPI application factory for the Twixi Web Portal & Account Hub."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from twixi.config import CONFIG_PATH, MEMORY_DB_PATH, PORTAL_DB_PATH, load_config
from twixi.memory.os_memory import MemoryOS
from twixi.memory.store import MemoryStore
from twixi.portal.providers import AccountLinkingService, query_daemon_state
from twixi.portal.security import (
    SlidingRateLimiter,
    generate_token,
    hash_password,
    is_loopback_host,
    is_loopback_origin,
    verify_password,
)
from twixi.portal.storage import PortalStore

SESSION_COOKIE = "twixi_portal_session"


class SignupPayload(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(default="", max_length=80)
    password: str = Field(min_length=8, max_length=200)


class LoginPayload(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class LinkAccountPayload(BaseModel):
    data: dict[str, Any] = Field(default_factory=dict)


def _memory_stats_sync(memory_db_path: Path) -> dict[str, Any]:
    if not memory_db_path.exists():
        return {
            "initialized": False,
            "stm_pages": 0,
            "mtm_segments": 0,
            "lpm_kb": 0,
            "contacts_count": 0,
            "reminders_count": 0,
            "episodes_count": 0,
            "contacts": [],
            "reminders": [],
            "recent_episodes": [],
        }
    store = MemoryStore(memory_db_path)
    try:
        MemoryOS(store)
        with store._lock:
            stm = store._conn.execute("SELECT COUNT(*) FROM mem_stm_pages").fetchone()[0]
            mtm = store._conn.execute("SELECT COUNT(*) FROM mem_mtm_segments").fetchone()[0]
            lpm = store._conn.execute("SELECT COUNT(*) FROM mem_lpm_user_kb").fetchone()[0]
            ep_total = store._conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
        contacts = store.list_contacts()
        reminders = store.list_reminders()
        episodes = store.recent_episodes(limit=6)
        return {
            "initialized": True,
            "stm_pages": int(stm),
            "mtm_segments": int(mtm),
            "lpm_kb": int(lpm),
            "contacts_count": len(contacts),
            "reminders_count": len(reminders),
            "episodes_count": int(ep_total),
            "contacts": contacts[:8],
            "reminders": reminders[:8],
            "recent_episodes": episodes,
        }
    finally:
        store.close()


def create_app(
    *,
    portal_db_path: str | Path | None = None,
    memory_db_path: str | Path | None = None,
    config_path: str | Path | None = None,
    static_dir: str | Path | None = None,
    assets_dir: str | Path | None = None,
) -> FastAPI:
    p_db = Path(portal_db_path) if portal_db_path else PORTAL_DB_PATH
    c_path = Path(config_path) if config_path else CONFIG_PATH
    m_db_override = Path(memory_db_path) if memory_db_path else None

    pkg_dir = Path(__file__).resolve().parent
    s_dir = Path(static_dir) if static_dir else (pkg_dir / "static")
    a_dir = Path(assets_dir) if assets_dir else (pkg_dir.parent / "assets")

    portal_store = PortalStore(p_db)
    linking_service = AccountLinkingService(portal_store, config_path=c_path)
    auth_limiter = SlidingRateLimiter(max_attempts=20, window_s=60.0)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        portal_store.close()

    app = FastAPI(title="Twixi Web Portal", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.portal_store = portal_store
    app.state.linking_service = linking_service

    @app.exception_handler(RequestValidationError)
    async def _redacted_validation_handler(_req: Request, exc: RequestValidationError):
        # Never echo raw user input (passwords/API keys) back in 422 details
        safe_errors = [
            {"loc": [str(part) for part in err.get("loc", [])], "msg": err.get("msg", "Invalid field")}
            for err in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": "Validation failed", "errors": safe_errors})

    @app.middleware("http")
    async def _loopback_guard(request: Request, call_next):
        host = request.headers.get("host", "")
        if host and not is_loopback_host(host):
            return JSONResponse(status_code=403, content={"detail": "Loopback access only"})
        origin = request.headers.get("origin", "")
        if origin and not is_loopback_origin(origin):
            return JSONResponse(status_code=403, content={"detail": "Disallowed origin"})
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    async def _get_optional_session(request: Request) -> tuple[dict[str, Any], dict[str, Any]] | None:
        raw_token = request.cookies.get(SESSION_COOKIE, "")
        if not raw_token:
            return None
        return await asyncio.to_thread(portal_store.get_session_with_user, raw_token)

    async def require_auth(request: Request) -> tuple[dict[str, Any], dict[str, Any]]:
        pair = await _get_optional_session(request)
        if not pair:
            raise HTTPException(status_code=401, detail="Authentication required")
        return pair

    async def require_csrf(
        request: Request,
        x_csrf_token: str | None = Header(default=None),
        pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_auth),
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        session, _user = pair
        import hmac

        if not x_csrf_token or not hmac.compare_digest(x_csrf_token, session["csrf_token"]):
            raise HTTPException(status_code=403, detail="Invalid or missing CSRF token")
        origin = request.headers.get("origin", "")
        if origin and not is_loopback_origin(origin):
            raise HTTPException(status_code=403, detail="Disallowed origin")
        return pair

    def _set_session_cookie(response: Response, request: Request, raw_token: str) -> None:
        is_https = request.url.scheme == "https"
        response.set_cookie(
            key=SESSION_COOKIE,
            value=raw_token,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/",
            max_age=7 * 86400,
        )

    @app.get("/api/health")
    async def api_health() -> dict[str, Any]:
        oauth_ready = await asyncio.to_thread(linking_service.is_google_oauth_configured)
        return {"ok": True, "service": "twixi-portal", "google_oauth_enabled": oauth_ready}

    @app.post("/api/auth/signup", status_code=201)
    async def api_signup(payload: SignupPayload, request: Request, response: Response) -> dict[str, Any]:
        client_ip = request.client.host if request.client else "local"
        if not auth_limiter.allow(f"signup:{client_ip}"):
            raise HTTPException(status_code=429, detail="Too many signup attempts. Please wait a minute.")

        email = payload.email.strip().lower()
        if "@" not in email or "." not in email.split("@", 1)[-1]:
            raise HTTPException(status_code=400, detail="Enter a valid email address.")
        if len(payload.password.strip()) < 8:
            raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")

        pw_hash = await asyncio.to_thread(hash_password, payload.password)
        try:
            user = await asyncio.to_thread(portal_store.create_user, email, payload.display_name, pw_hash)
        except ValueError:
            raise HTTPException(status_code=409, detail="An account with that email already exists.")

        raw_token, session = await asyncio.to_thread(
            portal_store.create_session,
            user["id"],
            user_agent=request.headers.get("user-agent", ""),
        )
        await asyncio.to_thread(
            portal_store.record_event,
            user["id"],
            "user_signup",
            "ok",
            detail=f"Registered {email}",
        )
        _set_session_cookie(response, request, raw_token)
        return {
            "user": {
                "id": user["id"],
                "email": user["email"],
                "display_name": user["display_name"],
                "is_owner": bool(user["is_owner"]),
                "created_at": user["created_at"],
            },
            "csrf_token": session["csrf_token"],
        }

    @app.post("/api/auth/login")
    async def api_login(payload: LoginPayload, request: Request, response: Response) -> dict[str, Any]:
        client_ip = request.client.host if request.client else "local"
        email = payload.email.strip().lower()
        if not auth_limiter.allow(f"login:{client_ip}:{email}"):
            raise HTTPException(status_code=429, detail="Too many login attempts. Please wait a minute.")

        user = await asyncio.to_thread(portal_store.get_user_by_email, email)
        valid = False
        if user is not None:
            valid = await asyncio.to_thread(verify_password, payload.password, user["password_hash"])
        if not valid or user is None:
            await asyncio.to_thread(
                portal_store.record_event,
                user["id"] if user else None,
                "user_login",
                "auth_failed",
                detail=f"Failed login for {email}",
            )
            raise HTTPException(status_code=401, detail="Invalid email or password.")

        raw_token, session = await asyncio.to_thread(
            portal_store.create_session,
            user["id"],
            user_agent=request.headers.get("user-agent", ""),
        )
        await asyncio.to_thread(
            portal_store.record_event,
            user["id"],
            "user_login",
            "ok",
            detail="Signed in",
        )
        _set_session_cookie(response, request, raw_token)
        return {
            "user": {
                "id": user["id"],
                "email": user["email"],
                "display_name": user["display_name"],
                "is_owner": bool(user["is_owner"]),
                "created_at": user["created_at"],
            },
            "csrf_token": session["csrf_token"],
        }

    @app.post("/api/auth/logout")
    async def api_logout(
        request: Request,
        response: Response,
        pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_csrf),
    ) -> dict[str, Any]:
        _session, user = pair
        raw_token = request.cookies.get(SESSION_COOKIE, "")
        await asyncio.to_thread(portal_store.delete_session_by_token, raw_token)
        await asyncio.to_thread(
            portal_store.record_event,
            user["id"],
            "user_logout",
            "ok",
            detail="Signed out",
        )
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/auth/me")
    async def api_me(request: Request) -> dict[str, Any]:
        oauth_ready = await asyncio.to_thread(linking_service.is_google_oauth_configured)
        pair = await _get_optional_session(request)
        if not pair:
            return {
                "authenticated": False,
                "user": None,
                "csrf_token": None,
                "google_oauth_enabled": oauth_ready,
            }
        session, user = pair
        return {
            "authenticated": True,
            "user": user,
            "csrf_token": session["csrf_token"],
            "google_oauth_enabled": oauth_ready,
        }

    @app.get("/api/auth/sessions")
    async def api_sessions(pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_auth)) -> dict[str, Any]:
        session, user = pair
        rows = await asyncio.to_thread(portal_store.list_user_sessions, user["id"])
        for row in rows:
            row["is_current"] = row["session_id"] == session["session_id"]
        return {"sessions": rows}

    @app.delete("/api/auth/sessions/{session_id}")
    async def api_revoke_session(
        session_id: str,
        pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_csrf),
    ) -> dict[str, Any]:
        _session, user = pair
        ok = await asyncio.to_thread(portal_store.revoke_session, user["id"], session_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Session not found")
        return {"ok": True}

    @app.delete("/api/auth/account")
    async def api_delete_account(
        response: Response,
        pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_csrf),
    ) -> dict[str, Any]:
        _session, user = pair
        await linking_service.revoke_google_tokens(user["id"])
        deleted = await asyncio.to_thread(portal_store.delete_user, user["id"])
        if not deleted:
            raise HTTPException(status_code=404, detail="Account not found")
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/dashboard")
    async def api_dashboard(pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_auth)) -> dict[str, Any]:
        _session, user = pair
        cfg = await asyncio.to_thread(load_config, c_path)
        daemon_state = await query_daemon_state(str(cfg.get("socket_path", "")))
        accounts = await linking_service.list_accounts(user, daemon_state=daemon_state)
        events = await asyncio.to_thread(portal_store.list_events, user["id"], 12)
        sessions = await asyncio.to_thread(portal_store.list_user_sessions, user["id"])

        mem_path = m_db_override if m_db_override else Path(str(cfg.get("memory_db_path", MEMORY_DB_PATH)))
        if user.get("is_owner"):
            memory_stats = await asyncio.to_thread(_memory_stats_sync, mem_path)
        else:
            memory_stats = {
                "initialized": False,
                "stm_pages": 0,
                "mtm_segments": 0,
                "lpm_kb": 0,
                "contacts_count": 0,
                "reminders_count": 0,
                "episodes_count": 0,
                "contacts": [],
                "reminders": [],
                "recent_episodes": [],
            }

        return {
            "user": user,
            "companion": {
                "online": bool(daemon_state.get("online", False)),
                "state": daemon_state.get("state", "offline"),
                "message": daemon_state.get("message", ""),
                "voice_enabled": bool(daemon_state.get("voice_enabled", False)),
                "tts_muted": bool(daemon_state.get("tts_muted", not cfg.get("tts_enabled", True))),
                "active_jobs": int(daemon_state.get("active_jobs", 0) or 0),
                "pending_approvals": daemon_state.get("pending_approvals", []) if user.get("is_owner") else [],
                "recent_jobs": daemon_state.get("recent_jobs", []) if user.get("is_owner") else [],
                "ipc_clients": int(daemon_state.get("ipc_clients", 0) or 0),
                "wake_word": str(cfg.get("wake_word", "hey twixi")),
                "platform": "Fedora / GNOME Wayland",
            },
            "memory": memory_stats,
            "accounts_summary": {
                "connected_count": len(accounts["connected"]),
                "available_count": len(accounts["available"]),
                "connected": accounts["connected"],
                "available": accounts["available"],
            },
            "sessions_count": len(sessions),
            "recent_events": events,
        }

    @app.get("/api/accounts")
    async def api_accounts(pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_auth)) -> dict[str, Any]:
        _session, user = pair
        return await linking_service.list_accounts(user)

    @app.get("/api/accounts/google_workspace/oauth/start")
    async def api_google_oauth_start(request: Request):
        from urllib.parse import urlencode
        from fastapi.responses import RedirectResponse
        from twixi.portal.security import generate_token

        pair = await _get_optional_session(request)
        state = generate_token(24)
        redirect_uri = str(request.url_for("api_google_oauth_callback"))
        try:
            auth_url = await linking_service.build_google_oauth_url(redirect_uri=redirect_uri, state=state)
        except ValueError as exc:
            target = "/dashboard/accounts" if pair else "/login"
            qs = urlencode({"oauth": "error", "provider": "google_workspace", "detail": str(exc)})
            return RedirectResponse(url=f"{target}?{qs}", status_code=302)
        resp = RedirectResponse(url=auth_url, status_code=302)
        resp.set_cookie(
            key="twixi_oauth_state",
            value=state,
            httponly=True,
            samesite="lax",
            secure=(request.url.scheme == "https"),
            path="/",
            max_age=600,
        )
        return resp

    @app.get("/api/accounts/google_workspace/callback")
    async def api_google_oauth_callback(
        request: Request,
        code: str = "",
        state: str = "",
        error: str = "",
    ):
        import hmac
        from urllib.parse import urlencode
        from fastapi.responses import RedirectResponse

        pair = await _get_optional_session(request)
        cookie_state = request.cookies.get("twixi_oauth_state", "")

        def _redirect_err(msg: str) -> RedirectResponse:
            target = "/dashboard/accounts" if pair else "/login"
            qs = urlencode({"oauth": "error", "provider": "google_workspace", "detail": msg})
            r = RedirectResponse(url=f"{target}?{qs}", status_code=302)
            r.delete_cookie("twixi_oauth_state", path="/")
            return r

        if error:
            return _redirect_err(f"Google denied authorization ({error}).")
        if not state or not cookie_state or not hmac.compare_digest(state, cookie_state):
            return _redirect_err("OAuth state mismatch. Please try continuing with Google again.")
        if not code:
            return _redirect_err("Missing authorization code from Google.")

        redirect_uri = str(request.url_for("api_google_oauth_callback"))
        try:
            oauth_data = await linking_service.exchange_google_oauth_code(
                code=code, redirect_uri=redirect_uri
            )
        except ValueError as exc:
            return _redirect_err(str(exc))

        if pair is None:
            google_email = str(oauth_data.get("email") or "").strip().lower()
            if not google_email or not oauth_data.get("email_verified", True):
                return _redirect_err("Google account must have a verified email address to sign in.")
            user = await asyncio.to_thread(portal_store.get_user_by_email, google_email)
            if user is None:
                display_name = str(oauth_data.get("display_name") or google_email.split("@", 1)[0])
                random_pw_hash = await asyncio.to_thread(hash_password, generate_token(32))
                user = await asyncio.to_thread(
                    portal_store.create_user, google_email, display_name, random_pw_hash
                )
                await asyncio.to_thread(
                    portal_store.record_event,
                    user["id"],
                    "user_signup",
                    "ok",
                    provider="google_workspace",
                    detail=f"Signed up with Google ({google_email})",
                )
            else:
                await asyncio.to_thread(
                    portal_store.record_event,
                    user["id"],
                    "user_login",
                    "ok",
                    provider="google_workspace",
                    detail=f"Signed in with Google ({google_email})",
                )

            ua = request.headers.get("user-agent", "")
            raw_token, _session = await asyncio.to_thread(
                portal_store.create_session, user["id"], user_agent=ua
            )
            await linking_service.save_google_oauth_tokens(user, oauth_data)

            qs = urlencode({"oauth": "success", "provider": "google_workspace"})
            resp = RedirectResponse(url=f"/dashboard?{qs}", status_code=302)
            resp.delete_cookie("twixi_oauth_state", path="/")
            _set_session_cookie(resp, request, raw_token)
            return resp

        _session, user = pair
        await linking_service.save_google_oauth_tokens(user, oauth_data)
        qs = urlencode({"oauth": "success", "provider": "google_workspace"})
        resp = RedirectResponse(url=f"/dashboard/accounts?{qs}", status_code=302)
        resp.delete_cookie("twixi_oauth_state", path="/")
        return resp

    @app.post("/api/accounts/{provider}/link")
    async def api_link_account(
        provider: str,
        payload: LinkAccountPayload,
        pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_csrf),
    ) -> dict[str, Any]:
        _session, user = pair
        try:
            account = await linking_service.link_account(user, provider, payload.data)
            return {"ok": True, "account": account}
        except KeyError:
            raise HTTPException(status_code=404, detail="Unknown account provider")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/accounts/{provider}/test")
    async def api_test_account(
        provider: str,
        pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_csrf),
    ) -> dict[str, Any]:
        _session, user = pair
        try:
            result = await linking_service.test_account(user, provider)
            return {"ok": True, **result}
        except KeyError:
            raise HTTPException(status_code=404, detail="Unknown account provider")

    @app.delete("/api/accounts/{provider}")
    async def api_unlink_account(
        provider: str,
        pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_csrf),
    ) -> dict[str, Any]:
        _session, user = pair
        try:
            await linking_service.unlink_account(user, provider)
            return {"ok": True}
        except KeyError:
            raise HTTPException(status_code=404, detail="Unknown account provider")

    @app.post("/api/accounts/browser_bridge/reveal-token")
    async def api_reveal_bridge_token(
        pair: tuple[dict[str, Any], dict[str, Any]] = Depends(require_csrf),
    ) -> dict[str, Any]:
        _session, user = pair
        try:
            token = await linking_service.reveal_bridge_token(user)
            return {"ok": True, "bridge_token": token}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    if a_dir.exists():
        app.mount("/clay-assets", StaticFiles(directory=str(a_dir)), name="clay-assets")

    if s_dir.exists():
        assets_sub = s_dir / "assets"
        if assets_sub.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_sub)), name="spa-assets")

        @app.get("/{full_path:path}")
        async def spa_fallback(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            candidate = (s_dir / full_path).resolve()
            if full_path and candidate.is_file() and s_dir.resolve() in candidate.parents:
                return FileResponse(str(candidate))
            index_file = s_dir / "index.html"
            if index_file.exists():
                return FileResponse(str(index_file))
            raise HTTPException(status_code=404, detail="Frontend bundle not built")

    return app
