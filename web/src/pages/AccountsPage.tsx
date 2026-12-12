import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { CheckCircle2, KeyRound, Link2, PlugZap, Trash2, Unlink } from "lucide-react";
import { toast } from "sonner";
import { AccountConnectModal } from "../components/AccountConnectModal";
import { RuntimeOriginBadge } from "../components/RuntimeOriginBadge";
import { useAuth } from "../context/AuthContext";
import { AccountItem, AccountsResponse, portalApi, SessionInfo } from "../lib/api";
import { usePortalRuntime } from "../lib/runtime";
import { usePageMeta } from "../lib/usePageMeta";

export default function AccountsPage() {
  const { user, csrfToken, clearSession } = useAuth();
  const runtime = usePortalRuntime();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [accounts, setAccounts] = useState<AccountsResponse | null>(null);
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<AccountItem | null>(null);
  const [saving, setSaving] = useState(false);
  const [testingProvider, setTestingProvider] = useState<string | null>(null);
  const [revealedToken, setRevealedToken] = useState<string | null>(null);
  const [confirmDeleteAccount, setConfirmDeleteAccount] = useState(false);
  const [deletingAccount, setDeletingAccount] = useState(false);

  usePageMeta(
    "Linked Accounts | Twixi",
    "Connect or revoke Google Workspace OAuth, Gmail IMAP/SMTP, Groq AI, Voicebox, and browser bridge integrations."
  );

  const loadAll = async () => {
    try {
      const [acctRes, sessRes] = await Promise.all([portalApi.accounts(), portalApi.sessions()]);
      setAccounts(acctRes);
      setSessions(sessRes.sessions);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load accounts.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const oauthState = searchParams.get("oauth");
    if (oauthState === "success") {
      toast.success("Google connected with Gmail, Calendar, and Tasks scopes");
      setSearchParams({}, { replace: true });
    } else if (oauthState === "error") {
      toast.error(searchParams.get("detail") || "Google authorization failed.");
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  useEffect(() => {
    void loadAll();
  }, []);

  const handleSave = async (provider: string, data: Record<string, unknown>) => {
    if (!csrfToken) return;
    setSaving(true);
    try {
      await portalApi.linkAccount(provider, data, csrfToken);
      toast.success("Account settings saved");
      setEditing(null);
      await loadAll();
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async (provider: string) => {
    if (!csrfToken) return;
    setTestingProvider(provider);
    try {
      const res = await portalApi.testAccount(provider, csrfToken);
      if (res.test_status === "ok" || res.test_status === "preview") {
        toast.success(res.test_detail);
      } else {
        toast.error(res.test_detail);
      }
      await loadAll();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Test failed.");
    } finally {
      setTestingProvider(null);
    }
  };

  const handleUnlink = async (acct: AccountItem) => {
    if (!csrfToken) return;
    try {
      await portalApi.unlinkAccount(acct.provider, csrfToken);
      toast.success(`Disconnected ${acct.name}`);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not disconnect.");
    }
  };

  const handleRevealBridgeToken = async () => {
    if (!csrfToken) return;
    try {
      const res = await portalApi.revealBridgeToken(csrfToken);
      setRevealedToken(res.bridge_token);
      toast.success("Bridge token revealed for this view");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not reveal bridge token.");
    }
  };

  const handleRevokeSession = async (sessionId: string) => {
    if (!csrfToken) return;
    try {
      await portalApi.revokeSession(sessionId, csrfToken);
      toast.success("Session revoked");
      await loadAll();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not revoke session.");
    }
  };

  const handleDeleteAccount = async () => {
    if (!csrfToken) return;
    setDeletingAccount(true);
    try {
      await portalApi.deleteAccount(csrfToken);
      clearSession();
      toast.success("Portal account and linked secrets deleted.");
      navigate("/");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete portal account.");
    } finally {
      setDeletingAccount(false);
      setConfirmDeleteAccount(false);
    }
  };

  if (loading) {
    return (
      <main id="main-content" className="wrap dashboard-shell">
        <p className="body-copy">Loading accounts and sessions...</p>
      </main>
    );
  }

  return (
    <main id="main-content" className="wrap dashboard-shell">
      <div className="dashboard-header">
        <div>
          <div style={{ marginBottom: 8 }}>
            <RuntimeOriginBadge runtime={runtime} />
          </div>
          <h1 className="section-h2">Account & Integration Hub</h1>
          <p className="body-copy" style={{ marginTop: 4 }}>
            Manage your Twixi sessions, view logged-in accounts, and connect new services.
          </p>
        </div>

        <nav className="subnav-tabs" aria-label="Dashboard sections">
          <Link className="subnav-tab" to="/dashboard">
            Overview
          </Link>
          <Link className="subnav-tab" to="/dashboard/accounts" aria-current="page">
            Connected & Linkable Accounts
          </Link>
        </nav>
      </div>

      <section className="panel-card" style={{ marginBottom: 24 }} aria-label="Twixi account and active sessions">
        <div className="account-card-head">
          <div>
            <h2 className="section-h3">Twixi Account & Active Sessions</h2>
            <p className="body-copy" style={{ fontSize: "0.9375rem", marginTop: 4 }}>
              Logged in as <strong>{user?.display_name}</strong> ({user?.email})
            </p>
          </div>
          <span className="status-badge status-connected">
            {user?.is_owner ? "Desktop Owner" : "Portal Member"}
          </span>
        </div>

        <ul className="simple-list">
          {sessions.map((sess) => (
            <li key={sess.session_id} className="simple-list-item">
              <div>
                <div style={{ fontWeight: 600, fontSize: "0.9375rem" }}>
                  {sess.is_current ? "Current browser session" : "Signed-in browser session"}
                </div>
                <div style={{ fontSize: "0.84rem", color: "var(--ink-muted)" }}>
                  {sess.user_agent ? sess.user_agent.slice(0, 72) : "Local browser"}
                </div>
              </div>
              {sess.is_current ? (
                <span className="status-badge status-connected">Active now</span>
              ) : (
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  onClick={() => handleRevokeSession(sess.session_id)}
                >
                  <Trash2 size={14} aria-hidden="true" />
                  <span>Revoke</span>
                </button>
              )}
            </li>
          ))}
        </ul>
      </section>

      <section style={{ marginBottom: 32 }} aria-label="Currently connected accounts">
        <div style={{ marginBottom: 14 }}>
          <h2 className="section-h3">Logged-in & Connected Accounts ({accounts?.connected.length ?? 0})</h2>
          <p className="body-copy" style={{ fontSize: "0.9375rem", marginTop: 4 }}>
            Secrets remain redacted at rest. Use Test connection to verify live reachability.
          </p>
        </div>

        {accounts && accounts.connected.length === 0 ? (
          <div className="panel-card">
            <p className="body-copy">
              No external accounts are linked yet. Choose any integration below to connect it.
            </p>
          </div>
        ) : (
          <div className="accounts-grid">
            {accounts?.connected.map((acct) => (
              <article key={acct.provider} className="account-row-card">
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  <div className="account-card-head">
                    <div>
                      <h3 className="section-h3">{acct.name}</h3>
                      <div style={{ fontSize: "0.875rem", color: "var(--ink-muted)", marginTop: 2 }}>
                        {acct.account_label}
                        {acct.secret_hint ? ` (${acct.secret_hint})` : ""}
                      </div>
                    </div>
                    <span className={`status-badge ${acct.is_preview ? "status-preview" : "status-connected"}`}>
                      <CheckCircle2 size={14} aria-hidden="true" />
                      <span>{acct.is_preview ? "Preview saved" : "Connected"}</span>
                    </span>
                  </div>

                  <p className="body-copy" style={{ fontSize: "0.9375rem" }}>
                    {acct.summary}
                  </p>

                  {acct.test_detail && (
                    <div
                      style={{
                        fontSize: "0.875rem",
                        padding: "8px 12px",
                        borderRadius: "var(--radius-sm)",
                        backgroundColor: "var(--bg-canvas)",
                        border: "1px solid var(--border-hairline)",
                      }}
                    >
                      Last check: {acct.test_detail}
                    </div>
                  )}

                  {acct.provider === "browser_bridge" && revealedToken && (
                    <div className="cli-snippet">
                      <code>{revealedToken}</code>
                    </div>
                  )}
                </div>

                <div className="account-actions">
                  {acct.supports_live_test && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={testingProvider === acct.provider}
                      onClick={() => handleTest(acct.provider)}
                    >
                      <PlugZap size={14} aria-hidden="true" />
                      <span>
                        {testingProvider === acct.provider ? "Testing..." : "Test connection"}
                      </span>
                    </button>
                  )}

                  {acct.provider === "google_workspace" && acct.oauth_configured ? (
                    <a
                      className="btn btn-secondary btn-sm"
                      href="/api/accounts/google_workspace/oauth/start"
                    >
                      Reconnect Google
                    </a>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => setEditing(acct)}
                    >
                      Configure
                    </button>
                  )}

                  {acct.provider === "browser_bridge" && user?.is_owner && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={handleRevealBridgeToken}
                    >
                      <KeyRound size={14} aria-hidden="true" />
                      <span>Reveal token</span>
                    </button>
                  )}

                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={() => handleUnlink(acct)}
                  >
                    <Unlink size={14} aria-hidden="true" />
                    <span>Disconnect</span>
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section aria-label="Accounts available to link">
        <div style={{ marginBottom: 14 }}>
          <h2 className="section-h3">Available Accounts to Link ({accounts?.available.length ?? 0})</h2>
          <p className="body-copy" style={{ fontSize: "0.9375rem", marginTop: 4 }}>
            Connect additional tools or configure preview messaging channels.
          </p>
        </div>

        <div className="accounts-grid">
          {accounts?.available.map((acct) => (
            <article key={acct.provider} className="account-row-card">
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <div className="account-card-head">
                  <div>
                    <h3 className="section-h3">{acct.name}</h3>
                    <div style={{ fontSize: "0.875rem", color: "var(--ink-muted)", marginTop: 2 }}>
                      {acct.category}
                    </div>
                  </div>
                  <span className={`status-badge ${acct.is_preview ? "status-preview" : "status-neutral"}`}>
                    {acct.badge || "Not linked"}
                  </span>
                </div>
                <p className="body-copy" style={{ fontSize: "0.9375rem" }}>
                  {acct.summary}
                </p>
              </div>

              <div className="account-actions">
                {acct.provider === "google_workspace" && acct.oauth_configured ? (
                  <a
                    className="btn btn-primary btn-sm"
                    href="/api/accounts/google_workspace/oauth/start"
                  >
                    <Link2 size={14} aria-hidden="true" />
                    <span>Continue with Google</span>
                  </a>
                ) : (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => setEditing(acct)}
                  >
                    <Link2 size={14} aria-hidden="true" />
                    <span>{acct.is_preview ? "Set up preview" : "Connect account"}</span>
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      </section>

      <section
        className="panel-card"
        style={{ marginTop: 32 }}
        aria-label="Delete Twixi portal account"
      >
        <div className="account-card-head">
          <div>
            <h2 className="section-h3">Delete Portal Account &amp; Linked Data</h2>
            <p className="body-copy" style={{ fontSize: "0.9375rem", marginTop: 4 }}>
              Permanently deletes your portal user, active sessions, stored credentials, and
              revokes any connected Google OAuth token. Your local Fedora MemoryOS files are not
              removed.
            </p>
          </div>
          {!confirmDeleteAccount && (
            <button
              type="button"
              className="btn btn-danger btn-sm"
              onClick={() => setConfirmDeleteAccount(true)}
            >
              <Trash2 size={14} aria-hidden="true" />
              <span>Delete portal account</span>
            </button>
          )}
        </div>

        {confirmDeleteAccount && (
          <div className="danger-box" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <p className="body-copy" style={{ fontSize: "0.9rem", color: "var(--status-error)" }}>
              Confirm permanent deletion of <strong>{user?.email}</strong>? This cannot be undone.
            </p>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                disabled={deletingAccount}
                onClick={handleDeleteAccount}
              >
                {deletingAccount ? "Deleting..." : "Confirm permanent deletion"}
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={deletingAccount}
                onClick={() => setConfirmDeleteAccount(false)}
              >
                Cancel
              </button>
            </div>
          </div>
        )}
      </section>

      <AccountConnectModal
        account={editing}
        saving={saving}
        onClose={() => setEditing(null)}
        onSave={handleSave}
      />
    </main>
  );
}
