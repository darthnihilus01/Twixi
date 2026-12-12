import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Eye, EyeOff } from "lucide-react";
import { toast } from "sonner";
import { GoogleSignInButton } from "../components/GoogleSignInButton";
import { RuntimeOriginBadge } from "../components/RuntimeOriginBadge";
import { useAuth } from "../context/AuthContext";
import { portalApi } from "../lib/api";
import { usePortalRuntime } from "../lib/runtime";
import { usePageMeta } from "../lib/usePageMeta";

export default function SignupPage() {
  const { setSession } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const runtime = usePortalRuntime();

  usePageMeta(
    "Create Account | Twixi",
    "Create a Twixi portal account to link Gmail, Google Calendar, Google Tasks, Groq AI, and your desktop bridge."
  );

  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const oauthState = searchParams.get("oauth");
    if (oauthState === "error") {
      setError(searchParams.get("detail") || "Google sign-up failed.");
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (password.trim().length < 8) {
      setError("Use at least 8 characters for your password.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await portalApi.signup(email.trim(), displayName.trim(), password);
      setSession(res.user, res.csrf_token);
      toast.success("Account created. Welcome to Twixi.");
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create account.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main id="main-content" className="auth-shell">
      <aside className="auth-aside">
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <img
            src="/clay-assets/frames/done_0.png"
            alt="Twixi clay mascot celebrating"
            width={56}
            height={56}
          />
          <div>
            <h1 className="section-h3">Twixi Onboarding</h1>
            <p className="body-copy">Fedora companion &amp; account hub</p>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <RuntimeOriginBadge runtime={runtime} />
          <h2 className="section-h2">Create your account to link Google, Groq, and your browser.</h2>
          <p className="body-copy">{runtime.storageNote}</p>
        </div>

        <p className="body-copy" style={{ fontSize: "0.875rem" }}>
          Already registered?{" "}
          <Link to="/login" style={{ textDecoration: "underline", color: "var(--ink-primary)" }}>
            Log in instead
          </Link>{" "}
          ·{" "}
          <Link to="/privacy" style={{ textDecoration: "underline", color: "var(--ink-primary)" }}>
            Privacy Policy
          </Link>
        </p>
      </aside>

      <section className="auth-main" aria-label="Sign up form">
        <div className="auth-card">
          <div>
            <h2 className="section-h2" style={{ fontSize: "1.8rem" }}>
              Create Twixi account
            </h2>
            <p className="body-copy" style={{ marginTop: 6 }}>
              Continue with Google or create a portal login with email.
            </p>
          </div>

          {error && (
            <div className="error-banner" role="alert">
              {error}
            </div>
          )}

          {runtime.googleOAuthEnabled && (
            <GoogleSignInButton label="Continue with Google" />
          )}

          <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div className="form-field">
              <label className="form-label" htmlFor="signup-name">
                Display name
              </label>
              <input
                id="signup-name"
                className="form-input"
                type="text"
                autoComplete="name"
                required
                placeholder="Tinchu"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
              />
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="signup-email">
                Email address
              </label>
              <input
                id="signup-email"
                className="form-input"
                type="email"
                autoComplete="email"
                required
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="signup-password">
                Password (8+ characters)
              </label>
              <div className="input-with-action">
                <input
                  id="signup-password"
                  className="form-input"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  required
                  minLength={8}
                  placeholder="Create a strong password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
                <button
                  type="button"
                  className="input-icon-btn"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((v) => !v)}
                >
                  {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>

            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Creating account..." : "Create account"}
            </button>
          </form>

          <p className="body-copy" style={{ fontSize: "0.875rem" }}>
            By creating an account, you agree to the{" "}
            <Link to="/terms" style={{ textDecoration: "underline", color: "var(--ink-primary)" }}>
              Terms
            </Link>{" "}
            and{" "}
            <Link to="/privacy" style={{ textDecoration: "underline", color: "var(--ink-primary)" }}>
              Privacy Policy
            </Link>
            . Already have an account?{" "}
            <Link
              to="/login"
              style={{ fontWeight: 600, textDecoration: "underline", color: "var(--ink-primary)" }}
            >
              Log in
            </Link>
          </p>
        </div>
      </section>
    </main>
  );
}
