import { Link } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { RuntimeOriginBadge } from "../components/RuntimeOriginBadge";
import { GOOGLE_LIMITED_USE_RULES, GOOGLE_SCOPES, SITE_CONFIG } from "../data/siteConfig";
import { usePortalRuntime } from "../lib/runtime";
import { usePageMeta } from "../lib/usePageMeta";

export default function PrivacyPage() {
  const runtime = usePortalRuntime();

  usePageMeta(
    "Privacy Policy | Twixi",
    "How Twixi handles local desktop data, Cloudflare D1 portal sessions, and Google Workspace OAuth scopes under the Google API Services User Data Policy."
  );

  return (
    <main id="main-content" className="wrap legal-shell">
      <div className="legal-header">
        <div className="platform-pill">
          <ShieldCheck size={15} aria-hidden="true" />
          <span>Effective {SITE_CONFIG.effectiveDate}</span>
        </div>
        <h1 className="display-h1" style={{ maxWidth: "22ch" }}>
          Twixi Privacy Policy
        </h1>
        <p className="lead-copy">
          This policy explains what data Twixi processes on your Fedora desktop, what is stored when
          you use the hosted portal at <code>{SITE_CONFIG.domain}</code>, and how Google Workspace
          data is handled under Google&apos;s Limited Use rules.
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
          <RuntimeOriginBadge runtime={runtime} />
          <span className="status-badge status-neutral">No ad trackers or data brokers</span>
        </div>
      </div>

      <div className="legal-layout">
        <aside className="legal-toc" aria-label="Privacy policy sections">
          <div className="panel-card">
            <h2 className="section-h3">On this page</h2>
            <nav className="toc-links">
              <a href="#overview">1. Overview &amp; Operator</a>
              <a href="#data-storage">2. Local vs. Hosted Data Storage</a>
              <a href="#google-oauth">3. Google API Scopes &amp; Limited Use</a>
              <a href="#processors">4. AI Models &amp; Third-Party Services</a>
              <a href="#cookies">5. Cookies &amp; Session Security</a>
              <a href="#retention">6. Retention, Revocation &amp; Deletion</a>
              <a href="#contact">7. Contact</a>
            </nav>
          </div>
        </aside>

        <article className="legal-prose">
          <section id="overview" className="legal-section">
            <h2 className="section-h2">1. Overview &amp; Operator</h2>
            <p className="body-copy">
              Twixi consists of two cooperating components: a local desktop companion daemon for
              Fedora / GNOME Wayland and a web Account Hub that runs either locally on{" "}
              <code>127.0.0.1:8420</code> or as a hosted portal at{" "}
              <code>{SITE_CONFIG.domain}</code>.
            </p>
            <p className="body-copy">
              Questions, privacy requests, or data-deletion inquiries for{" "}
              <code>{SITE_CONFIG.domain}</code> can be sent to{" "}
              <a className="inline-link" href={`mailto:${SITE_CONFIG.privacyEmail}`}>
                {SITE_CONFIG.privacyEmail}
              </a>
              .
            </p>
          </section>

          <section id="data-storage" className="legal-section">
            <h2 className="section-h2">2. Local vs. Hosted Data Storage</h2>
            <p className="body-copy">
              Because Twixi can be accessed either on your own Fedora machine or through{" "}
              <code>{SITE_CONFIG.domain}</code>, where your portal credentials live depends on which
              host you sign into:
            </p>

            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Data Category</th>
                    <th>Local Mode (<code>127.0.0.1:8420</code>)</th>
                    <th>Hosted Portal (<code>{SITE_CONFIG.domain}</code>)</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Portal account (email, display name, password hash)</td>
                    <td>Stored locally in <code>~/.local/share/twixi/portal.db</code> (scrypt hash).</td>
                    <td>Stored in Cloudflare D1 (<code>twixi-portal-db</code>, PBKDF2-SHA256 hash).</td>
                  </tr>
                  <tr>
                    <td>Login sessions &amp; CSRF tokens</td>
                    <td>Loopback HttpOnly cookie; SHA-256 token hash in local SQLite.</td>
                    <td>HTTPS HttpOnly <code>Secure</code> cookie; SHA-256 token hash in Cloudflare D1.</td>
                  </tr>
                  <tr>
                    <td>Linked integration credentials &amp; OAuth tokens</td>
                    <td>Stored in local <code>portal.db</code>; selected keys sync to <code>~/.config/twixi/config.json</code> (mode <code>0600</code>).</td>
                    <td>Stored per user in Cloudflare D1 <code>linked_accounts</code> so you can authorize and test integrations online.</td>
                  </tr>
                  <tr>
                    <td>MemoryOS episodes, contacts, reminders, voice audio</td>
                    <td>Stays on your Fedora machine in <code>~/.local/share/twixi/memory.db</code>.</td>
                    <td>Not uploaded to Cloudflare D1; desktop state stays on your Fedora machine.</td>
                  </tr>
                  <tr>
                    <td>Browser active-tab context (<code>127.0.0.1:17499</code>)</td>
                    <td>Sent only over loopback with <code>X-Twixi-Token</code> when the extension runs.</td>
                    <td>Not transmitted to <code>{SITE_CONFIG.domain}</code>.</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section id="google-oauth" className="legal-section">
            <h2 className="section-h2">3. Google API Scopes &amp; Limited Use</h2>
            <p className="body-copy">
              Connecting Google Workspace via OAuth 2.0 is optional. When you choose{" "}
              <strong>Connect with Google</strong> in the Account Hub, Twixi requests only the
              scopes listed below:
            </p>

            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Scope</th>
                    <th>Access</th>
                    <th>Why Twixi Requests It</th>
                  </tr>
                </thead>
                <tbody>
                  {GOOGLE_SCOPES.map((item) => (
                    <tr key={item.scope}>
                      <td>
                        <strong>{item.label}</strong>
                        <div className="scope-code">
                          <code>{item.scope}</code>
                        </div>
                      </td>
                      <td>
                        <span className="status-badge status-neutral">{item.accessLevel}</span>
                      </td>
                      <td>
                        {item.purpose} <span className="muted-inline">{item.trigger}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="panel-card">
              <h3 className="section-h3">Google API Services User Data Policy (Limited Use)</h3>
              <p className="body-copy">
                Twixi&apos;s use and transfer to any other app of information received from Google
                APIs adheres to the{" "}
                <a
                  className="inline-link"
                  href="https://developers.google.com/terms/api-services-user-data-policy"
                  target="_blank"
                  rel="noreferrer"
                >
                  Google API Services User Data Policy
                </a>
                , including the Limited Use requirements:
              </p>
              <ul className="clean-bullet-list">
                {GOOGLE_LIMITED_USE_RULES.map((rule) => (
                  <li key={rule}>{rule}</li>
                ))}
              </ul>
            </div>
          </section>

          <section id="processors" className="legal-section">
            <h2 className="section-h2">4. AI Models &amp; Third-Party Services</h2>
            <ul className="clean-bullet-list">
              <li>
                <strong>Cloudflare Workers &amp; D1:</strong> Serves the hosted web application and
                stores hosted portal accounts, sessions, audit logs, and linked integration records
                at <code>{SITE_CONFIG.domain}</code>.
              </li>
              <li>
                <strong>Groq AI (optional):</strong> When you enable Groq with your own API key,
                voice clips for transcription (<code>whisper-large-v3-turbo</code>) and intent
                prompts (<code>openai/gpt-oss-20b</code>) are sent to Groq&apos;s API. You can
                switch to offline <code>whisper-cli</code> and <code>local_only</code> routing in{" "}
                <code>~/.config/twixi/config.json</code>.
              </li>
              <li>
                <strong>Local Desktop Services:</strong> Voicebox TTS (<code>127.0.0.1:17493</code>),
                GitHub CLI (<code>gh</code>), and the GNOME Shell extension run strictly on your
                machine.
              </li>
            </ul>
          </section>

          <section id="cookies" className="legal-section">
            <h2 className="section-h2">5. Cookies &amp; Session Security</h2>
            <p className="body-copy">
              Twixi sets only strictly necessary functional cookies and uses zero advertising,
              cross-site tracking, or third-party analytics cookies:
            </p>
            <ul className="clean-bullet-list">
              <li>
                <code>twixi_portal_session</code> — HttpOnly, <code>SameSite=Lax</code> session
                cookie (marked <code>Secure</code> over HTTPS) valid for 7 days unless you sign out
                or revoke the session.
              </li>
              <li>
                <code>twixi_oauth_state</code> — Short-lived (10-minute) HttpOnly CSRF state cookie
                used solely during the Google OAuth callback handshake.
              </li>
            </ul>
          </section>

          <section id="retention" className="legal-section">
            <h2 className="section-h2">6. Retention, Revocation &amp; Deletion</h2>
            <p className="body-copy">
              Portal sessions expire after 7 days. Linked account tokens remain stored only while the
              integration is connected. You can revoke access or erase your data at any time:
            </p>
            <ul className="clean-bullet-list">
              <li>
                <strong>Disconnect Google inside Twixi:</strong> Open{" "}
                <Link className="inline-link" to="/dashboard/accounts">
                  Linked Accounts
                </Link>{" "}
                and click <strong>Disconnect</strong>. Twixi immediately clears the stored Google
                token record and requests token revocation at{" "}
                <code>https://oauth2.googleapis.com/revoke</code>.
              </li>
              <li>
                <strong>Revoke directly from Google:</strong> Remove Twixi anytime from{" "}
                <a
                  className="inline-link"
                  href={SITE_CONFIG.googlePermissionsUrl}
                  target="_blank"
                  rel="noreferrer"
                >
                  Google Account Permissions
                </a>
                .
              </li>
              <li>
                <strong>Delete your entire portal account:</strong> Use the{" "}
                <strong>Delete portal account</strong> button in{" "}
                <Link className="inline-link" to="/dashboard/accounts">
                  Linked Accounts
                </Link>{" "}
                (or follow the steps on{" "}
                <Link className="inline-link" to="/support">
                  Support &amp; Data Deletion
                </Link>
                ) to permanently delete your user record, sessions, linked secrets, and portal audit
                events.
              </li>
            </ul>
          </section>

          <section id="contact" className="legal-section">
            <h2 className="section-h2">7. Contact</h2>
            <p className="body-copy">
              For privacy inquiries or manual deletion assistance, email{" "}
              <a className="inline-link" href={`mailto:${SITE_CONFIG.privacyEmail}`}>
                {SITE_CONFIG.privacyEmail}
              </a>{" "}
              or visit our{" "}
              <Link className="inline-link" to="/support">
                Support page
              </Link>
              .
            </p>
          </section>
        </article>
      </div>
    </main>
  );
}
