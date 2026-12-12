export interface PortalUser {
  id: number;
  email: string;
  display_name: string;
  is_owner: boolean;
  created_at: number;
}

export interface ProviderField {
  name: string;
  label: string;
  type: "text" | "email" | "password" | "number" | "url";
  placeholder?: string;
  default?: string | number;
  required?: boolean;
  secret?: boolean;
}

export interface AccountItem {
  provider: string;
  name: string;
  category: string;
  auth_type: string;
  summary: string;
  permissions: string[];
  fields: ProviderField[];
  syncs_local_config: boolean;
  is_preview: boolean;
  supports_live_test: boolean;
  badge: string;
  status: string;
  configured: boolean;
  source: string;
  account_label: string;
  secret_hint: string;
  metadata: Record<string, unknown>;
  scopes: string[];
  test_status: string;
  test_detail: string;
  last_tested_at: number | null;
  updated_at: number | null;
  oauth_configured?: boolean;
}

export interface DashboardResponse {
  user: PortalUser;
  companion: {
    online: boolean;
    state: string;
    message: string;
    voice_enabled: boolean;
    tts_muted: boolean;
    active_jobs: number;
    pending_approvals: Array<Record<string, unknown>>;
    recent_jobs: Array<Record<string, unknown>>;
    ipc_clients: number;
    wake_word: string;
    platform: string;
  };
  memory: {
    initialized: boolean;
    stm_pages: number;
    mtm_segments: number;
    lpm_kb: number;
    contacts_count: number;
    reminders_count: number;
    episodes_count: number;
    contacts: Array<{ id: number; name: string; email: string; phone: string }>;
    reminders: Array<{ id: number; text: string; due_at: string }>;
    recent_episodes: Array<{ id: number; kind: string; content: string; created_at: number }>;
  };
  accounts_summary: {
    connected_count: number;
    available_count: number;
    connected: AccountItem[];
    available: AccountItem[];
  };
  sessions_count: number;
  recent_events: Array<{
    id: number;
    event_type: string;
    provider: string;
    outcome: string;
    detail: string;
    created_at: number;
  }>;
}

export interface AccountsResponse {
  connected: AccountItem[];
  available: AccountItem[];
  all: AccountItem[];
}

export interface SessionInfo {
  session_id: string;
  user_agent: string;
  created_at: number;
  last_seen_at: number;
  expires_at: number;
  is_current: boolean;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function requestJson<T>(
  url: string,
  options: RequestInit & { csrfToken?: string | null } = {}
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (options.csrfToken) {
    headers.set("X-CSRF-Token", options.csrfToken);
  }
  const resp = await fetch(url, {
    ...options,
    headers,
    credentials: "same-origin",
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new ApiError(resp.status, data.detail || `Request failed (${resp.status})`);
  }
  return data as T;
}

export const portalApi = {
  health: () =>
    requestJson<{ ok: boolean; service: string; google_oauth_enabled?: boolean }>("/api/health"),
  me: () =>
    requestJson<{
      authenticated: boolean;
      user: PortalUser | null;
      csrf_token: string | null;
      google_oauth_enabled?: boolean;
    }>("/api/auth/me"),
  signup: (email: string, display_name: string, password: string) =>
    requestJson<{ user: PortalUser; csrf_token: string }>("/api/auth/signup", {
      method: "POST",
      body: JSON.stringify({ email, display_name, password }),
    }),
  login: (email: string, password: string) =>
    requestJson<{ user: PortalUser; csrf_token: string }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  logout: (csrfToken: string) =>
    requestJson<{ ok: boolean }>("/api/auth/logout", {
      method: "POST",
      csrfToken,
    }),
  deleteAccount: (csrfToken: string) =>
    requestJson<{ ok: boolean }>("/api/auth/account", {
      method: "DELETE",
      csrfToken,
    }),
  sessions: () => requestJson<{ sessions: SessionInfo[] }>("/api/auth/sessions"),
  revokeSession: (sessionId: string, csrfToken: string) =>
    requestJson<{ ok: boolean }>(`/api/auth/sessions/${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
      csrfToken,
    }),
  dashboard: () => requestJson<DashboardResponse>("/api/dashboard"),
  accounts: () => requestJson<AccountsResponse>("/api/accounts"),
  linkAccount: (provider: string, data: Record<string, unknown>, csrfToken: string) =>
    requestJson<{ ok: boolean; account: AccountItem }>(
      `/api/accounts/${encodeURIComponent(provider)}/link`,
      {
        method: "POST",
        body: JSON.stringify({ data }),
        csrfToken,
      }
    ),
  testAccount: (provider: string, csrfToken: string) =>
    requestJson<{ ok: boolean; provider: string; test_status: string; test_detail: string }>(
      `/api/accounts/${encodeURIComponent(provider)}/test`,
      {
        method: "POST",
        csrfToken,
      }
    ),
  unlinkAccount: (provider: string, csrfToken: string) =>
    requestJson<{ ok: boolean }>(`/api/accounts/${encodeURIComponent(provider)}`, {
      method: "DELETE",
      csrfToken,
    }),
  revealBridgeToken: (csrfToken: string) =>
    requestJson<{ ok: boolean; bridge_token: string }>(
      "/api/accounts/browser_bridge/reveal-token",
      {
        method: "POST",
        csrfToken,
      }
    ),
};
