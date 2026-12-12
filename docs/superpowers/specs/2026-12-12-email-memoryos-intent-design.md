# Design: Email Flow, Intent Classifier, Browser Context Bridge, and MemoryOS Foundation

Date: 2026-12-12
Status: Draft (awaiting builder check & user approval)

## Intent & Why

Twixi is an always-on personal desktop AI companion on Fedora / GNOME Wayland. Right now it can transcribe voice commands, run local tools, and store flat SQLite memories, but it cannot reliably understand multi-channel sharing intents (*"email this to Aditya"* vs *"message this to Aditya"*), resolve contacts by name, see what is currently open on the user's screen (e.g., a YouTube video or web article), or send an email in the background without pausing for approval.

This milestone delivers the first end-to-end "share what I'm looking at" workflow, backed by the **MemoryOS** three-tier architecture (`STM`, `MTM` segmented pages with heat-based eviction, and `LPM` User/Agent Persona + User KB):

> While watching a YouTube video or reading a page, the user says:
> *"Hey Twixi, send this to Aditya and tell him this video is good."*
> Twixi classifies the intent, captures the active tab URL/title/excerpt (with clipboard and screenshot fallbacks), resolves `"Aditya"` from its database, composes a concise email, and sends it immediately in the background via Gmail SMTP without showing an approval popup.

## Goals

1. **Intent Classifier (`twixi/agent/intent.py`)**
   - Runs as the first routing stage before general tool selection.
   - Distinguishes between `send_email` (*"email/mail this to X"*, *"send this to X on gmail"*), `send_message` (*"message/text/dm/whatsapp this to X"* — stubbed cleanly for a later milestone), `save_contact` (*"save Aditya's email as aditya@example.com"*), and `general` (falls through to existing [`IntentRouter`](file:///home/tinchu/Twixi/twixi/agent/router.py)).
   - Ambiguous *"send this to X"* / *"forward this to X"* defaults to `send_email` when no messaging channel is configured (and records the channel choice cleanly in the classifier output).
   - Extracts structured fields: `intent`, `recipient_name`, `recipient_email` (if explicitly spoken), `note` (e.g., *"this video is good"*), `include_context` (`bool`), and `confidence`.
   - Uses deterministic local rules first (fast, offline-safe) with Groq structured JSON classification when an API key is available and the rule match isn't high-confidence.

2. **Browser Context Bridge + Screen Context Fallback**
   - **Browser extension (`browser-extension/twixi-bridge/`)** — Manifest V3 Chrome/Chromium/Firefox WebExtension that listens for tab updates / focus changes and answers on-demand context pulls by sending `{url, title, selection, excerpt, captured_at}` to a localhost-only endpoint on the Twixi daemon (`http://127.0.0.1:17499` by default, configurable via `bridge_port` in `config.py`).
   - Bound strictly to `127.0.0.1` with a random per-install shared secret header (`X-Twixi-Token`, stored in `~/.config/twixi/config.json` mode `0600`) so random websites or other users cannot spoof or read context.
   - **Fallback chain when capturing "this":**
     1. Fresh active browser tab context from the bridge (if received within the last `bridge_stale_s`, default `60s`, or freshly pulled when available).
     2. Wayland clipboard via `wl-paste --no-newline` (if non-empty and looks like a URL or text snippet).
     3. GNOME Shell focused window metadata (`wm_class` + `title`) via the existing `get_context` extension IPC.
   - **Optional screenshot path:** For non-browser apps where neither bridge nor clipboard gives useful content, expose a helper that calls the existing `take_screenshot` / window capture path so future vision support can attach or describe it. (Out of scope to attach binary screenshots unless requested.)

3. **Contacts Resolution & MemoryOS Foundation (`twixi/memory/`)**
   - **Contacts table** in [`store.py`](file:///home/tinchu/Twixi/twixi/memory/store.py): `id`, `name` (case-insensitive lookup), `email`, `phone`, `aliases_json`, `notes`, `updated_at`.
   - CRUD helpers + CLI/tool support (`save_contact`, `find_contact`, `list_contacts`) so the user can add/update Aditya (and others) via voice, CLI (`twixi contact add ...`), or tool call.
   - **MemoryOS module (`twixi/memory/os_memory.py`)** integrated into [`MemoryStore`](file:///home/tinchu/Twixi/twixi/memory/store.py) with dedicated SQLite tables (preserving all existing tables/tests):
     - **STM (`mem_stm_pages`)**: fixed-capacity FIFO queue (default `7` dialogue pages). Each page stores `{id, query, response, meta_chain, timestamp}`. When full, the oldest page migrates to MTM via FIFO.
     - **MTM (`mem_mtm_segments`, `mem_mtm_pages`)**: topic segments containing dialogue pages, scored by:
       $$\mathcal{F}_{\text{score}} = \cos(\mathbf{e}_s, \mathbf{e}_p) + \mathcal{F}_{\text{Jaccard}}(K_s, K_p)$$
       (Uses a pluggable embedding hook; defaults to lightweight local TF-IDF/bag-of-words cosine + keyword Jaccard so it runs offline with zero heavy model downloads, while allowing a real embedding model later.)
       Heat score:
       $$\text{Heat} = \alpha \cdot N_{\text{visit}} + \beta \cdot L_{\text{interaction}} + \gamma \cdot R_{\text{recency}}, \quad R_{\text{recency}} = \exp(-\Delta t / \mu)$$
       Default hyperparameters from the MemoryOS paper: $\alpha = \beta = \gamma = 1$, $\theta = 0.6$, $\tau = 5$, $\mu = 10^7$, max segments `200`, `top_m = 5`, `top_k = 10`.
     - **LPM (`mem_lpm_user_kb`, `mem_lpm_user_traits`, `mem_lpm_agent_traits`)**: FIFO capacity `100` entries each for `User KB` and `Agent Traits`, plus static `User Profile` (reusing existing `profile` table) and `Agent Profile`. Segments with $\text{Heat} > \tau$ trigger promotion into LPM and reset $L_{\text{interaction}} \to 0$.
     - **Retrieval (`retrieve(query)`)**: returns `{stm_pages, mtm_pages, lpm_kb, lpm_traits, profile}` for injection into [`IntentRouter`](file:///home/tinchu/Twixi/twixi/agent/router.py) prompts.

4. **Background Auto-Send Email (No Approval Popup)**
   - Add config flag `"email_require_approval": False` (default `False` per user request) and `"email_default_provider": "smtp"` in [`config.py`](file:///home/tinchu/Twixi/twixi/config.py).
   - Update `send_email` registration in [`email.py`](file:///home/tinchu/Twixi/twixi/agent/tools/email.py) so its `risk_level` is `"read"` (i.e. immediate background execution, no approval gate) when `email_require_approval` is `False`, and `"confirm_required"` if the user explicitly flips it to `True`.
   - Add a `share_via_email` tool (or extend `send_email`) that accepts `{recipient, note, include_context}`, resolves `recipient` from `contacts` (or accepts a direct email address), pulls `"this"` from the Browser Bridge -> clipboard -> window title fallback chain, formats a clean subject & body (URL + title + user note + brief excerpt if available), and sends immediately via Gmail SMTP (`smtp.gmail.com:587` STARTTLS with app password, reusing existing `_send_email_sync`).
   - Records every sent email as an episode + MemoryOS dialogue page so Twixi remembers what it sent to whom (e.g., *"I sent that YouTube video to Aditya"*).
   - If recipient resolution fails (no matching contact in DB or multiple ambiguous matches), return a clear spoken/bubble message asking the user for the email or which contact to pick — never guess an email address.
   - If Gmail SMTP is not configured, fail gracefully with a clear message telling the user which keys to set in `~/.config/twixi/config.json`.

## Non-Goals

- Sending messages over WhatsApp/Telegram/SMS (only the `send_message` intent stub is included so the classifier cleanly separates it from `send_email`).
- Gmail web UI browser automation (Playwright/Selenium). SMTP is faster, reliable, and runs silently in the background.
- Gmail OAuth2 flow in this milestone (app password via `smtp_host`/`smtp_user`/`smtp_password` is already implemented; OAuth can be added later).
- Continuous background video recording or OCR polling of the screen.
- Heavy local neural embedding models (pluggable interface only; offline default is token/TF-IDF cosine + keyword Jaccard).

## Anti-Goals

- Never silently send an email to a guessed or ambiguous recipient.
- Never hang waiting for an approval click when `email_require_approval` is `False`.
- Never expose the localhost browser-bridge endpoint beyond `127.0.0.1` or without the `X-Twixi-Token` check.
- Never disturb the user's active window focus when sending an email.

## Constraints

- Python `>=3.11`, minimal dependencies (`numpy`, `httpx` already in [`pyproject.toml`](file:///home/tinchu/Twixi/pyproject.toml); use stdlib `asyncio` / `http` / `sqlite3` / `smtplib` where possible).
- Preserve all existing [`MemoryStore`](file:///home/tinchu/Twixi/twixi/memory/store.py) methods and passing tests in `tests/`.
- Must work fully offline for deterministic routing, MemoryOS storage/retrieval, and unit tests (network only needed for Groq LLM and real Gmail SMTP).
- Fedora / GNOME Wayland environment (`wl-paste` optional; handle missing binary gracefully).

## Approaches Considered

| Approach | How "this" is captured | Trade-offs |
|---|---|---|
| **A: Browser bridge + fallback chain + Gmail SMTP** *(chosen)* | Tiny MV3 browser extension pushes active tab URL/title/excerpt to `127.0.0.1` on daemon; falls back to `wl-paste` clipboard and GNOME window title. | One-time local extension install; gives exact YouTube/page URLs in milliseconds with zero OCR errors or high API cost. |
| B: On-demand screenshot + vision LLM + Gmail SMTP | Captures active window PNG and sends to vision model. | No browser extension needed, works in any app; higher latency/cost and URLs are often hidden or truncated. |
| C: Clipboard + window title only | Reads `wl-paste` and GNOME focused window title. | Fastest to ship; forces the user to copy links manually first. |

**Picked:** Approach A, because the user specifically wants to say *"send this to Aditya"* while watching a YouTube video without copying the link first, and without an approval popup.

## Calls Made (for user review)

- **Bridge transport:** Local HTTP server on `127.0.0.1:17499` inside [`TwixiDaemon`](file:///home/tinchu/Twixi/twixi/daemon.py) using stdlib `asyncio.start_server` + `X-Twixi-Token` auth (simpler to install than native-messaging host manifests).
- **Bridge token setup & manifest target:** Add a `twixi bridge-token` CLI command to print the token and a minimal `options.html` in the extension where the user pastes it once into storage. Ship shared JS with both `manifest.json` (Chromium MV3: Chrome/Brave/Edge/Chromium/Vivaldi) and `manifest.firefox.json` (Firefox/Zen/LibreWolf).
- **Intent routing latency (avoid double Groq calls):** [`twixi/agent/intent.py`](file:///home/tinchu/Twixi/twixi/agent/intent.py) runs deterministic local rules on every utterance, and **only** calls Groq for structured JSON intent classification when sharing/contact cues are present (e.g., `send`, `email`, `mail`, `forward`, `message`, `text`, `dm`, `whatsapp`, `contact`). General commands fall straight through to [`IntentRouter`](file:///home/tinchu/Twixi/twixi/agent/router.py) with zero extra latency.
- **Email composition:** Use a fast deterministic plain-text template for `share_via_email` (exact URL, page title, user's spoken `note`, and optional short excerpt). Never rewrite or drop the URL/note with an LLM. MemoryOS context is injected into [`IntentRouter`](file:///home/tinchu/Twixi/twixi/agent/router.py) prompts and records every sent email.
- **MemoryOS offline synthesis & lifecycle triggers:**
  - *Write hook:* Every completed [`JobWorker`](file:///home/tinchu/Twixi/twixi/agent/worker.py) job appends an STM dialogue page (mirroring the existing `add_episode` hook).
  - *Offline defaults:* Stopword-filtered top tokens for keywords (`K_s`/`K_p`), concise truncated text for `meta_chain` and segment summaries, and extracted key facts for LPM `User KB` (with an optional pluggable async LLM summarizer hook for online enrichment later).
  - *Eviction & promotion:* Per the MemoryOS paper, when segment count exceeds `max_segments = 200`, evict the segment(s) with the lowest `Heat`; on every segment update/retrieval, if `Heat > tau` (`5`), promote the segment into LPM and reset `L_interaction = 0`.
- **Default MemoryOS embedding:** Lightweight local token-frequency cosine similarity + keyword Jaccard behind a swappable function, so MemoryOS runs zero-dependency out of the box and follows the exact paper equations.
- **Ambiguous *"send this to X"*:** Classified as `send_email` with `channel_inferred: true` while no messaging tool is configured.
- **Gmail SMTP default:** When `smtp_host` is unset in config, document `smtp.gmail.com` / port `587` (STARTTLS) in config comments/help, reusing existing `_send_email_sync`.
- **Contact disambiguation:** If multiple contacts share a first name (e.g., two Adityas), do not send; report the matches and ask which one.
- **Config key typo cleanup:** Leave README path note alone unless touching docs.

## What's Left to the Builder

- Exact regex patterns and few-shot prompt wording for [`twixi/agent/intent.py`](file:///home/tinchu/Twixi/twixi/agent/intent.py) (must pass a thorough test suite covering email vs message vs forward vs contact vs general utterances).
- Exact HTTP parsing and CORS/preflight handling in the localhost bridge server (strictly loopback-only, reject missing/invalid `X-Twixi-Token` with `401`).
- Debounce interval for MV3 extension pushes on tab activation, URL change, title change, and selection change so `latest_context` stays warm in memory.
- Exact wording of the plain-text email subject/body template (must always include the exact URL, title, user note, and optional short excerpt).
