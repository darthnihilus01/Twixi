import { Link } from "react-router-dom";
import { usePageMeta } from "../lib/usePageMeta";

export default function NotFoundPage() {
  usePageMeta("Page Not Found | Twixi", "The requested Twixi portal page could not be found.");

  return (
    <main id="main-content" className="wrap notfound-shell">
      <div className="panel-card notfound-card">
        <img
          src="/clay-assets/frames/error_0.png"
          alt="Twixi mascot looking confused"
          width={96}
          height={96}
          style={{ marginInline: "auto" }}
        />
        <span className="tier-tag" style={{ marginInline: "auto" }}>
          404 · Not Found
        </span>
        <h1 className="section-h2">That route does not exist on Twixi.</h1>
        <p className="body-copy" style={{ marginInline: "auto" }}>
          Check the address or head back to the home page, setup docs, or privacy policy.
        </p>
        <div className="hero-cta-row" style={{ justifyContent: "center" }}>
          <Link className="btn btn-primary" to="/">
            Go to Home
          </Link>
          <Link className="btn btn-secondary" to="/docs">
            Setup Docs
          </Link>
          <Link className="btn btn-ghost" to="/privacy">
            Privacy Policy
          </Link>
        </div>
      </div>
    </main>
  );
}
