import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { SITE_CONFIG } from "../data/siteConfig";

export function Footer() {
  const { user } = useAuth();

  return (
    <footer className="site-footer">
      <div className="wrap footer-grid">
        <div className="footer-brand-col">
          <Link className="brand-link" to="/">
            <img
              src="/clay-assets/frames/idle_0.png"
              alt="Twixi mascot"
              className="brand-mark"
              width={30}
              height={30}
            />
            <span>{SITE_CONFIG.appName}</span>
          </Link>
          <p className="body-copy" style={{ fontSize: "0.9375rem" }}>
            Personal desktop AI companion for Fedora and GNOME Wayland, with an Account Hub for
            Google Workspace, Groq, and local bridges.
          </p>
          <p className="footer-meta">
            Domain: <code>{SITE_CONFIG.domain}</code> · Contact:{" "}
            <a className="inline-link" href={`mailto:${SITE_CONFIG.supportEmail}`}>
              {SITE_CONFIG.supportEmail}
            </a>
          </p>
        </div>

        <div className="footer-col">
          <h2 className="footer-heading">Product</h2>
          <ul className="footer-list">
            <li>
              <Link to="/">Home</Link>
            </li>
            <li>
              <Link to="/docs">Setup &amp; Docs</Link>
            </li>
            <li>
              <Link to={user ? "/dashboard" : "/login"}>
                {user ? "Dashboard" : "Log in"}
              </Link>
            </li>
            <li>
              <Link to={user ? "/dashboard/accounts" : "/signup"}>
                {user ? "Linked Accounts" : "Create account"}
              </Link>
            </li>
          </ul>
        </div>

        <div className="footer-col">
          <h2 className="footer-heading">Trust &amp; Legal</h2>
          <ul className="footer-list">
            <li>
              <Link to="/privacy">Privacy Policy</Link>
            </li>
            <li>
              <Link to="/terms">Terms of Service</Link>
            </li>
            <li>
              <Link to="/privacy#google-oauth">Google API Limited Use</Link>
            </li>
            <li>
              <Link to="/support">Support &amp; Data Deletion</Link>
            </li>
          </ul>
        </div>
      </div>
    </footer>
  );
}
