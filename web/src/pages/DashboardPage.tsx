import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Activity, Brain, Link2, RefreshCw, Users } from "lucide-react";
import { toast } from "sonner";
import { RuntimeOriginBadge } from "../components/RuntimeOriginBadge";
import { useAuth } from "../context/AuthContext";
import { DashboardResponse, portalApi } from "../lib/api";
import { usePortalRuntime } from "../lib/runtime";
import { usePageMeta } from "../lib/usePageMeta";

const STATE_FRAME: Record<string, string> = {
  idle: "/clay-assets/frames/idle_0.png",
  listening: "/clay-assets/frames/listening_0.png",
  thinking: "/clay-assets/frames/thinking_0.png",
  working: "/clay-assets/frames/working_0.png",
  needs_approval: "/clay-assets/frames/needs_approval_0.png",
  done: "/clay-assets/frames/done_0.png",
  error: "/clay-assets/frames/error_0.png",
  offline: "/clay-assets/frames/idle_0.png",
};

export default function DashboardPage() {
  const { user } = useAuth();
  const runtime = usePortalRuntime();
  const [searchParams, setSearchParams] = useSearchParams();
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  usePageMeta(
    "Dashboard | Twixi",
    "Inspect Twixi desktop companion status, MemoryOS tiers, and connected Google or local integrations."
  );

  const loadDashboard = async () => {
    setError("");
    try {
      const res = await portalApi.dashboard();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load dashboard.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (searchParams.get("oauth") === "success") {
      toast.success("Signed in with Google and connected Gmail, Calendar, and Tasks");
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  useEffect(() => {
    void loadDashboard();
  }, []);

  if (loading) {
    return (
      <main id="main-content" className="wrap dashboard-shell">
        <p className="body-copy">Loading Twixi dashboard...</p>
      </main>
    );
  }

  if (error || !data) {
    return (
      <main id="main-content" className="wrap dashboard-shell">
        <div className="error-banner" role="alert">
          {error || "Dashboard unavailable."}
        </div>
      </main>
    );
  }

  const stateImg = STATE_FRAME[data.companion.state] || STATE_FRAME.offline;

  return (
    <main id="main-content" className="wrap dashboard-shell">
      <div className="dashboard-header">
        <div>
          <div style={{ marginBottom: 8 }}>
            <RuntimeOriginBadge runtime={runtime} />
          </div>
          <h1 className="section-h2">Welcome, {user?.display_name || data.user.display_name}</h1>
          <p className="body-copy" style={{ marginTop: 4 }}>
            Signed in as {data.user.email} ({data.user.is_owner ? "Desktop owner" : "Portal member"})
          </p>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
          <nav className="subnav-tabs" aria-label="Dashboard sections">
            <Link className="subnav-tab" to="/dashboard" aria-current="page">
              Overview
            </Link>
            <Link className="subnav-tab" to="/dashboard/accounts">
              Connected & Linkable Accounts
            </Link>
          </nav>

          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              void loadDashboard();
              toast.success("Refreshed companion status");
            }}
          >
            <RefreshCw size={15} aria-hidden="true" />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      <div className="dashboard-grid">
        <section className="panel-card col-span-7" aria-label="Twixi companion status">
          <div className="account-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <img
                src={stateImg}
                alt={`Twixi companion ${data.companion.state} state`}
                width={52}
                height={52}
              />
              <div>
                <h2 className="section-h3">Desktop Companion</h2>
                <p className="body-copy" style={{ fontSize: "0.9375rem" }}>
                  {data.companion.platform}
                </p>
              </div>
            </div>
            <span
              className={`status-badge ${data.companion.online ? "status-connected" : "status-neutral"}`}
            >
              <Activity size={14} aria-hidden="true" />
              <span>
                {data.companion.online
                  ? `Online (${data.companion.state})`
                  : runtime.mode === "edge"
                    ? "Local on Fedora"
                    : "Daemon offline"}
              </span>
            </span>
          </div>

          {!data.companion.online && (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {runtime.mode === "edge" && (
                <p className="body-copy" style={{ fontSize: "0.9rem" }}>
                  Live daemon state and MemoryOS live on your Fedora workstation. Run{" "}
                  <code>python3 -m twixi portal</code> locally on <code>127.0.0.1:8420</code> to
                  view them.
                </p>
              )}
              <div className="cli-snippet">
                <code>python3 -m twixi daemon</code>
              </div>
            </div>
          )}

          <div className="stat-row">
            <div className="stat-cell">
              <span className="stat-value">{data.companion.wake_word}</span>
              <span className="stat-label">Wake phrase</span>
            </div>
            <div className="stat-cell">
              <span className="stat-value">
                {data.companion.online ? (data.companion.voice_enabled ? "On" : "Muted") : "Stopped"}
              </span>
              <span className="stat-label">Voice listener</span>
            </div>
            <div className="stat-cell">
              <span className="stat-value">{data.companion.ipc_clients}</span>
              <span className="stat-label">GNOME overlays</span>
            </div>
          </div>
        </section>

        <section className="panel-card col-span-5" aria-label="MemoryOS summary">
          <div className="account-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Brain size={20} aria-hidden="true" />
              <h2 className="section-h3">MemoryOS & Data</h2>
            </div>
            <span className="status-badge status-neutral">
              {data.memory.initialized ? "SQLite FTS5 active" : "No local DB yet"}
            </span>
          </div>

          <div className="stat-row">
            <div className="stat-cell">
              <span className="stat-value">{data.memory.stm_pages}</span>
              <span className="stat-label">STM pages</span>
            </div>
            <div className="stat-cell">
              <span className="stat-value">{data.memory.mtm_segments}</span>
              <span className="stat-label">MTM topics</span>
            </div>
            <div className="stat-cell">
              <span className="stat-value">{data.memory.lpm_kb}</span>
              <span className="stat-label">LPM facts</span>
            </div>
          </div>

          <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.9375rem" }}>
            <span>Saved contacts: <strong>{data.memory.contacts_count}</strong></span>
            <span>Active reminders: <strong>{data.memory.reminders_count}</strong></span>
          </div>
        </section>

        <section className="panel-card col-span-12" aria-label="Logged in and linkable accounts overview">
          <div className="account-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Link2 size={20} aria-hidden="true" />
              <div>
                <h2 className="section-h3">Accounts Logged In & Ready to Link</h2>
                <p className="body-copy" style={{ fontSize: "0.9375rem" }}>
                  {data.accounts_summary.connected_count} connected accounts and{" "}
                  {data.accounts_summary.available_count} available integrations.
                </p>
              </div>
            </div>
            <Link className="btn btn-primary btn-sm" to="/dashboard/accounts">
              Manage all accounts
            </Link>
          </div>

          <div className="accounts-grid">
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <h3 style={{ margin: 0, fontSize: "0.95rem", fontWeight: 600 }}>
                Currently logged in / connected
              </h3>
              <ul className="simple-list">
                <li className="simple-list-item">
                  <div>
                    <strong>Twixi Portal Account</strong>
                    <div style={{ fontSize: "0.875rem", color: "var(--ink-muted)" }}>
                      {data.user.email} ({data.sessions_count} active session
                      {data.sessions_count === 1 ? "" : "s"})
                    </div>
                  </div>
                  <span className="status-badge status-connected">Signed in</span>
                </li>
                {data.accounts_summary.connected.map((acct) => (
                  <li key={acct.provider} className="simple-list-item">
                    <div>
                      <strong>{acct.name}</strong>
                      <div style={{ fontSize: "0.875rem", color: "var(--ink-muted)" }}>
                        {acct.account_label || acct.category}
                        {acct.secret_hint ? ` (${acct.secret_hint})` : ""}
                      </div>
                    </div>
                    <span className="status-badge status-connected">Connected</span>
                  </li>
                ))}
              </ul>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <h3 style={{ margin: 0, fontSize: "0.95rem", fontWeight: 600 }}>
                Accounts you can link
              </h3>
              <ul className="simple-list">
                {data.accounts_summary.available.slice(0, 4).map((acct) => (
                  <li key={acct.provider} className="simple-list-item">
                    <div>
                      <strong>{acct.name}</strong>
                      <div style={{ fontSize: "0.875rem", color: "var(--ink-muted)" }}>
                        {acct.category}
                      </div>
                    </div>
                    <Link className="btn btn-secondary btn-sm" to="/dashboard/accounts">
                      {acct.is_preview ? "Preview" : "Link"}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section className="panel-card col-span-7" aria-label="Contacts and reminders">
          <div className="account-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Users size={20} aria-hidden="true" />
              <h2 className="section-h3">Contacts & Active Reminders</h2>
            </div>
          </div>

          {data.memory.contacts.length === 0 && data.memory.reminders.length === 0 ? (
            <p className="body-copy">
              No saved contacts or reminders yet. Add contacts with{" "}
              <code>python3 -m twixi contact add</code> or ask Twixi by voice.
            </p>
          ) : (
            <ul className="simple-list">
              {data.memory.contacts.map((c) => (
                <li key={`c-${c.id}`} className="simple-list-item">
                  <span>{c.name}</span>
                  <span style={{ fontSize: "0.875rem", color: "var(--ink-muted)" }}>{c.email || c.phone}</span>
                </li>
              ))}
              {data.memory.reminders.map((r) => (
                <li key={`r-${r.id}`} className="simple-list-item">
                  <span>{r.text}</span>
                  <span className="status-badge status-neutral">Reminder</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel-card col-span-5" aria-label="Recent account activity">
          <h2 className="section-h3">Recent Account Activity</h2>
          {data.recent_events.length === 0 ? (
            <p className="body-copy">No portal events recorded yet.</p>
          ) : (
            <ul className="simple-list">
              {data.recent_events.slice(0, 5).map((ev) => (
                <li key={ev.id} className="simple-list-item">
                  <div>
                    <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>{ev.detail || ev.event_type}</div>
                    <div style={{ fontSize: "0.8125rem", color: "var(--ink-muted)" }}>
                      {ev.provider || "portal"}
                    </div>
                  </div>
                  <span
                    className={`status-badge ${ev.outcome === "ok" ? "status-connected" : "status-neutral"}`}
                  >
                    {ev.outcome}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}
