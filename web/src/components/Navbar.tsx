import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { LogOut, Menu, X } from "lucide-react";
import { useAuth } from "../context/AuthContext";

export function Navbar() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname, location.hash]);

  const handleLogout = async () => {
    setMenuOpen(false);
    await logout();
    navigate("/");
  };

  return (
    <header className="site-header">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <div className="wrap header-inner">
        <Link className="brand-link" to="/">
          <img
            src="/clay-assets/frames/idle_0.png"
            alt="Twixi yellow clay companion"
            className="brand-mark"
            width={34}
            height={34}
          />
          <span>Twixi</span>
        </Link>

        <nav className="nav-links" aria-label="Primary navigation">
          {location.pathname === "/" ? (
            <>
              <a href="#capabilities">Capabilities</a>
              <a href="#google-workspace">Google Sync</a>
              <a href="#memoryos">MemoryOS</a>
            </>
          ) : (
            <Link to="/" aria-current={location.pathname === "/" ? "page" : undefined}>
              Home
            </Link>
          )}
          <Link to="/docs" aria-current={location.pathname === "/docs" ? "page" : undefined}>
            Docs
          </Link>
          <Link to="/privacy" aria-current={location.pathname === "/privacy" ? "page" : undefined}>
            Privacy
          </Link>
          <Link to="/support" aria-current={location.pathname === "/support" ? "page" : undefined}>
            Support
          </Link>
          {user && (
            <>
              <Link
                to="/dashboard"
                aria-current={location.pathname === "/dashboard" ? "page" : undefined}
              >
                Dashboard
              </Link>
              <Link
                to="/dashboard/accounts"
                aria-current={location.pathname === "/dashboard/accounts" ? "page" : undefined}
              >
                Accounts
              </Link>
            </>
          )}
        </nav>

        <div className="header-actions">
          <div className="desktop-auth-actions">
            {user ? (
              <>
                {location.pathname !== "/dashboard" && (
                  <Link className="btn btn-primary btn-sm" to="/dashboard">
                    Dashboard
                  </Link>
                )}
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={handleLogout}
                >
                  <LogOut size={15} aria-hidden="true" />
                  <span>Sign out</span>
                </button>
              </>
            ) : (
              <>
                <Link className="btn btn-ghost btn-sm" to="/login">
                  Log in
                </Link>
                <Link className="btn btn-primary btn-sm" to="/signup">
                  Create account
                </Link>
              </>
            )}
          </div>

          <button
            type="button"
            className="mobile-menu-btn"
            aria-expanded={menuOpen}
            aria-controls="mobile-nav-drawer"
            aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
            onClick={() => setMenuOpen((prev) => !prev)}
          >
            {menuOpen ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
          </button>
        </div>
      </div>

      {menuOpen && (
        <div id="mobile-nav-drawer" className="mobile-nav-drawer">
          <div className="wrap mobile-nav-inner">
            <nav className="mobile-nav-list" aria-label="Mobile navigation">
              <Link to="/" aria-current={location.pathname === "/" ? "page" : undefined}>
                Home
              </Link>
              <Link to="/docs" aria-current={location.pathname === "/docs" ? "page" : undefined}>
                Setup &amp; Docs
              </Link>
              <Link
                to="/privacy"
                aria-current={location.pathname === "/privacy" ? "page" : undefined}
              >
                Privacy Policy
              </Link>
              <Link to="/terms" aria-current={location.pathname === "/terms" ? "page" : undefined}>
                Terms of Service
              </Link>
              <Link
                to="/support"
                aria-current={location.pathname === "/support" ? "page" : undefined}
              >
                Support &amp; Data Deletion
              </Link>
              {user && (
                <>
                  <Link
                    to="/dashboard"
                    aria-current={location.pathname === "/dashboard" ? "page" : undefined}
                  >
                    Dashboard
                  </Link>
                  <Link
                    to="/dashboard/accounts"
                    aria-current={
                      location.pathname === "/dashboard/accounts" ? "page" : undefined
                    }
                  >
                    Linked Accounts
                  </Link>
                </>
              )}
            </nav>

            <div className="mobile-auth-actions">
              {user ? (
                <button type="button" className="btn btn-secondary" onClick={handleLogout}>
                  <LogOut size={16} aria-hidden="true" />
                  <span>Sign out</span>
                </button>
              ) : (
                <>
                  <Link className="btn btn-secondary" to="/login">
                    Log in
                  </Link>
                  <Link className="btn btn-primary" to="/signup">
                    Create account
                  </Link>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </header>
  );
}
