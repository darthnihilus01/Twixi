import { Link } from "react-router-dom";
import { FileText } from "lucide-react";
import { RuntimeOriginBadge } from "../components/RuntimeOriginBadge";
import { SITE_CONFIG } from "../data/siteConfig";
import { usePortalRuntime } from "../lib/runtime";
import { usePageMeta } from "../lib/usePageMeta";

export default function TermsPage() {
  const runtime = usePortalRuntime();

  usePageMeta(
    "Terms of Service | Twixi",
    "Terms governing use of the Twixi Web Portal at twixi.deeeznuts.me and the local Twixi Fedora desktop companion."
  );

  return (
    <main id="main-content" className="wrap legal-shell">
      <div className="legal-header">
        <div className="platform-pill">
          <FileText size={15} aria-hidden="true" />
          <span>Effective {SITE_CONFIG.effectiveDate}</span>
        </div>
        <h1 className="display-h1" style={{ maxWidth: "22ch" }}>
          Terms of Service
        </h1>
        <p className="lead-copy">
          These terms govern your access to the Twixi Web Portal at{" "}
          <code>{SITE_CONFIG.domain}</code> and your use of connected integrations with the Twixi
          desktop companion.
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
          <RuntimeOriginBadge runtime={runtime} />
        </div>
      </div>

      <div className="legal-layout">
        <aside className="legal-toc" aria-label="Terms of service sections">
          <div className="panel-card">
            <h2 className="section-h3">On this page</h2>
            <nav className="toc-links">
              <a href="#acceptance">1. Acceptance &amp; Scope</a>
              <a href="#accounts">2. Accounts &amp; Credentials</a>
              <a href="#google-actions">3. Connected Accounts &amp; Outbound Actions</a>
              <a href="#acceptable-use">4. Acceptable Use</a>
              <a href="#local-software">5. Local Companion Software</a>
              <a href="#disclaimers">6. Disclaimers &amp; Liability</a>
              <a href="#termination">7. Termination &amp; Contact</a>
            </nav>
          </div>
        </aside>

        <article className="legal-prose">
          <section id="acceptance" className="legal-section">
            <h2 className="section-h2">1. Acceptance &amp; Scope</h2>
            <p className="body-copy">
              By creating an account on <code>{SITE_CONFIG.domain}</code> or connecting third-party
              services through the Twixi Account Hub, you agree to these Terms of Service and our{" "}
              <Link className="inline-link" to="/privacy">
                Privacy Policy
              </Link>
              .
            </p>
          </section>

          <section id="accounts" className="legal-section">
            <h2 className="section-h2">2. Accounts &amp; Credentials</h2>
            <ul className="clean-bullet-list">
              <li>
                You are responsible for maintaining the confidentiality of your portal password and
                any third-party API keys (such as Groq API keys or Gmail app passwords) you link.
              </li>
              <li>
                You must provide an accurate email address when creating a portal login and notify{" "}
                <a className="inline-link" href={`mailto:${SITE_CONFIG.supportEmail}`}>
                  {SITE_CONFIG.supportEmail}
                </a>{" "}
                if you suspect unauthorized access.
              </li>
              <li>
                You can revoke active login sessions or permanently delete your portal account at
                any time from{" "}
                <Link className="inline-link" to="/dashboard/accounts">
                  Linked Accounts
                </Link>
                .
              </li>
            </ul>
          </section>

          <section id="google-actions" className="legal-section">
            <h2 className="section-h2">3. Connected Accounts &amp; Outbound Actions</h2>
            <p className="body-copy">
              Twixi connects to Google Workspace (Gmail, Calendar, Tasks) and SMTP/IMAP email
              accounts only when you authorize them. You retain full responsibility for:
            </p>
            <ul className="clean-bullet-list">
              <li>
                Emails, links, calendar events, and tasks created or sent as a result of your voice
                or text commands (including when background send is enabled via{" "}
                <code>email_require_approval: false</code> or <code>gmail.send</code>).
              </li>
              <li>
                Verifying recipient addresses in your saved contacts before issuing sharing
                commands.
              </li>
              <li>
                Complying with Google&apos;s terms and the policies of any connected email or AI
                provider.
              </li>
            </ul>
          </section>

          <section id="acceptable-use" className="legal-section">
            <h2 className="section-h2">4. Acceptable Use</h2>
            <p className="body-copy">You agree not to use the Twixi portal to:</p>
            <ul className="clean-bullet-list">
              <li>Send spam, phishing messages, or unsolicited bulk email via linked accounts.</li>
              <li>
                Probe, disrupt, or bypass authentication, CSRF, or origin checks on{" "}
                <code>{SITE_CONFIG.domain}</code>.
              </li>
              <li>
                Use linked integrations in violation of applicable law or third-party service
                restrictions.
              </li>
            </ul>
          </section>

          <section id="local-software" className="legal-section">
            <h2 className="section-h2">5. Local Companion Software</h2>
            <p className="body-copy">
              The Twixi desktop daemon, GNOME Shell extension, and browser context bridge execute
              locally on your Fedora workstation. Local files, MemoryOS databases, and shell or file
              approval actions are governed by your local system configuration and permissions.
            </p>
          </section>

          <section id="disclaimers" className="legal-section">
            <h2 className="section-h2">6. Disclaimers &amp; Liability</h2>
            <p className="body-copy">
              Twixi is provided on an &ldquo;as is&rdquo; and &ldquo;as available&rdquo; basis
              without warranties of uninterrupted uptime, error-free voice transcription, or
              guaranteed delivery of third-party API requests. To the fullest extent permitted by
              applicable law, the operator of <code>{SITE_CONFIG.domain}</code> is not liable for
              indirect, incidental, or consequential damages arising from your use of the portal or
              local desktop companion.
            </p>
          </section>

          <section id="termination" className="legal-section">
            <h2 className="section-h2">7. Termination &amp; Contact</h2>
            <p className="body-copy">
              We may suspend or terminate hosted portal accounts that violate Section 4. You may
              stop using Twixi and delete your account at any time. Questions about these terms may
              be sent to{" "}
              <a className="inline-link" href={`mailto:${SITE_CONFIG.supportEmail}`}>
                {SITE_CONFIG.supportEmail}
              </a>
              .
            </p>
          </section>
        </article>
      </div>
    </main>
  );
}
