import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Check, Copy, ExternalLink, LifeBuoy, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { RuntimeOriginBadge } from "../components/RuntimeOriginBadge";
import { useAuth } from "../context/AuthContext";
import { SITE_CONFIG } from "../data/siteConfig";
import { portalApi } from "../lib/api";
import { usePortalRuntime } from "../lib/runtime";
import { usePageMeta } from "../lib/usePageMeta";

export default function SupportPage() {
  const { user, csrfToken, clearSession } = useAuth();
  const runtime = usePortalRuntime();
  const navigate = useNavigate();

  const [copiedEmail, setCopiedEmail] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  usePageMeta(
    "Support & Data Deletion | Twixi",
    "Get support for Twixi, revoke Google Workspace OAuth access, or permanently delete your Twixi portal account and linked credentials."
  );

  const handleCopyEmail = async () => {
    try {
      await navigator.clipboard.writeText(SITE_CONFIG.supportEmail);
      setCopiedEmail(true);
      toast.success(`Copied ${SITE_CONFIG.supportEmail}`);
      window.setTimeout(() => setCopiedEmail(false), 1800);
    } catch {
      toast.error("Could not copy email address.");
    }
  };

  const handleDeleteAccount = async () => {
    if (!csrfToken) return;
    setDeleting(true);
    try {
      await portalApi.deleteAccount(csrfToken);
      clearSession();
      toast.success("Your Twixi portal account and linked secrets have been deleted.");
      navigate("/");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete account.");
    } finally {
      setDeleting(false);
      setConfirmDelete(false);
    }
  };

  return (
    <main id="main-content" className="wrap docs-shell">
      <header className="legal-header">
        <div className="platform-pill">
          <LifeBuoy size={15} aria-hidden="true" />
          <span>Support &amp; Data Control</span>
        </div>
        <h1 className="display-h1" style={{ maxWidth: "22ch" }}>
          Support, Revocation &amp; Deletion
        </h1>
        <p className="lead-copy">
          Reach the Twixi maintainer, disconnect Google Workspace access, or remove your portal
          account and stored tokens.
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
          <RuntimeOriginBadge runtime={runtime} />
        </div>
      </header>

      <div className="docs-grid-2" style={{ marginBottom: 40 }}>
        <section className="panel-card" aria-labelledby="contact-heading">
          <h2 id="contact-heading" className="section-h3">
            Direct Support &amp; Privacy Contact
          </h2>
          <p className="body-copy">
            For help with OAuth verification, bug reports, or manual account deletion on{" "}
            <code>{SITE_CONFIG.domain}</code>, write to:
          </p>
          <div className="cli-snippet" style={{ justifyContent: "space-between", width: "100%" }}>
            <code>{SITE_CONFIG.supportEmail}</code>
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleCopyEmail}>
              {copiedEmail ? (
                <Check size={14} aria-hidden="true" />
              ) : (
                <Copy size={14} aria-hidden="true" />
              )}
              <span>{copiedEmail ? "Copied" : "Copy"}</span>
            </button>
          </div>
          <div className="hero-cta-row">
            <a className="btn btn-primary btn-sm" href={`mailto:${SITE_CONFIG.supportEmail}`}>
              Email Support
            </a>
            <Link className="btn btn-secondary btn-sm" to="/privacy">
              Read Privacy Policy
            </Link>
          </div>
        </section>

        <section className="panel-card" aria-labelledby="revoke-heading">
          <h2 id="revoke-heading" className="section-h3">
            Revoke Google Access &amp; Delete Portal Data
          </h2>
          <ol className="clean-bullet-list" style={{ paddingLeft: 20 }}>
            <li>
              In Twixi, open{" "}
              <Link className="inline-link" to="/dashboard/accounts">
                Linked Accounts
              </Link>{" "}
              and click <strong>Disconnect</strong> on Google to wipe stored tokens and notify
              Google&apos;s revocation endpoint.
            </li>
            <li>
              You can also revoke access from{" "}
              <a
                className="inline-link"
                href={SITE_CONFIG.googlePermissionsUrl}
                target="_blank"
                rel="noreferrer"
              >
                Google Account Permissions <ExternalLink size={13} aria-hidden="true" />
              </a>
              .
            </li>
            <li>
              To erase your portal user, sessions, linked secrets, and events permanently, delete
              your portal account below or in{" "}
              <Link className="inline-link" to="/dashboard/accounts">
                Linked Accounts
              </Link>
              .
            </li>
          </ol>

          {user ? (
            <div className="danger-box">
              {!confirmDelete ? (
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  onClick={() => setConfirmDelete(true)}
                >
                  <Trash2 size={14} aria-hidden="true" />
                  <span>Delete portal account ({user.email})</span>
                </button>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  <p className="body-copy" style={{ fontSize: "0.9rem", color: "var(--status-error)" }}>
                    This permanently deletes your portal login, active sessions, linked integration
                    secrets, and Google OAuth tokens. Local Fedora files are untouched.
                  </p>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      disabled={deleting}
                      onClick={handleDeleteAccount}
                    >
                      {deleting ? "Deleting..." : "Confirm permanent deletion"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={deleting}
                      onClick={() => setConfirmDelete(false)}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="hero-cta-row">
              <Link className="btn btn-secondary btn-sm" to="/login">
                Log in to manage or delete data
              </Link>
            </div>
          )}
        </section>
      </div>

      <section className="docs-section" aria-labelledby="faq-heading">
        <h2 id="faq-heading" className="section-h2" style={{ marginBottom: 18 }}>
          Troubleshooting
        </h2>

        <div className="faq-list">
          <details className="faq-item">
            <summary>Why does the hosted dashboard show my Fedora daemon as offline?</summary>
            <p className="body-copy">
              <code>{SITE_CONFIG.domain}</code> runs on Cloudflare Workers and cannot open the
              local Unix socket (<code>$XDG_RUNTIME_DIR/twixi.sock</code>) or read{" "}
              <code>~/.local/share/twixi/memory.db</code> on your Fedora machine. Run{" "}
              <code>python3 -m twixi portal</code> and open <code>http://127.0.0.1:8420</code> to
              inspect live daemon state and MemoryOS metrics.
            </p>
          </details>

          <details className="faq-item">
            <summary>Google OAuth returned &ldquo;state mismatch&rdquo; or failed to link</summary>
            <p className="body-copy">
              Make sure cookies are enabled for <code>{SITE_CONFIG.domain}</code>, complete the
              Google consent screen within 10 minutes of clicking{" "}
              <strong>Connect with Google</strong>, and confirm you started OAuth from the same
              hostname where you signed in.
            </p>
          </details>

          <details className="faq-item">
            <summary>How do I remove local Fedora Twixi data on my computer?</summary>
            <p className="body-copy">
              Stop the daemon and remove <code>~/.config/twixi/config.json</code> and{" "}
              <code>~/.local/share/twixi/</code> (which hold <code>memory.db</code> and local{" "}
              <code>portal.db</code>).
            </p>
          </details>

          <details className="faq-item">
            <summary>GNOME Shell corner orb does not appear after enabling the extension</summary>
            <p className="body-copy">
              On GNOME Wayland, newly symlinked extensions require logging out of your GNOME
              session and logging back in once, then running{" "}
              <code>gnome-extensions enable twixi@local</code> and <code>python3 -m twixi daemon</code>.
            </p>
          </details>
        </div>
      </section>
    </main>
  );
}
