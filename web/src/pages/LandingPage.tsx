import { Suspense, lazy, useRef } from "react";
import { Link } from "react-router-dom";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import { Calendar, CheckSquare, Cpu, Mail, Mic, ShieldAlert, ShieldCheck, Terminal } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { GOOGLE_SCOPES } from "../data/siteConfig";
import { usePageMeta } from "../lib/usePageMeta";

gsap.registerPlugin(useGSAP, ScrollTrigger);

const ClayStage3D = lazy(() => import("../components/ClayStage3D"));

const MASCOT_STATES = [
  { label: "Idle", src: "/clay-assets/frames/idle_0.png" },
  { label: "Listening", src: "/clay-assets/frames/listening_0.png" },
  { label: "Thinking", src: "/clay-assets/frames/thinking_0.png" },
  { label: "Done", src: "/clay-assets/frames/done_0.png" },
];

export default function LandingPage() {
  const { user } = useAuth();
  const rootRef = useRef<HTMLDivElement | null>(null);

  usePageMeta(
    "Twixi | Personal Desktop AI Companion",
    "Twixi is an always-on personal desktop AI companion for Fedora and GNOME Wayland with local MemoryOS, voice wake-word, and Google Workspace OAuth."
  );

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.from(".hero-stagger", {
          y: 18,
          duration: 0.65,
          stagger: 0.08,
          ease: "power3.out",
          clearProps: "transform",
        });

        gsap.utils.toArray<HTMLElement>(".scroll-lift").forEach((el) => {
          gsap.from(el, {
            y: 22,
            duration: 0.6,
            ease: "power2.out",
            clearProps: "transform",
            scrollTrigger: {
              trigger: el,
              start: "top 86%",
              once: true,
            },
          });
        });
      });
      return () => mm.revert();
    },
    { scope: rootRef }
  );

  return (
    <div ref={rootRef}>
      <main id="main-content">
        <section className="hero-section">
          <div className="wrap hero-grid">
            <div className="hero-copy">
              <div className="platform-pill hero-stagger">
                <Terminal size={15} aria-hidden="true" />
                <span>For Fedora and GNOME Wayland</span>
              </div>

              <h1 className="display-h1 hero-stagger">
                A quiet clay companion for your Linux desktop.
              </h1>

              <p className="lead-copy hero-stagger">
                Twixi listens for "hey twixi", reads your active browser tab when asked, connects
                with Gmail, Google Calendar, and Google Tasks, and remembers context locally without
                touching your active window.
              </p>

              <div className="hero-cta-row hero-stagger">
                {user ? (
                  <Link className="btn btn-primary" to="/dashboard">
                    Open your dashboard
                  </Link>
                ) : (
                  <>
                    <Link className="btn btn-primary" to="/signup">
                      Create Twixi account
                    </Link>
                    <Link className="btn btn-secondary" to="/login">
                      Sign in
                    </Link>
                  </>
                )}
                <Link className="btn btn-ghost" to="/docs">
                  Setup docs
                </Link>
              </div>

              <div className="cli-snippet hero-stagger" aria-label="Local daemon quick start">
                <code>python3 -m twixi daemon</code>
              </div>
            </div>

            <div className="hero-stagger">
              <Suspense
                fallback={
                  <div className="clay-stage-card">
                    <div className="clay-stage-viewport">
                      <img
                        src="/clay-assets/frames/idle_0.png"
                        alt="Twixi yellow clay mascot"
                        className="clay-stage-fallback"
                        width={200}
                        height={200}
                      />
                    </div>
                  </div>
                }
              >
                <ClayStage3D />
              </Suspense>
            </div>
          </div>
        </section>

        <section id="capabilities" className="band-section">
          <div className="wrap">
            <div className="section-header-row">
              <div>
                <h2 className="section-h2">Designed for real desktop work</h2>
                <p className="lead-copy" style={{ marginTop: 10 }}>
                  Every tool separates safe background reads from actions that ask for your click
                  in the corner widget.
                </p>
              </div>
            </div>

            <div className="feature-editorial-grid">
              <article className="feature-panel scroll-lift">
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <Mail size={20} aria-hidden="true" />
                  <h3 className="section-h3">Share what you are looking at</h3>
                </div>
                <p className="body-copy">
                  Say "send this to Aditya" while reading an article or watching a video. Twixi
                  pulls the active URL from its loopback browser bridge, falls back to wl-paste or
                  the focused GNOME window, resolves your contact, and sends via Gmail SMTP.
                </p>
                <div className="mascot-strip" aria-label="Twixi desktop state frames">
                  {MASCOT_STATES.map((st) => (
                    <div key={st.label} className="mascot-frame-tile">
                      <img src={st.src} alt={`Twixi ${st.label} frame`} width={56} height={56} />
                      <span>{st.label}</span>
                    </div>
                  ))}
                </div>
              </article>

              <div className="feature-stack">
                <article className="feature-panel scroll-lift">
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <Mic size={20} aria-hidden="true" />
                    <h3 className="section-h3">Local voice with zero keystroke injection</h3>
                  </div>
                  <p className="body-copy">
                    Uses PipeWire and PulseAudio silence gating with Groq Whisper or local
                    whisper-cli. Twixi never simulates keystrokes into your editor or terminal.
                  </p>
                </article>

                <article className="feature-panel scroll-lift">
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <ShieldAlert size={20} aria-hidden="true" />
                    <h3 className="section-h3">Explicit approval gates</h3>
                  </div>
                  <p className="body-copy">
                Read tools run silently in the background. File edits, deletions, and safe shell
                commands pause for your click inside the GNOME Shell bubble.
              </p>
            </article>
          </div>
        </div>
      </div>
    </section>

    <section id="google-workspace" className="band-section">
      <div className="wrap">
        <div className="section-header-row">
          <div>
            <h2 className="section-h2">Optional Google Workspace integration</h2>
            <p className="lead-copy" style={{ marginTop: 10 }}>
              Connect your Google account via OAuth 2.0 when you want Twixi to summarize unread
              Gmail, send shared links, check Calendar events, or manage Google Tasks.
            </p>
          </div>
          <Link className="btn btn-secondary btn-sm" to="/privacy#google-oauth">
            <ShieldCheck size={15} aria-hidden="true" />
            <span>Read Google data policy</span>
          </Link>
        </div>

        <div className="tier-list">
          <article className="feature-panel scroll-lift">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Mail size={20} aria-hidden="true" />
              <h3 className="section-h3">Gmail read &amp; send</h3>
            </div>
            <p className="body-copy">
              Reads unread message headers on command for inbox triage and sends emails or active
              browser links you ask Twixi to share.
            </p>
            <div className="scope-code">
              <code>gmail.readonly · gmail.send</code>
            </div>
          </article>

          <article className="feature-panel scroll-lift">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Calendar size={20} aria-hidden="true" />
              <h3 className="section-h3">Google Calendar events</h3>
            </div>
            <p className="body-copy">
              Checks upcoming schedule entries for daily briefings and creates or updates calendar
              events when you ask.
            </p>
            <div className="scope-code">
              <code>calendar.events</code>
            </div>
          </article>

          <article className="feature-panel scroll-lift">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <CheckSquare size={20} aria-hidden="true" />
              <h3 className="section-h3">Google Tasks</h3>
            </div>
            <p className="body-copy">
              Lists your task queues and adds follow-up reminders directly into Google Tasks on
              explicit request.
            </p>
            <div className="scope-code">
              <code>tasks ({GOOGLE_SCOPES.length} scope groups total)</code>
            </div>
          </article>
        </div>
      </div>
    </section>

    <section id="memoryos" className="band-section band-dark">
      <div className="wrap">
        <div className="section-header-row">
          <div>
            <h2 className="section-h2">Three-tier local MemoryOS</h2>
            <p className="lead-copy" style={{ marginTop: 10 }}>
              Stored in SQLite on your own machine with FTS5 full-text search and zero cloud
              history lock-in.
            </p>
          </div>
          <Cpu size={28} aria-hidden="true" style={{ color: "var(--accent-clay)" }} />
        </div>

        <div className="tier-list">
          <div className="tier-block scroll-lift">
            <span className="tier-tag">STM</span>
            <h3 className="section-h3">Short-Term Memory</h3>
            <p className="body-copy">
              Fixed-capacity FIFO window holding the latest seven dialogue turns and context
              chains before migrating older turns downward.
            </p>
          </div>

          <div className="tier-block scroll-lift">
            <span className="tier-tag">MTM</span>
            <h3 className="section-h3">Mid-Term Topic Segments</h3>
            <p className="body-copy">
              Groups related turns by cosine similarity and keyword Jaccard score, evicting
              coldest topics by heat rather than raw age.
            </p>
          </div>

          <div className="tier-block scroll-lift">
            <span className="tier-tag">LPM</span>
            <h3 className="section-h3">Long-Term Personal KB</h3>
            <p className="body-copy">
              Promotes high-heat facts, preferences, and saved contacts into durable local
              knowledge for future daily briefings and intent routing.
            </p>
          </div>
        </div>
      </div>
    </section>

    <section id="accounts-preview" className="band-section">
      <div className="wrap">
        <div className="feature-editorial-grid" style={{ alignItems: "center" }}>
          <div className="scroll-lift" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <h2 className="section-h2">One hub for your logged-in and linkable accounts</h2>
            <p className="body-copy">
              Sign into the Twixi portal to inspect connected Google Workspace, Gmail IMAP/SMTP,
              Groq, Voicebox, GitHub CLI, and browser bridge pairings, and revoke or delete stored
              tokens anytime.
            </p>
            <div className="hero-cta-row">
              <Link className="btn btn-dark" to={user ? "/dashboard/accounts" : "/signup"}>
                {user ? "Manage linked accounts" : "Create account and link services"}
              </Link>
              <Link className="btn btn-secondary" to="/docs">
                Architecture &amp; setup
              </Link>
            </div>
          </div>

          <div className="panel-card scroll-lift">
            <div className="account-card-head">
              <h3 className="section-h3">Supported integrations</h3>
              <span className="status-badge status-connected">Redacted secrets</span>
            </div>
            <ul className="simple-list">
              <li className="simple-list-item">
                <span>Google Workspace OAuth</span>
                <span className="status-badge status-connected">Gmail · Calendar · Tasks</span>
              </li>
              <li className="simple-list-item">
                <span>Gmail / IMAP &amp; SMTP</span>
                <span className="status-badge status-connected">Email triage &amp; send</span>
              </li>
              <li className="simple-list-item">
                <span>Groq AI &amp; Whisper</span>
                <span className="status-badge status-connected">Voice &amp; routing</span>
              </li>
              <li className="simple-list-item">
                <span>Browser Context Bridge</span>
                <span className="status-badge status-connected">127.0.0.1:17499</span>
              </li>
              <li className="simple-list-item">
                <span>WhatsApp &amp; Telegram</span>
                <span className="status-badge status-preview">Channel Preview</span>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </section>
  </main>
</div>
  );
}
