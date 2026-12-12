# Twixi Web Portal & Google OAuth Verification Pages

* **Author:** darthnihilius01
* **Date:** 2026-12-12

## Overview

Twixi runs in two places: a local desktop AI companion and FastAPI portal on Fedora / GNOME Wayland (`127.0.0.1:8420`), and a public web portal hosted on Cloudflare Workers and D1 at `twixi.deeeznuts.me`. Right now, the web frontend only ships `/`, `/login`, `/signup`, `/dashboard`, and `/dashboard/accounts`, while any unknown path redirects back to `/`.

To pass Google OAuth Consent Screen branding and verification (which requires an Application home page, Privacy Policy, Terms of Service, a 120×120 square logo, and clear explanations for `gmail.readonly`, `gmail.send`, `calendar.events`, `tasks`, `userinfo.email`, and `userinfo.profile`), and to give users accurate documentation and self-service data controls, Twixi needs a complete set of public trust, legal, setup, support, and error pages backed by matching deletion/revocation behavior.

## Analysis

A seven-lens Goldfish review across architecture, codebase accuracy, YAGNI scope, comprehension, visual craft, implementation readiness, and inventive framing surfaced four critical issues:

1. **Auth copy contradicts the hosted Cloudflare D1 deployment:** [`LoginPage.tsx`](file:///home/tinchu/Twixi/web/src/pages/LoginPage.tsx) and [`SignupPage.tsx`](file:///home/tinchu/Twixi/web/src/pages/SignupPage.tsx) tell every visitor that sessions stay on `127.0.0.1` and credentials never leave their machine. In reality, [`worker.ts`](file:///home/tinchu/Twixi/deploy/cloudflare/src/worker.ts) serves `https://twixi.deeeznuts.me` and stores `portal_users`, `portal_sessions`, `portal_events`, and `linked_accounts.secret_blob` (including Google OAuth tokens) in Cloudflare D1 ([`schema.sql`](file:///home/tinchu/Twixi/deploy/cloudflare/schema.sql)). Keeping loopback-only claims on the hosted domain would fail Google Trust & Safety review and mislead users.
   * **Resolution:** Detect the runtime mode (`isLocalPortalHost()` plus `/api/health` `service` field `"twixi-portal"` vs `"twixi-portal-edge"`) and render a live origin badge on auth, dashboard, and privacy views so each deployment accurately describes where data lives.
2. **Homepage omits Google Workspace scopes and legal links:** [`LandingPage.tsx`](file:///home/tinchu/Twixi/web/src/pages/LandingPage.tsx) describes local Gmail SMTP/IMAP and MemoryOS, but omits Google OAuth, Google Calendar, and Google Tasks even though [`worker.ts`](file:///home/tinchu/Twixi/deploy/cloudflare/src/worker.ts) and [`providers.py`](file:///home/tinchu/Twixi/twixi/portal/providers.py) request all six scopes. It also lacks footer links to `/privacy` and `/terms`.
   * **Resolution:** Drive Google scope disclosures from one shared module (`web/src/data/siteConfig.ts`) used across `/`, `/privacy`, `/docs`, and `/dashboard/accounts`, and extract a shared [`Footer`](file:///home/tinchu/Twixi/web/src/components/Footer.tsx) across all routes.
3. **Mobile navigation and OAuth logo quality defects:** `global.css` hides `.nav-links` below `640px` without providing a mobile menu toggle, blocking phone visitors from reaching public pages from the header. Additionally, `clay_body.png` has visible white edge-alpha artifacts, whereas `frames/idle_0.png` (`160×160`) is clean.
   * **Resolution:** Add an accessible mobile navigation menu toggle in [`Navbar`](file:///home/tinchu/Twixi/web/src/components/Navbar.tsx) and generate a dedicated `120×120` PNG (`twixi-logo-120.png`) from `idle_0.png` with safe padding for Google's consent screen upload.
4. **Missing revocation and self-service account deletion endpoints:** Disconnecting `google_workspace` clears the stored row locally/in D1 without calling `https://oauth2.googleapis.com/revoke`, and neither `worker.ts` nor `twixi/portal/app.py` exposes `DELETE /api/auth/account` to back up the deletion promise in `/privacy` and `/support`.
   * **Resolution:** Add best-effort Google token revocation on `google_workspace` disconnect and a CSRF-protected `DELETE /api/auth/account` endpoint in both backends, plus an account-deletion action in `AccountsPage`.

**Ideal Final Result:** Every public visitor, mobile user, and Google OAuth reviewer lands on `https://twixi.deeeznuts.me` and can inspect Twixi's product capabilities, exact Google API scopes, Google Limited Use commitments, honest local-vs-cloud data split, setup instructions, and support/deletion paths in one consistent visual system—while signed-in users can actually revoke tokens and delete their portal data with one action.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Add `/privacy` (Privacy Policy + Google API Services User Data Policy / Limited Use + scope breakdown + local vs D1 storage matrix).
  * Add `/terms` (Terms of Service covering hosted portal, local daemon, outbound `gmail.send` user responsibility, and disclaimers).
  * Add `/docs` (Setup & Architecture guide with Local vs Hosted mode switcher, CLI commands, GNOME/browser bridge setup, and mascot state strip).
  * Add `/support` (Support contact, Google OAuth revocation steps, account/data deletion guide, and troubleshooting disclosures).
  * Add `*` (`NotFoundPage`) to replace silent redirect to `/`, plus `/security` redirect to `/privacy#data-storage`.
  * Upgrade `/` (`LandingPage.tsx`), `Navbar.tsx` (mobile menu), shared `Footer.tsx`, and runtime-accurate auth/dashboard copy (`LoginPage.tsx`, `SignupPage.tsx`, `DashboardPage.tsx`, `AccountsPage.tsx`).
  * Export `twixi-logo-120.png` (`120×120` square PNG) for Google Cloud Console OAuth Branding.
  * Add `DELETE /api/auth/account` and Google OAuth token revocation on unlink in both `worker.ts` and `twixi/portal/`.
  * Verify `tsc --noEmit`, `vite build`, `prepare_public.mjs`, `pytest`, and headless browser rendering at desktop (`1440×900`), mobile (`390×844`), and `prefers-reduced-motion`.
* **Out-of-Scope Non-Goals:**
  * Adding a separate `/security` page that duplicates `/privacy` and `/docs` (redirect `/security` to `/privacy#data-storage` instead).
  * Marketing blog, changelog CMS, or external analytics trackers.
  * Implementing WhatsApp/Telegram execution beyond their existing Channel Preview forms.
  * Storing MemoryOS episodes or local voice recordings in Cloudflare D1.

## Alternatives Weighed

* **Separate `/security` page vs. folding into `/privacy#data-storage` and `/docs`:** Rejected separate `/security` page because duplicating storage and OAuth claims across two pages creates drift and dilutes Google reviewer verification; `/security` redirects cleanly to `/privacy#data-storage`.
* **Static HTML legal pages outside React vs. first-class SPA routes:** Rejected static standalone HTML pages because Cloudflare Workers `wrangler.toml` already configures `not_found_handling = "single-page-application"`, and React routes share the exact `Navbar`, `Footer`, tokens, and `siteConfig.ts` scope registry.
* **Using `clay_body.png` directly for the 120×120 OAuth logo:** Rejected due to visible white edge-alpha fringing; `frames/idle_0.png` produces a clean `120×120` asset.

## Key Decisions & Staging for Next Steps

* **Single source of truth for OAuth scopes & operator metadata:** `web/src/data/siteConfig.ts` holds `domain` (`twixi.deeeznuts.me`), `supportEmail`, `privacyEmail`, `GOOGLE_SCOPES`, and `LIMITED_USE_RULES`.
* **Design & motion discipline:** Preserve Twixi's `#FFFFFF` / `#F3F5F8` / `#14171F` / `#F2B705` palette and typography (`Bricolage Grotesque`, `Plus Jakarta Sans`, `JetBrains Mono`). Keep `ClayStage3D` and GSAP ScrollTrigger (`prefers-reduced-motion` guarded) on `/` and `/docs`, while keeping `/privacy`, `/terms`, `/support`, and `404` fast and calm with Emil Kowalski press/hover micro-interactions.
* **Build sync:** After `npm run build` in `web/` (outputs to `twixi/portal/static`), run `node deploy/cloudflare/scripts/prepare_public.mjs` so `deploy/cloudflare/public` stays synchronized.
