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

export default function LoginPage() {
  const { setSession } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const runtime = usePortalRuntime();

  usePageMeta(
    "Log In | Twixi",
    "Sign in to the Twixi Web Portal to inspect your companion status and manage connected Google, Groq, and desktop integrations."
  );

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const oauthState = searchParams.get("oauth");
    if (oauthState === "error") {
      setError(searchParams.get("detail") || "Google sign-in failed.");
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const res = await portalApi.login(email.trim(), password);
      setSession(res.user, res.csrf_token);
      toast.success(`Welcome back, ${res.user.display_name}`);
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main id="main-content" className="auth-shell">
      <aside className="auth-aside">
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <img
            src="/clay-assets/frames/idle_0.png"
            alt="Twixi yellow clay mascot"
            width={56}
            height={56}
          />
          <div>
            <h1 className="section-h3">Twixi Portal</h1>
            <p className="body-copy">Companion control &amp; account hub</p>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <RuntimeOriginBadge runtime={runtime} />
          <h2 className="section-h2">Check your desktop status and linked accounts.</h2>
          <p className="body-copy">{runtime.storageNote}</p>
        </div>

        <p className="body-copy" style={{ fontSize: "0.875rem" }}>
          New to Twixi?{" "}
          <Link to="/signup" style={{ textDecoration: "underline", color: "var(--ink-primary)" }}>
            Create an account
          </Link>{" "}
          ·{" "}
          <Link to="/privacy" style={{ textDecoration: "underline", color: "var(--ink-primary)" }}>
            Privacy Policy
          </Link>
        </p>
      </aside>

      <section className="auth-main" aria-label="Sign in form">
        <div className="auth-card">
          <div>
            <h2 className="section-h2" style={{ fontSize: "1.8rem" }}>
              Log in to Twixi
            </h2>
            <p className="body-copy" style={{ marginTop: 6 }}>
              Sign in with Google or your portal email and password.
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
              <label className="form-label" htmlFor="login-email">
                Email address
              </label>
              <input
                id="login-email"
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
              <label className="form-label" htmlFor="login-password">
                Password
              </label>
              <div className="input-with-action">
                <input
                  id="login-password"
                  className="form-input"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  placeholder="Enter your password"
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
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>

          <p className="body-copy" style={{ fontSize: "0.875rem" }}>
            Need an account?{" "}
            <Link
              to="/signup"
              style={{ fontWeight: 600, textDecoration: "underline", color: "var(--ink-primary)" }}
            >
              Sign up
            </Link>{" "}
            ·{" "}
            <Link to="/terms" style={{ textDecoration: "underline", color: "var(--ink-primary)" }}>
              Terms
            </Link>
          </p>
        </div>
      </section>
    </main>
  );
}
