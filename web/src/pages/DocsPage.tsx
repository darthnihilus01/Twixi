import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { Check, Copy, Globe, HardDrive, Terminal } from "lucide-react";
import { toast } from "sonner";
import { GOOGLE_SCOPES, MASCOT_FRAMES, SITE_CONFIG } from "../data/siteConfig";
import { usePageMeta } from "../lib/usePageMeta";

gsap.registerPlugin(useGSAP);

interface CopySnippetProps {
  label: string;
  command: string;
}

function CopySnippet({ label, command }: CopySnippetProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
      toast.success(`Copied ${label}`);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error("Could not copy to clipboard.");
    }
  };

  return (
    <div className="cli-block">
      <div className="cli-block-head">
        <span className="cli-block-label">{label}</span>
        <button type="button" className="btn btn-secondary btn-sm" onClick={handleCopy}>
          {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
          <span>{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>
      <pre className="cli-pre">
        <code>{command}</code>
      </pre>
    </div>
  );
}

export default function DocsPage() {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const [mode, setMode] = useState<"local" | "hosted">("local");

  usePageMeta(
    "Setup & Architecture Docs | Twixi",
    "Install the Twixi Fedora daemon, GNOME Shell corner mascot, Chrome/Firefox context bridge, and Google Workspace OAuth."
  );

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.from(".docs-enter", {
          y: 16,
          duration: 0.55,
          stagger: 0.07,
          ease: "power3.out",
          clearProps: "transform",
        });
      });
      return () => mm.revert();
    },
    { scope: rootRef }
  );

  return (
    <div ref={rootRef}>
      <main id="main-content" className="wrap docs-shell">
        <header className="legal-header docs-enter">
          <div className="platform-pill">
            <Terminal size={15} aria-hidden="true" />
            <span>Fedora 40+ · GNOME Shell 46–50 Wayland</span>
          </div>
          <h1 className="display-h1" style={{ maxWidth: "20ch" }}>
            Setup &amp; Architecture
          </h1>
          <p className="lead-copy">
            Run Twixi on your Fedora workstation with local voice and MemoryOS, or connect cloud
            accounts online through <code>{SITE_CONFIG.domain}</code>.
          </p>
        </header>

        <section className="docs-section docs-enter" aria-labelledby="mode-heading">
          <div className="section-header-row" style={{ marginBottom: 20 }}>
            <div>
              <h2 id="mode-heading" className="section-h2">
                1. Choose how you run the portal
              </h2>
              <p className="body-copy" style={{ marginTop: 6 }}>
                Both surfaces share the same Account Hub interface, with different storage bounds.
              </p>
            </div>

            <div className="subnav-tabs" role="tablist" aria-label="Deployment mode">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "local"}
                className="subnav-tab"
                onClick={() => setMode("local")}
              >
                <HardDrive size={15} aria-hidden="true" />
                <span>Local Fedora (127.0.0.1)</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "hosted"}
                className="subnav-tab"
                onClick={() => setMode("hosted")}
              >
                <Globe size={15} aria-hidden="true" />
                <span>Hosted ({SITE_CONFIG.domain})</span>
              </button>
            </div>
          </div>

          {mode === "local" ? (
            <div className="docs-grid-2">
              <div className="panel-card">
                <h3 className="section-h3">Start the daemon &amp; local portal</h3>
                <p className="body-copy">
                  Creates <code>~/.config/twixi/config.json</code> (mode <code>0600</code>),
                  opens the Unix socket at <code>$XDG_RUNTIME_DIR/twixi.sock</code>, and serves
                  the portal on loopback port <code>8420</code>.
                </p>
                <CopySnippet
                  label="Quickstart commands"
                  command={`python3 -m twixi init-config\npython3 -m twixi daemon\npython3 -m twixi portal`}
                />
              </div>

              <div className="panel-card">
                <h3 className="section-h3">Install GNOME Shell &amp; Browser Bridge</h3>
                <p className="body-copy">
                  Link the corner mascot extension, then print your per-install{" "}
                  <code>X-Twixi-Token</code> for Chrome, Brave, or Firefox on{" "}
                  <code>127.0.0.1:17499</code>.
                </p>
                <CopySnippet
                  label="GNOME + Bridge setup"
                  command={`ln -s ~/Twixi/gnome-extension/twixi@local ~/.local/share/gnome-shell/extensions/twixi@local\ngnome-extensions enable twixi@local\npython3 -m twixi bridge-token`}
                />
              </div>
            </div>
          ) : (
            <div className="docs-grid-2">
              <div className="panel-card">
                <h3 className="section-h3">Hosted Account Hub ({SITE_CONFIG.domain})</h3>
                <p className="body-copy">
                  Runs on Cloudflare Workers and Cloudflare D1 so you can sign in over HTTPS,
                  complete Google Workspace OAuth, and verify API connectivity from any browser.
                </p>
                <ul className="clean-bullet-list">
                  <li>
                    Cloudflare D1 stores your portal login, session hash, and linked OAuth/API
                    tokens.
                  </li>
                  <li>
                    Local desktop telemetry (MemoryOS episodes, PipeWire mic, Unix socket) remains
                    on your Fedora machine and shows offline on the hosted dashboard.
                  </li>
                </ul>
              </div>

              <div className="panel-card">
                <h3 className="section-h3">Connect Google Workspace OAuth</h3>
                <p className="body-copy">
                  Sign in to{" "}
                  <Link className="inline-link" to="/dashboard/accounts">
                    Linked Accounts
                  </Link>{" "}
                  and click <strong>Connect with Google</strong>. Review the scopes on Google&apos;s
                  consent screen and authorize Gmail, Calendar, and Tasks.
                </p>
                <div className="hero-cta-row">
                  <Link className="btn btn-primary btn-sm" to="/dashboard/accounts">
                    Open Linked Accounts
                  </Link>
                  <Link className="btn btn-secondary btn-sm" to="/privacy#google-oauth">
                    Inspect Google Scopes
                  </Link>
                </div>
              </div>
            </div>
          )}
        </section>

        <section id="google-oauth" className="docs-section">
          <div className="section-header-row" style={{ marginBottom: 20 }}>
            <div>
              <h2 className="section-h2">2. Google OAuth scopes &amp; triggers</h2>
              <p className="body-copy" style={{ marginTop: 6 }}>
                Every permission is scoped to explicit user requests. See the{" "}
                <Link className="inline-link" to="/privacy#google-oauth">
                  Privacy Policy
                </Link>{" "}
                for full Limited Use commitments.
              </p>
            </div>
          </div>

          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Permission</th>
                  <th>Access</th>
                  <th>What Twixi Does</th>
                </tr>
              </thead>
              <tbody>
                {GOOGLE_SCOPES.map((s) => (
                  <tr key={s.scope}>
                    <td>
                      <strong>{s.label}</strong>
                      <div className="scope-code">
                        <code>{s.scope}</code>
                      </div>
                    </td>
                    <td>
                      <span className="status-badge status-neutral">{s.accessLevel}</span>
                    </td>
                    <td>{s.purpose}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="docs-section">
          <div className="section-header-row" style={{ marginBottom: 20 }}>
            <div>
              <h2 className="section-h2">3. Corner mascot states</h2>
              <p className="body-copy" style={{ marginTop: 6 }}>
                The GNOME Shell corner orb reflects Twixi&apos;s exact background job state so
                approval requests never interrupt your typing focus.
              </p>
            </div>
          </div>

          <div className="mascot-docs-grid">
            {MASCOT_FRAMES.map((frame) => (
              <div key={frame.key} className="mascot-docs-card">
                <img src={frame.src} alt={`Twixi ${frame.label} state`} width={64} height={64} />
                <div>
                  <div style={{ fontWeight: 700, fontSize: "0.9375rem" }}>{frame.label}</div>
                  <p className="body-copy" style={{ fontSize: "0.875rem", marginTop: 4 }}>
                    {frame.desc}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
