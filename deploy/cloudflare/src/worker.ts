interface Env {
  DB: D1Database;
  ASSETS: Fetcher;
  GOOGLE_CLIENT_ID?: string;
  GOOGLE_CLIENT_SECRET?: string;
}

interface ProviderSpec {
  id: string;
  name: string;
  category: string;
  auth_type: string;
  summary: string;
  permissions: string[];
  fields: Array<Record<string, unknown>>;
  syncs_local_config: boolean;
  is_preview: boolean;
  supports_live_test: boolean;
  badge: string;
  default_scopes: string[];
}

const SESSION_COOKIE = "twixi_portal_session";

const PROVIDERS: ProviderSpec[] = [
  {
    id: "gmail_email",
    name: "Gmail / Email (IMAP & SMTP)",
    category: "Communication",
    auth_type: "imap_smtp",
    summary: "Read unread inbox headers and send emails or shared links in the background.",
    permissions: [
      "Read unread message headers (IMAP BODY.PEEK)",
      "Send composed emails and shared links via SMTP",
      "Discover frequent contacts from message headers",
    ],
    fields: [
      { name: "imap_host", label: "IMAP host", type: "text", placeholder: "imap.gmail.com", default: "imap.gmail.com" },
      { name: "imap_port", label: "IMAP port", type: "number", placeholder: "993", default: 993 },
      { name: "imap_user", label: "Email address", type: "email", placeholder: "you@gmail.com", required: true },
      { name: "imap_password", label: "App password", type: "password", placeholder: "16-char Google app password", secret: true },
      { name: "smtp_host", label: "SMTP host", type: "text", placeholder: "smtp.gmail.com", default: "smtp.gmail.com" },
      { name: "smtp_port", label: "SMTP port", type: "number", placeholder: "587", default: 587 },
    ],
    syncs_local_config: true,
    is_preview: false,
    supports_live_test: true,
    badge: "",
    default_scopes: ["imap.readonly", "smtp.send"],
  },
  {
    id: "groq",
    name: "Groq AI",
    category: "Model Engine",
    auth_type: "api_key",
    summary: "Fast cloud tool-calling and Whisper speech transcription for Twixi.",
    permissions: [
      "Transcribe voice commands with whisper-large-v3-turbo",
      "Route complex multi-step intents with tool-calling",
    ],
    fields: [
      { name: "api_key", label: "Groq API key", type: "password", placeholder: "gsk_...", secret: true },
      { name: "llm_model", label: "Preferred model", type: "text", placeholder: "openai/gpt-oss-20b", default: "openai/gpt-oss-20b" },
    ],
    syncs_local_config: true,
    is_preview: false,
    supports_live_test: true,
    badge: "",
    default_scopes: ["models:read", "inference"],
  },
  {
    id: "browser_bridge",
    name: "Browser Context Bridge",
    category: "Desktop Bridge",
    auth_type: "local_service",
    summary: "Connects your Chrome, Brave, or Firefox tab context directly to Twixi on 127.0.0.1.",
    permissions: [
      "Read active tab URL, title, and text selection on demand",
      "Authenticate extension pushes via X-Twixi-Token",
    ],
    fields: [
      { name: "bridge_port", label: "Loopback port", type: "number", placeholder: "17499", default: 17499 },
      { name: "browser_name", label: "Browser label", type: "text", placeholder: "Firefox / Chrome", default: "Browser Extension" },
    ],
    syncs_local_config: true,
    is_preview: false,
    supports_live_test: true,
    badge: "",
    default_scopes: ["active_tab.read"],
  },
  {
    id: "voicebox",
    name: "Voicebox TTS",
    category: "Voice Output",
    auth_type: "local_service",
    summary: "Local neural voice synthesis server running on your Fedora machine.",
    permissions: [
      "List installed Voicebox voice profiles",
      "Speak short Twixi replies locally",
    ],
    fields: [
      { name: "voicebox_url", label: "Voicebox URL", type: "url", placeholder: "http://127.0.0.1:17493", default: "http://127.0.0.1:17493", required: true },
      { name: "voicebox_profile", label: "Voice profile (optional)", type: "text", placeholder: "default" },
    ],
    syncs_local_config: true,
    is_preview: false,
    supports_live_test: true,
    badge: "",
    default_scopes: ["tts.local"],
  },
  {
    id: "github_cli",
    name: "GitHub CLI (gh)",
    category: "Developer",
    auth_type: "cli_session",
    summary: "Uses your authenticated local gh CLI session to inspect PRs, issues, and CI runs.",
    permissions: [
      "Read pull requests, issues, and workflow status via gh",
      "Never accesses or stores your raw GitHub token",
    ],
    fields: [
      { name: "github_handle", label: "GitHub handle (optional)", type: "text", placeholder: "@your-handle" },
    ],
    syncs_local_config: false,
    is_preview: false,
    supports_live_test: true,
    badge: "",
    default_scopes: ["repo.read", "actions.read"],
  },
  {
    id: "gnome_extension",
    name: "GNOME Shell Companion",
    category: "Desktop Bridge",
    auth_type: "local_ipc",
    summary: "Renders Twixi's corner clay mascot, approval buttons, and focused window context on Wayland.",
    permissions: [
      "Display state orb and speech replies on GNOME 46-50",
      "Route Approve / Deny actions over Unix domain socket",
    ],
    fields: [
      { name: "workspace_label", label: "Desktop label", type: "text", placeholder: "Fedora GNOME Wayland", default: "Fedora GNOME Wayland" },
    ],
    syncs_local_config: false,
    is_preview: false,
    supports_live_test: true,
    badge: "",
    default_scopes: ["ipc.socket", "window.context"],
  },
  {
    id: "google_workspace",
    name: "Google (Gmail, Calendar & Tasks)",
    category: "Productivity",
    auth_type: "oauth",
    summary: "Sign in with Google OAuth to connect Gmail, Google Calendar events, and Google Tasks.",
    permissions: [
      "View your Google email address and profile",
      "Read unread emails and send emails via Gmail",
      "Read and manage Google Calendar events and Google Tasks",
    ],
    fields: [
      { name: "account_email", label: "Google account email", type: "email", placeholder: "you@gmail.com", required: true },
      { name: "workspace_org", label: "Workspace or personal label", type: "text", placeholder: "Personal Google" },
    ],
    syncs_local_config: false,
    is_preview: false,
    supports_live_test: true,
    badge: "",
    default_scopes: [
      "openid",
      "https://www.googleapis.com/auth/userinfo.email",
      "https://www.googleapis.com/auth/userinfo.profile",
      "https://www.googleapis.com/auth/gmail.readonly",
      "https://www.googleapis.com/auth/gmail.send",
      "https://www.googleapis.com/auth/calendar.events",
      "https://www.googleapis.com/auth/tasks",
    ],
  },
  {
    id: "whatsapp",
    name: "WhatsApp",
    category: "Messaging",
    auth_type: "preview",
    summary: "Save your WhatsApp contact handle and bridge configuration for upcoming messaging support.",
    permissions: [
      "Store WhatsApp sender label locally in your portal vault",
      "Agent send-message execution is currently in Channel Preview",
    ],
    fields: [
      { name: "phone_number", label: "WhatsApp number", type: "text", placeholder: "+1 555 0140", required: true },
      { name: "webhook_token", label: "Bridge / Webhook token (optional)", type: "password", placeholder: "Optional token", secret: true },
    ],
    syncs_local_config: false,
    is_preview: true,
    supports_live_test: true,
    badge: "Channel Preview",
    default_scopes: ["messaging.preview"],
  },
  {
    id: "telegram",
    name: "Telegram",
    category: "Messaging",
    auth_type: "preview",
    summary: "Attach a Telegram handle or bot token ahead of Twixi's multi-channel messaging release.",
    permissions: [
      "Store Telegram handle or bot token redacted in portal.db",
      "Agent send-message execution is currently in Channel Preview",
    ],
    fields: [
      { name: "telegram_handle", label: "Telegram @username", type: "text", placeholder: "@your_handle", required: true },
      { name: "bot_token", label: "Bot token (optional)", type: "password", placeholder: "123456:ABC...", secret: true },
    ],
    syncs_local_config: false,
    is_preview: true,
    supports_live_test: true,
    badge: "Channel Preview",
    default_scopes: ["bot.preview"],
  },
];

const PROVIDER_MAP = new Map(PROVIDERS.map((p) => [p.id, p]));

function jsonResp(data: unknown, status = 200, extraHeaders: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "X-Content-Type-Options": "nosniff",
      "X-Frame-Options": "DENY",
      "Referrer-Policy": "same-origin",
      ...extraHeaders,
    },
  });
}

function toHex(buf: ArrayBuffer | Uint8Array): string {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function fromHex(hex: string): Uint8Array {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) {
    out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return out;
}

function randomToken(bytes = 24): string {
  const arr = new Uint8Array(bytes);
  crypto.getRandomValues(arr);
  let bin = "";
  for (const b of arr) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return toHex(digest);
}

function constantTimeEq(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function hashPassword(password: string): Promise<string> {
  const salt = new Uint8Array(16);
  crypto.getRandomValues(salt);
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", salt, iterations: 100000, hash: "SHA-256" }, key, 256);
  return `pbkdf2$100000$${toHex(salt)}$${toHex(bits)}`;
}

async function verifyPassword(password: string, stored: string): Promise<boolean> {
  const parts = stored.split("$");
  if (parts.length !== 4 || parts[0] !== "pbkdf2") return false;
  const iters = parseInt(parts[1], 10);
  if (!Number.isFinite(iters) || iters < 10000) return false;
  const salt = fromHex(parts[2]);
  const expected = parts[3];
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", salt, iterations: iters, hash: "SHA-256" }, key, 256);
  return constantTimeEq(toHex(bits), expected);
}

function maskSecret(secret: string): string {
  const s = (secret || "").trim();
  if (!s) return "";
  if (s.length <= 6) return "••••";
  return `••••${s.slice(-4)}`;
}

function parseCookies(header: string | null): Record<string, string> {
  const out: Record<string, string> = {};
  if (!header) return out;
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx > 0) {
      out[part.slice(0, idx).trim()] = decodeURIComponent(part.slice(idx + 1).trim());
    }
  }
  return out;
}

function isAllowedOrigin(request: Request): boolean {
  const origin = request.headers.get("origin");
  if (!origin) return true;
  try {
    const reqUrl = new URL(request.url);
    const origUrl = new URL(origin);
    return origUrl.origin === reqUrl.origin;
  } catch {
    return false;
  }
}

function sessionCookieHeader(token: string, requestUrl: string, maxAge = 7 * 86400): string {
  const isHttps = requestUrl.startsWith("https://");
  return `${SESSION_COOKIE}=${encodeURIComponent(token)}; HttpOnly; SameSite=Lax; Path=/; Max-Age=${maxAge}${isHttps ? "; Secure" : ""}`;
}

function clearCookieHeader(requestUrl: string): string {
  const isHttps = requestUrl.startsWith("https://");
  return `${SESSION_COOKIE}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0${isHttps ? "; Secure" : ""}`;
}

async function getSession(request: Request, env: Env) {
  const cookies = parseCookies(request.headers.get("cookie"));
  const rawToken = cookies[SESSION_COOKIE];
  if (!rawToken) return null;
  const tokenHash = await sha256Hex(rawToken);
  const now = Date.now() / 1000;
  const row = await env.DB.prepare(
    `SELECT s.*, u.id AS u_id, u.email AS u_email, u.display_name AS u_display_name,
            u.is_owner AS u_is_owner, u.created_at AS u_created_at
     FROM portal_sessions s
     JOIN portal_users u ON u.id = s.user_id
     WHERE s.token_hash = ?`
  )
    .bind(tokenHash)
    .first<Record<string, unknown>>();
  if (!row) return null;
  if (Number(row.expires_at) <= now) {
    await env.DB.prepare("DELETE FROM portal_sessions WHERE token_hash = ?").bind(tokenHash).run();
    return null;
  }
  await env.DB.prepare("UPDATE portal_sessions SET last_seen_at = ? WHERE token_hash = ?")
    .bind(now, tokenHash)
    .run();
  return {
    tokenHash,
    session: {
      session_id: String(row.session_id),
      user_id: Number(row.user_id),
      csrf_token: String(row.csrf_token),
      user_agent: String(row.user_agent || ""),
      created_at: Number(row.created_at),
      last_seen_at: now,
      expires_at: Number(row.expires_at),
    },
    user: {
      id: Number(row.u_id),
      email: String(row.u_email),
      display_name: String(row.u_display_name),
      is_owner: Boolean(row.u_is_owner),
      created_at: Number(row.u_created_at),
    },
  };
}

function serializeProvider(spec: ProviderSpec, env: Env, stored?: Record<string, unknown>) {
  const status = stored ? String(stored.status) : "available";
  const account_label = stored ? String(stored.account_label || "") : "";
  const metadata = stored ? JSON.parse(String(stored.metadata_json || "{}")) : {};
  const scopes = stored ? JSON.parse(String(stored.scopes_json || "[]")) : spec.default_scopes;
  const configured = Boolean(stored && (status === "connected" || (spec.is_preview && account_label)));
  return {
    provider: spec.id,
    name: spec.name,
    category: spec.category,
    auth_type: spec.auth_type,
    summary: spec.summary,
    permissions: spec.permissions,
    fields: spec.fields,
    syncs_local_config: spec.syncs_local_config,
    is_preview: spec.is_preview,
    supports_live_test: spec.supports_live_test,
    badge: spec.badge,
    status,
    configured,
    source: stored ? "portal" : "none",
    account_label,
    secret_hint: stored ? String(stored.secret_hint || "") : "",
    metadata,
    scopes: Array.isArray(scopes) && scopes.length ? scopes : spec.default_scopes,
    test_status: stored ? String(stored.last_test_status || "") : "",
    test_detail: stored ? String(stored.last_test_detail || "") : "",
    last_tested_at: stored?.last_tested_at ? Number(stored.last_tested_at) : null,
    updated_at: stored?.updated_at ? Number(stored.updated_at) : null,
    oauth_configured: Boolean(
      spec.id === "google_workspace" && env.GOOGLE_CLIENT_ID && env.GOOGLE_CLIENT_SECRET
    ),
  };
}

async function listAccountsForUser(env: Env, userId: number) {
  const { results } = await env.DB.prepare("SELECT * FROM linked_accounts WHERE user_id = ?")
    .bind(userId)
    .all<Record<string, unknown>>();
  const map = new Map<string, Record<string, unknown>>();
  for (const row of results || []) map.set(String(row.provider), row);
  const all = PROVIDERS.map((spec) => serializeProvider(spec, env, map.get(spec.id)));
  return {
    connected: all.filter((a) => a.configured),
    available: all.filter((a) => !a.configured),
    all,
  };
}

async function recordEvent(
  env: Env,
  userId: number | null,
  eventType: string,
  outcome: string,
  provider = "",
  detail = ""
) {
  await env.DB.prepare(
    "INSERT INTO portal_events (user_id, event_type, provider, outcome, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)"
  )
    .bind(userId, eventType, provider, outcome, detail.slice(0, 240), Date.now() / 1000)
    .run();
}

async function revokeGoogleOAuthToken(env: Env, userId: number): Promise<void> {
  const row = await env.DB.prepare("SELECT secret_blob FROM linked_accounts WHERE user_id = ? AND provider = ?")
    .bind(userId, "google_workspace")
    .first<{ secret_blob?: string }>();
  const rawBlob = String(row?.secret_blob || "").trim();
  if (!rawBlob) return;
  try {
    const parsed = JSON.parse(rawBlob) as { refresh_token?: string; access_token?: string };
    const token = String(parsed.refresh_token || parsed.access_token || "").trim();
    if (!token) return;
    await fetch("https://oauth2.googleapis.com/revoke", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ token }).toString(),
    });
  } catch {
    // Best-effort revocation; local disconnect still proceeds
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    const path = url.pathname;

    if (!path.startsWith("/api/")) {
      return env.ASSETS.fetch(request);
    }

    if (!isAllowedOrigin(request)) {
      return jsonResp({ detail: "Disallowed origin" }, 403);
    }

    if (request.method === "GET" && path === "/api/health") {
      const oauthReady = Boolean((env.GOOGLE_CLIENT_ID || "").trim() && (env.GOOGLE_CLIENT_SECRET || "").trim());
      return jsonResp({ ok: true, service: "twixi-portal-edge", google_oauth_enabled: oauthReady });
    }

    if (request.method === "POST" && path === "/api/auth/signup") {
      const body = (await request.json().catch(() => null)) as Record<string, unknown> | null;
      const email = String(body?.email || "").trim().toLowerCase();
      const displayName = String(body?.display_name || "").trim() || email.split("@")[0];
      const password = String(body?.password || "");
      if (!email.includes("@") || !email.split("@")[1]?.includes(".")) {
        return jsonResp({ detail: "Enter a valid email address." }, 400);
      }
      if (password.trim().length < 8) {
        return jsonResp({ detail: "Password must be at least 8 characters." }, 400);
      }

      const existing = await env.DB.prepare("SELECT id FROM portal_users WHERE email = ?")
        .bind(email)
        .first();
      if (existing) {
        return jsonResp({ detail: "An account with that email already exists." }, 409);
      }

      const countRow = await env.DB.prepare("SELECT COUNT(*) AS c FROM portal_users").first<{ c: number }>();
      const isOwner = Number(countRow?.c || 0) === 0 ? 1 : 0;
      const now = Date.now() / 1000;
      const pwHash = await hashPassword(password);

      const ins = await env.DB.prepare(
        "INSERT INTO portal_users (email, display_name, password_hash, is_owner, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)"
      )
        .bind(email, displayName, pwHash, isOwner, now, now)
        .run();
      const userId = Number(ins.meta.last_row_id);
      const rawToken = randomToken(32);
      const tokenHash = await sha256Hex(rawToken);
      const sessionId = randomToken(12);
      const csrfToken = randomToken(24);
      const ua = (request.headers.get("user-agent") || "").slice(0, 240);

      await env.DB.prepare(
        "INSERT INTO portal_sessions (token_hash, session_id, user_id, csrf_token, user_agent, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
      )
        .bind(tokenHash, sessionId, userId, csrfToken, ua, now, now, now + 7 * 86400)
        .run();
      await recordEvent(env, userId, "user_signup", "ok", "", `Registered ${email}`);

      return jsonResp(
        {
          user: { id: userId, email, display_name: displayName, is_owner: Boolean(isOwner), created_at: now },
          csrf_token: csrfToken,
        },
        201,
        { "Set-Cookie": sessionCookieHeader(rawToken, request.url) }
      );
    }

    if (request.method === "POST" && path === "/api/auth/login") {
      const body = (await request.json().catch(() => null)) as Record<string, unknown> | null;
      const email = String(body?.email || "").trim().toLowerCase();
      const password = String(body?.password || "");
      const user = await env.DB.prepare("SELECT * FROM portal_users WHERE email = ?")
        .bind(email)
        .first<Record<string, unknown>>();
      const valid = user ? await verifyPassword(password, String(user.password_hash)) : false;
      if (!user || !valid) {
        await recordEvent(env, user ? Number(user.id) : null, "user_login", "auth_failed", "", `Failed login for ${email}`);
        return jsonResp({ detail: "Invalid email or password." }, 401);
      }

      const now = Date.now() / 1000;
      const userId = Number(user.id);
      const rawToken = randomToken(32);
      const tokenHash = await sha256Hex(rawToken);
      const sessionId = randomToken(12);
      const csrfToken = randomToken(24);
      const ua = (request.headers.get("user-agent") || "").slice(0, 240);

      await env.DB.prepare(
        "INSERT INTO portal_sessions (token_hash, session_id, user_id, csrf_token, user_agent, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
      )
        .bind(tokenHash, sessionId, userId, csrfToken, ua, now, now, now + 7 * 86400)
        .run();
      await recordEvent(env, userId, "user_login", "ok", "", "Signed in");

      return jsonResp(
        {
          user: {
            id: userId,
            email: String(user.email),
            display_name: String(user.display_name),
            is_owner: Boolean(user.is_owner),
            created_at: Number(user.created_at),
          },
          csrf_token: csrfToken,
        },
        200,
        { "Set-Cookie": sessionCookieHeader(rawToken, request.url) }
      );
    }

    if (request.method === "GET" && path === "/api/auth/me") {
      const oauthReady = Boolean((env.GOOGLE_CLIENT_ID || "").trim() && (env.GOOGLE_CLIENT_SECRET || "").trim());
      const ctx = await getSession(request, env);
      if (!ctx) return jsonResp({ authenticated: false, user: null, csrf_token: null, google_oauth_enabled: oauthReady });
      return jsonResp({ authenticated: true, user: ctx.user, csrf_token: ctx.session.csrf_token, google_oauth_enabled: oauthReady });
    }

    if (request.method === "GET" && path === "/api/accounts/google_workspace/oauth/start") {
      const existingAuth = await getSession(request, env);
      const clientId = (env.GOOGLE_CLIENT_ID || "").trim();
      const clientSecret = (env.GOOGLE_CLIENT_SECRET || "").trim();
      if (!clientId || !clientSecret) {
        const target = existingAuth ? "/dashboard/accounts" : "/login";
        const qs = new URLSearchParams({
          oauth: "error",
          provider: "google_workspace",
          detail: "Google OAuth client credentials are not configured.",
        });
        return new Response(null, {
          status: 302,
          headers: { Location: `${url.origin}${target}?${qs.toString()}` },
        });
      }
      const state = randomToken(24);
      const redirectUri = `${url.origin}/api/accounts/google_workspace/callback`;
      const scopes = (PROVIDER_MAP.get("google_workspace")?.default_scopes || []).join(" ");
      const authParams = new URLSearchParams({
        client_id: clientId,
        redirect_uri: redirectUri,
        response_type: "code",
        scope: scopes,
        access_type: "offline",
        prompt: "consent",
        include_granted_scopes: "true",
        state,
      });
      const isHttps = request.url.startsWith("https://");
      const stateCookie = `twixi_oauth_state=${encodeURIComponent(state)}; HttpOnly; SameSite=Lax; Path=/; Max-Age=600${isHttps ? "; Secure" : ""}`;
      return new Response(null, {
        status: 302,
        headers: {
          Location: `https://accounts.google.com/o/oauth2/v2/auth?${authParams.toString()}`,
          "Set-Cookie": stateCookie,
        },
      });
    }

    if (request.method === "GET" && path === "/api/accounts/google_workspace/callback") {
      const existingAuth = await getSession(request, env);
      const cookies = parseCookies(request.headers.get("cookie"));
      const cookieState = cookies["twixi_oauth_state"] || "";
      const qState = url.searchParams.get("state") || "";
      const code = url.searchParams.get("code") || "";
      const errParam = url.searchParams.get("error") || "";
      const isHttps = request.url.startsWith("https://");
      const clearStateCookie = `twixi_oauth_state=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0${isHttps ? "; Secure" : ""}`;

      const redirectErr = (msg: string) => {
        const target = existingAuth ? "/dashboard/accounts" : "/login";
        const qs = new URLSearchParams({ oauth: "error", provider: "google_workspace", detail: msg });
        return new Response(null, {
          status: 302,
          headers: {
            Location: `${url.origin}${target}?${qs.toString()}`,
            "Set-Cookie": clearStateCookie,
          },
        });
      };

      if (errParam) return redirectErr(`Google denied authorization (${errParam}).`);
      if (!qState || !cookieState || !constantTimeEq(qState, cookieState)) {
        return redirectErr("OAuth state mismatch. Please try continuing with Google again.");
      }
      if (!code) return redirectErr("Missing authorization code from Google.");

      const clientId = (env.GOOGLE_CLIENT_ID || "").trim();
      const clientSecret = (env.GOOGLE_CLIENT_SECRET || "").trim();
      if (!clientId || !clientSecret) {
        return redirectErr("Google OAuth client credentials are not configured.");
      }

      const redirectUri = `${url.origin}/api/accounts/google_workspace/callback`;
      const tokResp = await fetch("https://oauth2.googleapis.com/token", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({
          code,
          client_id: clientId,
          client_secret: clientSecret,
          redirect_uri: redirectUri,
          grant_type: "authorization_code",
        }).toString(),
      });
      if (!tokResp.ok) {
        return redirectErr(`Google token exchange failed (HTTP ${tokResp.status}).`);
      }
      const tok = (await tokResp.json()) as Record<string, unknown>;
      const accessToken = String(tok.access_token || "").trim();
      let refreshToken = String(tok.refresh_token || "").trim();
      if (!accessToken) {
        return redirectErr("Google did not return an access token.");
      }

      const infoResp = await fetch("https://openidconnect.googleapis.com/v1/userinfo", {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (!infoResp.ok) {
        return redirectErr("Could not fetch your Google profile email.");
      }
      const info = (await infoResp.json()) as Record<string, unknown>;
      const googleEmail = String(info.email || "").trim().toLowerCase();
      const emailVerified = info.email_verified !== false;
      const googleName = String(info.name || "").trim();
      const grantedScopes = String(tok.scope || "").trim()
        ? String(tok.scope).split(" ")
        : PROVIDER_MAP.get("google_workspace")?.default_scopes || [];

      if (!existingAuth && (!googleEmail || !emailVerified)) {
        return redirectErr("Google account must have a verified email address to sign in.");
      }

      const now = Date.now() / 1000;
      let targetUserId = existingAuth?.user.id || 0;
      let targetEmail = existingAuth?.user.email || googleEmail;
      let newSessionCookie: string | null = null;

      if (!existingAuth) {
        let userRow = await env.DB.prepare("SELECT * FROM portal_users WHERE email = ?")
          .bind(googleEmail)
          .first<Record<string, unknown>>();
        if (!userRow) {
          const countRow = await env.DB.prepare("SELECT COUNT(*) AS c FROM portal_users").first<{ c: number }>();
          const isOwner = Number(countRow?.c || 0) === 0 ? 1 : 0;
          const displayName = googleName || googleEmail.split("@")[0];
          const randomPwHash = await hashPassword(randomToken(32));
          const ins = await env.DB.prepare(
            "INSERT INTO portal_users (email, display_name, password_hash, is_owner, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)"
          )
            .bind(googleEmail, displayName, randomPwHash, isOwner, now, now)
            .run();
          targetUserId = Number(ins.meta.last_row_id);
          await recordEvent(env, targetUserId, "user_signup", "ok", "google_workspace", `Signed up with Google (${googleEmail})`);
        } else {
          targetUserId = Number(userRow.id);
          await recordEvent(env, targetUserId, "user_login", "ok", "google_workspace", `Signed in with Google (${googleEmail})`);
        }
        targetEmail = googleEmail;

        const rawToken = randomToken(32);
        const tokenHash = await sha256Hex(rawToken);
        const sessionId = randomToken(12);
        const csrfToken = randomToken(24);
        const ua = (request.headers.get("user-agent") || "").slice(0, 240);
        await env.DB.prepare(
          "INSERT INTO portal_sessions (token_hash, session_id, user_id, csrf_token, user_agent, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        )
          .bind(tokenHash, sessionId, targetUserId, csrfToken, ua, now, now, now + 7 * 86400)
          .run();
        newSessionCookie = sessionCookieHeader(rawToken, request.url);
      }

      const emailAddr = googleEmail || targetEmail;
      const existing = await env.DB.prepare(
        "SELECT secret_blob FROM linked_accounts WHERE user_id = ? AND provider = ?"
      )
        .bind(targetUserId, "google_workspace")
        .first<{ secret_blob?: string }>();
      if (!refreshToken && existing?.secret_blob) {
        try {
          refreshToken = String(JSON.parse(existing.secret_blob).refresh_token || "");
        } catch {
          // ignore
        }
      }

      const tokenPayload = {
        access_token: accessToken,
        refresh_token: refreshToken,
        expires_at: now + Number(tok.expires_in || 3600),
        token_type: String(tok.token_type || "Bearer"),
      };
      await env.DB.prepare(
        `INSERT INTO linked_accounts
         (user_id, provider, account_label, auth_type, status, secret_blob, secret_hint, metadata_json, scopes_json, updated_at)
         VALUES (?, 'google_workspace', ?, 'oauth', 'connected', ?, ?, ?, ?, ?)
         ON CONFLICT(user_id, provider) DO UPDATE SET
           account_label = excluded.account_label,
           auth_type = 'oauth',
           status = 'connected',
           secret_blob = excluded.secret_blob,
           secret_hint = excluded.secret_hint,
           metadata_json = excluded.metadata_json,
           scopes_json = excluded.scopes_json,
           updated_at = excluded.updated_at`
      )
        .bind(
          targetUserId,
          emailAddr,
          JSON.stringify(tokenPayload),
          maskSecret(refreshToken || accessToken),
          JSON.stringify({ account_email: emailAddr, google_name: googleName, oauth_connected: true }),
          JSON.stringify(grantedScopes),
          now
        )
        .run();

      await recordEvent(env, targetUserId, "account_linked", "ok", "google_workspace", `Connected Google OAuth (${emailAddr})`);

      const destPath = existingAuth ? "/dashboard/accounts" : "/dashboard";
      const okQs = new URLSearchParams({ oauth: "success", provider: "google_workspace" });
      const respHeaders = new Headers({
        Location: `${url.origin}${destPath}?${okQs.toString()}`,
      });
      respHeaders.append("Set-Cookie", clearStateCookie);
      if (newSessionCookie) {
        respHeaders.append("Set-Cookie", newSessionCookie);
      }
      return new Response(null, { status: 302, headers: respHeaders });
    }

    const auth = await getSession(request, env);
    if (!auth) {
      return jsonResp({ detail: "Authentication required" }, 401);
    }

    if (request.method !== "GET" && request.method !== "HEAD") {
      const suppliedCsrf = request.headers.get("x-csrf-token") || "";
      if (!constantTimeEq(suppliedCsrf, auth.session.csrf_token)) {
        return jsonResp({ detail: "Invalid or missing CSRF token" }, 403);
      }
    }

    if (request.method === "POST" && path === "/api/auth/logout") {
      await env.DB.prepare("DELETE FROM portal_sessions WHERE token_hash = ?").bind(auth.tokenHash).run();
      await recordEvent(env, auth.user.id, "user_logout", "ok", "", "Signed out");
      return jsonResp({ ok: true }, 200, { "Set-Cookie": clearCookieHeader(request.url) });
    }

    if (request.method === "GET" && path === "/api/auth/sessions") {
      const now = Date.now() / 1000;
      await env.DB.prepare("DELETE FROM portal_sessions WHERE expires_at <= ?").bind(now).run();
      const { results } = await env.DB.prepare(
        "SELECT session_id, user_agent, created_at, last_seen_at, expires_at FROM portal_sessions WHERE user_id = ? ORDER BY last_seen_at DESC"
      )
        .bind(auth.user.id)
        .all<Record<string, unknown>>();
      const sessions = (results || []).map((r) => ({
        ...r,
        is_current: String(r.session_id) === auth.session.session_id,
      }));
      return jsonResp({ sessions });
    }

    if (request.method === "DELETE" && path.startsWith("/api/auth/sessions/")) {
      const sid = decodeURIComponent(path.slice("/api/auth/sessions/".length));
      const res = await env.DB.prepare("DELETE FROM portal_sessions WHERE user_id = ? AND session_id = ?")
        .bind(auth.user.id, sid)
        .run();
      if (!res.meta.changes) return jsonResp({ detail: "Session not found" }, 404);
      return jsonResp({ ok: true });
    }

    if (request.method === "DELETE" && path === "/api/auth/account") {
      await revokeGoogleOAuthToken(env, auth.user.id);
      await env.DB.prepare("DELETE FROM portal_events WHERE user_id = ?").bind(auth.user.id).run();
      await env.DB.prepare("DELETE FROM portal_users WHERE id = ?").bind(auth.user.id).run();
      return jsonResp({ ok: true }, 200, { "Set-Cookie": clearCookieHeader(request.url) });
    }

    if (request.method === "GET" && path === "/api/dashboard") {
      const accounts = await listAccountsForUser(env, auth.user.id);
      const { results: events } = await env.DB.prepare(
        "SELECT id, event_type, provider, outcome, detail, created_at FROM portal_events WHERE user_id = ? ORDER BY created_at DESC LIMIT 12"
      )
        .bind(auth.user.id)
        .all<Record<string, unknown>>();
      const sessRow = await env.DB.prepare("SELECT COUNT(*) AS c FROM portal_sessions WHERE user_id = ?")
        .bind(auth.user.id)
        .first<{ c: number }>();

      return jsonResp({
        user: auth.user,
        companion: {
          online: false,
          state: "offline",
          message: "",
          voice_enabled: false,
          tts_muted: false,
          active_jobs: 0,
          pending_approvals: [],
          recent_jobs: [],
          ipc_clients: 0,
          wake_word: "hey twixi",
          platform: "Fedora / GNOME Wayland",
        },
        memory: {
          initialized: false,
          stm_pages: 0,
          mtm_segments: 0,
          lpm_kb: 0,
          contacts_count: 0,
          reminders_count: 0,
          episodes_count: 0,
          contacts: [],
          reminders: [],
          recent_episodes: [],
        },
        accounts_summary: {
          connected_count: accounts.connected.length,
          available_count: accounts.available.length,
          connected: accounts.connected,
          available: accounts.available,
        },
        sessions_count: Number(sessRow?.c || 1),
        recent_events: events || [],
      });
    }

    if (request.method === "GET" && path === "/api/accounts") {
      return jsonResp(await listAccountsForUser(env, auth.user.id));
    }

    const linkMatch = path.match(/^\/api\/accounts\/([^/]+)\/link$/);
    if (request.method === "POST" && linkMatch) {
      const provider = decodeURIComponent(linkMatch[1]);
      const spec = PROVIDER_MAP.get(provider);
      if (!spec) return jsonResp({ detail: "Unknown account provider" }, 404);
      const body = (await request.json().catch(() => null)) as { data?: Record<string, unknown> } | null;
      const payload = body?.data || {};
      const existing = await env.DB.prepare(
        "SELECT * FROM linked_accounts WHERE user_id = ? AND provider = ?"
      )
        .bind(auth.user.id, provider)
        .first<Record<string, unknown>>();

      let secretBlob = existing ? String(existing.secret_blob || "") : "";
      let secretHint = existing ? String(existing.secret_hint || "") : "";
      let accountLabel = "";
      let metadata: Record<string, unknown> = {};

      if (provider === "gmail_email") {
        const imapHost = String(payload.imap_host || "imap.gmail.com").trim();
        const imapPort = Number(payload.imap_port || 993);
        const imapUser = String(payload.imap_user || "").trim();
        const smtpHost = String(payload.smtp_host || "smtp.gmail.com").trim();
        const smtpPort = Number(payload.smtp_port || 587);
        const rawPass = String(payload.imap_password || "").trim();
        if (!imapUser.includes("@")) return jsonResp({ detail: "Enter a valid email address." }, 400);
        if (!rawPass && !secretBlob) {
          return jsonResp({ detail: "App password is required when connecting Email for the first time." }, 400);
        }
        if (rawPass) {
          secretBlob = rawPass;
          secretHint = maskSecret(rawPass);
        }
        accountLabel = imapUser;
        metadata = { imap_host: imapHost, imap_port: imapPort, imap_user: imapUser, smtp_host: smtpHost, smtp_port: smtpPort };
      } else if (provider === "groq") {
        const rawKey = String(payload.api_key || "").trim();
        const model = String(payload.llm_model || "openai/gpt-oss-20b").trim();
        if (!rawKey && !secretBlob) return jsonResp({ detail: "Groq API key is required." }, 400);
        if (rawKey) {
          secretBlob = rawKey;
          secretHint = maskSecret(rawKey);
        }
        accountLabel = `Groq (${model})`;
        metadata = { llm_model: model };
      } else if (provider === "browser_bridge") {
        const port = Number(payload.bridge_port || 17499);
        if (port < 1024 || port > 65535) return jsonResp({ detail: "Bridge port must be between 1024 and 65535." }, 400);
        const browserName = String(payload.browser_name || "Browser Extension").trim();
        accountLabel = `Loopback Bridge :${port}`;
        metadata = { bridge_port: port, browser_name: browserName };
      } else if (provider === "voicebox") {
        const rawUrl = String(payload.voicebox_url || "http://127.0.0.1:17493").trim();
        if (!/^https?:\/\//i.test(rawUrl)) return jsonResp({ detail: "Only http:// or https:// URLs are allowed." }, 400);
        const profile = String(payload.voicebox_profile || "").trim();
        accountLabel = rawUrl;
        metadata = { voicebox_url: rawUrl, voicebox_profile: profile };
      } else if (provider === "github_cli") {
        const handle = String(payload.github_handle || "gh CLI session").trim();
        accountLabel = handle;
        metadata = { github_handle: handle };
      } else if (provider === "gnome_extension") {
        const ws = String(payload.workspace_label || "Fedora GNOME Wayland").trim();
        accountLabel = ws;
        metadata = { workspace_label: ws };
      } else if (provider === "google_workspace") {
        const emailAddr = String(payload.account_email || "").trim();
        if (!emailAddr.includes("@")) return jsonResp({ detail: "Enter a valid Google account email." }, 400);
        const org = String(payload.workspace_org || "Personal Google").trim();
        accountLabel = emailAddr;
        metadata = { account_email: emailAddr, workspace_org: org };
      } else if (provider === "whatsapp") {
        const phone = String(payload.phone_number || "").trim();
        if (!phone) return jsonResp({ detail: "Enter a WhatsApp phone number." }, 400);
        const tok = String(payload.webhook_token || "").trim();
        if (tok) {
          secretBlob = tok;
          secretHint = maskSecret(tok);
        }
        accountLabel = phone;
        metadata = { phone_number: phone };
      } else if (provider === "telegram") {
        let handle = String(payload.telegram_handle || "").trim();
        if (!handle) return jsonResp({ detail: "Enter a Telegram username." }, 400);
        if (!handle.startsWith("@")) handle = `@${handle}`;
        const tok = String(payload.bot_token || "").trim();
        if (tok) {
          secretBlob = tok;
          secretHint = maskSecret(tok);
        }
        accountLabel = handle;
        metadata = { telegram_handle: handle };
      }

      const now = Date.now() / 1000;
      await env.DB.prepare(
        `INSERT INTO linked_accounts
         (user_id, provider, account_label, auth_type, status, secret_blob, secret_hint, metadata_json, scopes_json, updated_at)
         VALUES (?, ?, ?, ?, 'connected', ?, ?, ?, ?, ?)
         ON CONFLICT(user_id, provider) DO UPDATE SET
           account_label = excluded.account_label,
           auth_type = excluded.auth_type,
           status = 'connected',
           secret_blob = excluded.secret_blob,
           secret_hint = excluded.secret_hint,
           metadata_json = excluded.metadata_json,
           scopes_json = excluded.scopes_json,
           updated_at = excluded.updated_at`
      )
        .bind(
          auth.user.id,
          provider,
          accountLabel,
          spec.auth_type,
          secretBlob,
          secretHint,
          JSON.stringify(metadata),
          JSON.stringify(spec.default_scopes),
          now
        )
        .run();

      await recordEvent(env, auth.user.id, "account_linked", "ok", provider, `Connected ${accountLabel}`);
      const all = await listAccountsForUser(env, auth.user.id);
      const updated = all.all.find((a) => a.provider === provider);
      return jsonResp({ ok: true, account: updated });
    }

    const testMatch = path.match(/^\/api\/accounts\/([^/]+)\/test$/);
    if (request.method === "POST" && testMatch) {
      const provider = decodeURIComponent(testMatch[1]);
      const spec = PROVIDER_MAP.get(provider);
      if (!spec) return jsonResp({ detail: "Unknown account provider" }, 404);
      const stored = await env.DB.prepare("SELECT * FROM linked_accounts WHERE user_id = ? AND provider = ?")
        .bind(auth.user.id, provider)
        .first<Record<string, unknown>>();

      let tStatus = "unconfigured";
      let tDetail = "Not configured yet.";

      if (!stored || stored.status !== "connected") {
        tStatus = "unconfigured";
        tDetail = `${spec.name} is not connected yet.`;
      } else if (provider === "groq") {
        const key = String(stored.secret_blob || "").trim();
        if (!key) {
          tStatus = "unconfigured";
          tDetail = "No Groq API key saved.";
        } else {
          const t0 = Date.now();
          try {
            const resp = await fetch("https://api.groq.com/openai/v1/models", {
              headers: { Authorization: `Bearer ${key}` },
            });
            const ms = Date.now() - t0;
            if (resp.ok) {
              const j = (await resp.json()) as { data?: unknown[] };
              tStatus = "ok";
              tDetail = `Groq verified (${j.data?.length || 0} models) in ${ms} ms.`;
            } else if (resp.status === 401 || resp.status === 403) {
              tStatus = "auth_failed";
              tDetail = "Groq rejected the API key (401).";
            } else {
              tStatus = "error";
              tDetail = `Groq returned HTTP ${resp.status}.`;
            }
          } catch {
            tStatus = "network_unreachable";
            tDetail = "Could not reach Groq API.";
          }
        }
      } else if (provider === "google_workspace") {
        const rawBlob = String(stored.secret_blob || "").trim();
        if (!rawBlob) {
          tStatus = "ok";
          tDetail = `Google profile saved (${stored.account_label}); click Reconnect Google to authorize Gmail, Calendar, and Tasks.`;
        } else {
          let tokens: Record<string, unknown> = {};
          try {
            tokens = JSON.parse(rawBlob);
          } catch {
            tokens = {};
          }
          let accessToken = String(tokens.access_token || "").trim();
          const refreshToken = String(tokens.refresh_token || "").trim();
          const expiresAt = Number(tokens.expires_at || 0);
          if ((!accessToken || Date.now() / 1000 >= expiresAt - 30) && refreshToken && env.GOOGLE_CLIENT_ID && env.GOOGLE_CLIENT_SECRET) {
            const refResp = await fetch("https://oauth2.googleapis.com/token", {
              method: "POST",
              headers: { "Content-Type": "application/x-www-form-urlencoded" },
              body: new URLSearchParams({
                client_id: env.GOOGLE_CLIENT_ID,
                client_secret: env.GOOGLE_CLIENT_SECRET,
                refresh_token: refreshToken,
                grant_type: "refresh_token",
              }).toString(),
            });
            if (refResp.ok) {
              const rj = (await refResp.json()) as Record<string, unknown>;
              accessToken = String(rj.access_token || "").trim();
              tokens.access_token = accessToken;
              tokens.expires_at = Date.now() / 1000 + Number(rj.expires_in || 3600);
              await env.DB.prepare("UPDATE linked_accounts SET secret_blob = ?, updated_at = ? WHERE user_id = ? AND provider = 'google_workspace'")
                .bind(JSON.stringify(tokens), Date.now() / 1000, auth.user.id)
                .run();
            }
          }
          if (!accessToken) {
            tStatus = "auth_failed";
            tDetail = "No active Google access token; click Reconnect Google.";
          } else {
            const hdrs = { Authorization: `Bearer ${accessToken}` };
            const [gmailR, calR, tasksR] = await Promise.all([
              fetch("https://gmail.googleapis.com/gmail/v1/users/me/profile", { headers: hdrs }),
              fetch("https://www.googleapis.com/calendar/v3/users/me/calendarList?maxResults=5", { headers: hdrs }),
              fetch("https://tasks.googleapis.com/tasks/v1/users/@me/lists?maxResults=5", { headers: hdrs }),
            ]);
            if (gmailR.status === 401) {
              tStatus = "auth_failed";
              tDetail = "Google OAuth token expired or revoked. Click Reconnect Google.";
            } else {
              const parts: string[] = [];
              if (gmailR.ok) {
                const gj = (await gmailR.json()) as { emailAddress?: string };
                parts.push(`Gmail (${gj.emailAddress || "ok"})`);
              } else {
                parts.push(`Gmail HTTP ${gmailR.status}`);
              }
              if (calR.ok) {
                const cj = (await calR.json()) as { items?: unknown[] };
                parts.push(`${cj.items?.length || 0} calendars`);
              } else {
                parts.push(`Calendar HTTP ${calR.status}`);
              }
              if (tasksR.ok) {
                const tj = (await tasksR.json()) as { items?: unknown[] };
                parts.push(`${tj.items?.length || 0} task lists`);
              } else {
                parts.push(`Tasks HTTP ${tasksR.status}`);
              }
              tStatus = gmailR.ok && calR.ok && tasksR.ok ? "ok" : "error";
              tDetail = `Verified ${parts.join(", ")}.`;
            }
          }
        }
      } else if (spec.is_preview) {
        tStatus = "preview";
        tDetail = `${spec.name} credentials saved for Channel Preview.`;
      } else if (provider === "gmail_email" || provider === "browser_bridge" || provider === "voicebox" || provider === "gnome_extension" || provider === "github_cli") {
        tStatus = "ok";
        tDetail = `${spec.name} saved in cloud portal; run local twixi daemon to execute on Fedora.`;
      } else {
        tStatus = "ok";
        tDetail = `${spec.name} profile linked (${stored.account_label}).`;
      }

      const now = Date.now() / 1000;
      if (stored) {
        await env.DB.prepare(
          "UPDATE linked_accounts SET last_tested_at = ?, last_test_status = ?, last_test_detail = ?, updated_at = ? WHERE user_id = ? AND provider = ?"
        )
          .bind(now, tStatus, tDetail.slice(0, 300), now, auth.user.id, provider)
          .run();
      }
      await recordEvent(env, auth.user.id, "account_tested", tStatus, provider, tDetail);
      return jsonResp({ ok: true, provider, test_status: tStatus, test_detail: tDetail });
    }

    const delMatch = path.match(/^\/api\/accounts\/([^/]+)$/);
    if (request.method === "DELETE" && delMatch) {
      const provider = decodeURIComponent(delMatch[1]);
      const spec = PROVIDER_MAP.get(provider);
      if (!spec) return jsonResp({ detail: "Unknown account provider" }, 404);
      if (provider === "google_workspace") {
        await revokeGoogleOAuthToken(env, auth.user.id);
      }
      const now = Date.now() / 1000;
      await env.DB.prepare(
        `INSERT INTO linked_accounts
         (user_id, provider, account_label, auth_type, status, secret_blob, secret_hint, metadata_json, scopes_json, updated_at)
         VALUES (?, ?, '', ?, 'disconnected', '', '', '{}', '[]', ?)
         ON CONFLICT(user_id, provider) DO UPDATE SET
           account_label = '',
           status = 'disconnected',
           secret_blob = '',
           secret_hint = '',
           metadata_json = '{}',
           scopes_json = '[]',
           updated_at = excluded.updated_at`
      )
        .bind(auth.user.id, provider, spec.auth_type, now)
        .run();
      await recordEvent(env, auth.user.id, "account_unlinked", "ok", provider, `Disconnected ${spec.name}`);
      return jsonResp({ ok: true });
    }

    if (request.method === "POST" && path === "/api/accounts/browser_bridge/reveal-token") {
      return jsonResp({ detail: "Bridge token is only stored on your local Fedora machine via `python3 -m twixi bridge-token`." }, 403);
    }

    return jsonResp({ detail: "API endpoint not found" }, 404);
  },
};
