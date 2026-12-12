"""Tests for Twixi Web Portal authentication, CSRF, secret redaction, and account linking."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from twixi.config import DEFAULT_CONFIG, load_config, save_config
from twixi.memory.os_memory import MemoryOS
from twixi.memory.store import MemoryStore
from twixi.portal.app import create_app


def _make_client(tmp_path: Path) -> tuple[TestClient, Path, Path, Path]:
    portal_db = tmp_path / "portal.db"
    memory_db = tmp_path / "memory.db"
    config_path = tmp_path / "config.json"

    cfg = dict(DEFAULT_CONFIG)
    cfg["memory_db_path"] = str(memory_db)
    cfg["socket_path"] = str(tmp_path / "missing.sock")
    cfg["groq_api_key"] = "gsk_super_secret_key_9999"
    cfg["imap_host"] = "imap.gmail.com"
    cfg["imap_user"] = "owner@gmail.com"
    cfg["imap_password"] = "app-pass-secret-4321"
    cfg["smtp_host"] = "smtp.gmail.com"
    save_config(cfg, path=config_path)

    mem = MemoryStore(memory_db)
    mos = MemoryOS(mem)
    mos.add_dialogue("hey twixi what time is it", "It is 7:30 PM.")
    mem.upsert_contact("Aditya", email="aditya@example.com")
    mem.add_reminder("Review Twixi PR")
    mem.close()

    app = create_app(
        portal_db_path=portal_db,
        memory_db_path=memory_db,
        config_path=config_path,
    )
    return TestClient(app), portal_db, memory_db, config_path


def test_auth_signup_login_csrf_and_logout(tmp_path: Path) -> None:
    client, _pdb, _mdb, _cfg = _make_client(tmp_path)

    # Unauthenticated access blocked
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/accounts").status_code == 401

    # Validation error must NOT echo raw password
    bad_signup = client.post(
        "/api/auth/signup",
        json={"email": "owner@example.com", "display_name": "Owner", "password": "short"},
    )
    assert bad_signup.status_code == 422
    assert "short" not in bad_signup.text

    # Sign up owner
    res = client.post(
        "/api/auth/signup",
        json={"email": "owner@example.com", "display_name": "Tinchu", "password": "correct-horse-battery"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["user"]["is_owner"] is True
    csrf = body["csrf_token"]
    assert csrf

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/signup",
        json={"email": "owner@example.com", "display_name": "Dup", "password": "another-password"},
    )
    assert dup.status_code == 409

    # Logout without CSRF fails with 403
    assert client.post("/api/auth/logout").status_code == 403

    # Logout with CSRF succeeds
    out = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert out.status_code == 200
    assert client.get("/api/dashboard").status_code == 401

    # Login again
    login = client.post(
        "/api/auth/login",
        json={"email": "owner@example.com", "password": "correct-horse-battery"},
    )
    assert login.status_code == 200
    new_csrf = login.json()["csrf_token"]
    assert new_csrf != csrf

    # Dashboard shows companion + MemoryOS + contacts + reminders
    dash = client.get("/api/dashboard")
    assert dash.status_code == 200
    djson = dash.json()
    assert djson["memory"]["contacts_count"] == 1
    assert djson["memory"]["reminders_count"] == 1
    assert djson["memory"]["stm_pages"] >= 1
    assert djson["accounts_summary"]["connected_count"] >= 2


def test_secret_redaction_unlink_and_env_override(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_from_env_should_not_resurrect")
    client, _pdb, _mdb, config_path = _make_client(tmp_path)

    res = client.post(
        "/api/auth/signup",
        json={"email": "owner@example.com", "display_name": "Owner", "password": "strong-password-1"},
    )
    csrf = res.json()["csrf_token"]

    # Secret values must never appear in GET /api/accounts
    accts_resp = client.get("/api/accounts")
    assert accts_resp.status_code == 200
    raw_text = accts_resp.text
    assert "gsk_super_secret_key_9999" not in raw_text
    assert "app-pass-secret-4321" not in raw_text

    accts = accts_resp.json()
    groq_item = next(a for a in accts["connected"] if a["provider"] == "groq")
    assert groq_item["secret_hint"] == "••••9999"

    # Update Groq model with blank api_key preserves existing secret
    upd = client.post(
        "/api/accounts/groq/link",
        headers={"X-CSRF-Token": csrf},
        json={"data": {"llm_model": "llama-3.3-70b-versatile", "api_key": ""}},
    )
    assert upd.status_code == 200
    assert load_config(config_path)["groq_api_key"] == "gsk_super_secret_key_9999"

    # Disconnect Groq sets groq_enabled=False so GROQ_API_KEY env does not resurrect it
    unlinked = client.delete("/api/accounts/groq", headers={"X-CSRF-Token": csrf})
    assert unlinked.status_code == 200
    reloaded = load_config(config_path)
    assert reloaded["groq_enabled"] is False
    assert reloaded["groq_api_key"] == ""

    accts_after = client.get("/api/accounts").json()
    assert all(a["provider"] != "groq" for a in accts_after["connected"])
    assert any(a["provider"] == "groq" for a in accts_after["available"])


def test_second_user_cannot_read_owner_config_or_bridge_token(tmp_path: Path) -> None:
    client, _pdb, _mdb, _cfg = _make_client(tmp_path)

    # First user = owner
    r1 = client.post(
        "/api/auth/signup",
        json={"email": "first@example.com", "display_name": "First", "password": "password-one-123"},
    )
    csrf1 = r1.json()["csrf_token"]
    assert client.post("/api/accounts/browser_bridge/reveal-token", headers={"X-CSRF-Token": csrf1}).status_code == 200
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf1})

    # Second user = non-owner
    r2 = client.post(
        "/api/auth/signup",
        json={"email": "second@example.com", "display_name": "Second", "password": "password-two-123"},
    )
    assert r2.status_code == 201
    assert r2.json()["user"]["is_owner"] is False
    csrf2 = r2.json()["csrf_token"]

    # Non-owner must NOT see owner's local Gmail/Groq/contacts/bridge token
    accts2 = client.get("/api/accounts").json()
    assert len(accts2["connected"]) == 0
    assert "owner@gmail.com" not in json.dumps(accts2)

    dash2 = client.get("/api/dashboard").json()
    assert dash2["memory"]["contacts_count"] == 0

    reveal2 = client.post("/api/accounts/browser_bridge/reveal-token", headers={"X-CSRF-Token": csrf2})
    assert reveal2.status_code == 403


def test_ssrf_and_loopback_guards(tmp_path: Path) -> None:
    client, _pdb, _mdb, _cfg = _make_client(tmp_path)
    r1 = client.post(
        "/api/auth/signup",
        json={"email": "owner@example.com", "display_name": "Owner", "password": "password-one-123"},
    )
    csrf = r1.json()["csrf_token"]

    # Metadata URL blocked in voicebox config
    bad_url = client.post(
        "/api/accounts/voicebox/link",
        headers={"X-CSRF-Token": csrf},
        json={"data": {"voicebox_url": "http://169.254.169.254/latest/meta-data"}},
    )
    assert bad_url.status_code == 400

    # Non-loopback Origin rejected
    evil_origin = client.post(
        "/api/accounts/google_workspace/link",
        headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example.com"},
        json={"data": {"account_email": "me@gmail.com"}},
    )
    assert evil_origin.status_code == 403

    # Valid Google Workspace + Preview WhatsApp link succeeds
    ok_google = client.post(
        "/api/accounts/google_workspace/link",
        headers={"X-CSRF-Token": csrf},
        json={"data": {"account_email": "tinchu@gmail.com", "workspace_org": "Personal"}},
    )
    assert ok_google.status_code == 200
    assert ok_google.json()["account"]["account_label"] == "tinchu@gmail.com"


def test_spa_static_serving_and_api_404(tmp_path: Path) -> None:
    client, _pdb, _mdb, _cfg = _make_client(tmp_path)
    home = client.get("/")
    assert home.status_code == 200
    assert '<div id="root"></div>' in home.text

    clay = client.get("/clay-assets/clay_body.png")
    assert clay.status_code == 200

    missing_api = client.get("/api/does-not-exist")
    assert missing_api.status_code == 404
    assert missing_api.json()["detail"] == "API endpoint not found"


def test_google_oauth_start_and_state_validation(tmp_path: Path) -> None:
    portal_db = tmp_path / "portal.db"
    memory_db = tmp_path / "memory.db"
    config_path = tmp_path / "config.json"

    cfg = dict(DEFAULT_CONFIG)
    cfg["memory_db_path"] = str(memory_db)
    cfg["socket_path"] = str(tmp_path / "missing.sock")
    cfg["google_client_id"] = "test-client-id.apps.googleusercontent.com"
    cfg["google_client_secret"] = "test-client-secret"
    save_config(cfg, path=config_path)

    app = create_app(portal_db_path=portal_db, memory_db_path=memory_db, config_path=config_path)
    client = TestClient(app)

    client.post(
        "/api/auth/signup",
        json={"email": "owner@example.com", "display_name": "Owner", "password": "password-one-123"},
    )
    accts = client.get("/api/accounts").json()
    google_item = next(a for a in accts["available"] if a["provider"] == "google_workspace")
    assert google_item["oauth_configured"] is True

    start = client.get("/api/accounts/google_workspace/oauth/start", follow_redirects=False)
    assert start.status_code == 302
    loc = start.headers["location"]
    assert "accounts.google.com/o/oauth2/v2/auth" in loc
    assert "gmail.readonly" in loc
    assert "calendar.events" in loc
    assert "tasks" in loc

    bad_cb = client.get(
        "/api/accounts/google_workspace/callback?code=fake&state=wrong-state",
        follow_redirects=False,
    )
    assert bad_cb.status_code == 302
    assert "oauth=error" in bad_cb.headers["location"]


def test_delete_portal_account_and_public_routes(tmp_path: Path) -> None:
    client, _pdb, _mdb, _cfg = _make_client(tmp_path)

    signup = client.post(
        "/api/auth/signup",
        json={"email": "del@example.com", "display_name": "Delete Me", "password": "password-one-123"},
    )
    assert signup.status_code == 201
    csrf = signup.json()["csrf_token"]

    # Missing CSRF rejected
    no_csrf = client.delete("/api/auth/account")
    assert no_csrf.status_code == 403

    # Valid CSRF deletes user & clears session
    deleted = client.delete("/api/auth/account", headers={"X-CSRF-Token": csrf})
    assert deleted.status_code == 200
    assert deleted.json()["ok"] is True

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["authenticated"] is False

    # Public routes & 120x120 OAuth logo serve cleanly
    for route in ("/privacy", "/terms", "/docs", "/support"):
        resp = client.get(route)
        assert resp.status_code == 200
        assert '<div id="root"></div>' in resp.text

    logo = client.get("/twixi-logo-120.png")
    assert logo.status_code == 200
    assert logo.headers["content-type"].startswith("image/png")


def test_google_oauth_unauthenticated_signin_flow(tmp_path: Path, monkeypatch) -> None:
    from urllib.parse import parse_qs, urlparse
    from twixi.portal.providers import AccountLinkingService

    portal_db = tmp_path / "portal.db"
    memory_db = tmp_path / "memory.db"
    config_path = tmp_path / "config.json"

    cfg = dict(DEFAULT_CONFIG)
    cfg["memory_db_path"] = str(memory_db)
    cfg["socket_path"] = str(tmp_path / "missing.sock")
    cfg["google_client_id"] = "test-client-id.apps.googleusercontent.com"
    cfg["google_client_secret"] = "test-client-secret"
    save_config(cfg, path=config_path)

    async def fake_exchange(self, *, code: str, redirect_uri: str):
        assert code == "auth-code-123"
        return {
            "access_token": "ya29.fake-access",
            "refresh_token": "1//fake-refresh",
            "expires_in": 3600,
            "token_type": "Bearer",
            "email": "oauth.user@gmail.com",
            "email_verified": True,
            "display_name": "OAuth User",
            "granted_scopes": [
                "openid",
                "https://www.googleapis.com/auth/userinfo.email",
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        }

    monkeypatch.setattr(AccountLinkingService, "exchange_google_oauth_code", fake_exchange)

    app = create_app(portal_db_path=portal_db, memory_db_path=memory_db, config_path=config_path)
    client = TestClient(app)

    health = client.get("/api/health").json()
    assert health["google_oauth_enabled"] is True

    # Start OAuth while signed out
    start = client.get("/api/accounts/google_workspace/oauth/start", follow_redirects=False)
    assert start.status_code == 302
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]

    # Callback creates user, signs them in, links google_workspace, redirects to /dashboard
    cb = client.get(
        f"/api/accounts/google_workspace/callback?code=auth-code-123&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert cb.headers["location"].startswith("/dashboard?oauth=success")

    me = client.get("/api/auth/me").json()
    assert me["authenticated"] is True
    assert me["user"]["email"] == "oauth.user@gmail.com"
    assert me["user"]["is_owner"] is True

    accts = client.get("/api/accounts").json()
    assert any(a["provider"] == "google_workspace" and a["configured"] for a in accts["connected"])




