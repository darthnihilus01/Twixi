# Email Flow, Intent Classifier, Browser Context Bridge, and MemoryOS Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable *"Hey Twixi, send/email this to Aditya and tell him this video is good"* to classify the intent, grab the active browser tab context (or clipboard/window fallback), resolve Aditya from a local contacts database, and send via Gmail SMTP in the background without an approval popup — backed by a three-tier MemoryOS store.

**Architecture:** Five focused modules plug into Twixi's existing daemon/worker/store architecture: (1) `contacts` table + new config/CLI flags, (2) `MemoryOS` (STM FIFO, MTM segmented pages with `F_score`/`Heat`, LPM persona/KB) in `twixi/memory/os_memory.py`, (3) loopback-only `BridgeServer` (`127.0.0.1:17499`) + cross-browser extension (Chromium MV3 + Firefox manifests sharing JS) + fallback context reader, (4) cue-gated `IntentClassifier` in `twixi/agent/intent.py` wired ahead of `IntentRouter`, and (5) approval-free `share_via_email`/`send_email` + contact tools wired in `TwixiDaemon`.

**Tech Stack:** Python `>=3.11`, SQLite + FTS5, stdlib `asyncio`/`smtplib`/`secrets`, `httpx` (already installed), `pytest`, WebExtension MV3 (Chromium + Firefox manifests, vanilla JS).

**Spec:** [`docs/superpowers/specs/2026-12-12-email-memoryos-intent-design.md`](file:///home/tinchu/Twixi/docs/superpowers/specs/2026-12-12-email-memoryos-intent-design.md)

## Global Constraints

- Python `>=3.11`; no new third-party Python dependencies beyond `numpy` and `httpx` already in `pyproject.toml`.
- Preserve all existing `MemoryStore` methods and keep all existing tests passing (keep new params optional with defaults where existing callers pass positional args).
- Loopback-only HTTP bridge bound to `127.0.0.1` (`bridge_port`, default `17499`); reject missing/invalid `X-Twixi-Token` with HTTP `401`.
- Never silently send an email to a guessed, missing, or ambiguous recipient.
- `email_require_approval` defaults to `False` so `send_email` and `share_via_email` run in the background with no approval gate; when explicitly set to `True`, both tools require approval.
- Fully offline-testable: deterministic local routing, MemoryOS storage/retrieval, bridge auth, and mocked SMTP require zero network calls.
- Optional `wl-paste` binary: handle missing binary gracefully without crashing.

## Review Focus

1. **Multiple contacts matching the same first name (e.g., two Adityas):** `share_via_email` must refuse to send, list the matching contacts, and ask the user to disambiguate — tested in Task 5.
2. **Stale or unauthenticated browser bridge payloads:** Requests without matching `X-Twixi-Token` return `401` and do not overwrite `latest_context`; bridge context older than `bridge_stale_s` falls back to `wl-paste` / GNOME window title — tested in Task 3.
3. **Cue-gated intent routing avoids double LLM calls:** General utterances like `"what time is it"` or `"open Firefox"` never trigger a Groq call inside `intent.py` — tested in Task 4.
4. **MemoryOS `Heat` eviction and LPM promotion invariants:** Adding >200 segments evicts the lowest-`Heat` segment (not blindly the oldest), and promoting a segment with `Heat > 5` writes to LPM and resets `L_interaction` to `0` — tested in Task 2.
5. **Existing `register_email_tools(registry, cfg)` callers and `delete_file` approval gate stay unbroken:** `send_email` skips approval when `email_require_approval=False`, enforces it when `True`, and `delete_file` still requires approval — tested in Task 5.

---

### Task 1: Config keys, `contacts` table in `MemoryStore`, and CLI helpers

**Files:**
- Modify: `twixi/config.py`
- Modify: `twixi/memory/store.py`
- Modify: `twixi/__main__.py`
- Test: `tests/test_contacts_and_config.py`

**Interfaces:**
- Consumes: existing `MemoryStore`, `DEFAULT_CONFIG`, `load_config`, `save_config`.
- Produces:
  - Config defaults in `DEFAULT_CONFIG`: `"email_require_approval": False`, `"email_default_provider": "smtp"`, `"bridge_enabled": True`, `"bridge_port": 17499`, `"bridge_token": ""`, `"bridge_stale_s": 60`, `"memoryos_stm_size": 7`, `"memoryos_mtm_max_segments": 200`, `"memoryos_lpm_capacity": 100`, `"memoryos_heat_threshold": 5.0`, `"memoryos_theta": 0.6`, `"memoryos_mu": 1e7`.
  - Helper `ensure_bridge_token(cfg: dict[str, Any], path: Path | str | None = None) -> str` in `twixi/config.py`.
  - `MemoryStore` methods:
    - `upsert_contact(name: str, email: str = "", phone: str = "", aliases: list[str] | None = None, notes: str = "") -> int`
    - `find_contacts(query: str) -> list[dict[str, Any]]` (case-insensitive exact name/alias match first, then substring match)
    - `list_contacts() -> list[dict[str, Any]]`
    - `delete_contact(name_or_id: str | int) -> bool`
  - CLI subcommands in `twixi/__main__.py`:
    - `twixi bridge-token` (calls `ensure_bridge_token`, prints token)
    - `twixi contact add <name> --email <addr> [--phone <num>] [--alias <a1,a2>]`
    - `twixi contact list`

- [ ] **Step 1: Write failing tests in `tests/test_contacts_and_config.py`**
  - `test_default_config_email_and_bridge_keys`: assert `email_require_approval is False`, `bridge_port == 17499`, `bridge_enabled is True`, `memoryos_stm_size == 7`.
  - `test_ensure_bridge_token_persists_secret`: creates temp config, calls `ensure_bridge_token` twice, asserts non-empty identical token saved with mode `0600` on POSIX.
  - `test_contacts_crud_and_alias_lookup`: upserts `"Aditya Sharma"` with email `"aditya@example.com"` and alias `"Adi"`; asserts `find_contacts("aditya")`, `find_contacts("Adi")`, `list_contacts()`, update-on-upsert, and `delete_contact()` behave correctly.
  - `test_find_contacts_returns_all_ambiguous_matches`: upserts `"Aditya Sharma"` and `"Aditya Rao"`; asserts `find_contacts("Aditya")` returns 2 rows.
  - `test_cli_bridge_token_and_contact_add_list`: invokes `main(["bridge-token"])` and `main(["contact", "add", ...])` against monkeypatched `CONFIG_PATH`/DB path, asserts exit code `0` and expected stdout.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest tests/test_contacts_and_config.py -v`
  - Expected: FAIL (missing config keys / methods / CLI subcommands).

- [ ] **Step 3: Implement config defaults, `ensure_bridge_token`, `contacts` table & CRUD methods, and CLI subcommands**
  - Add `contacts` table in `MemoryStore._init_schema()` with `CREATE TABLE IF NOT EXISTS contacts (...)`.
  - Document `smtp.gmail.com` / port `587` STARTTLS in a comment next to `smtp_host` in `twixi/config.py`.
  - Add `bridge-token` and `contact` subparsers to `twixi/__main__.py`.

- [ ] **Step 4: Run test to verify it passes**
  - Run: `pytest tests/test_contacts_and_config.py tests/test_memory_store.py -v`
  - Expected: PASS

- [ ] **Step 5: Commit**
  - `git add twixi/config.py twixi/memory/store.py twixi/__main__.py tests/test_contacts_and_config.py`
  - `git commit -m "feat: add contacts table, bridge token config, and CLI helpers"`

---

### Task 2: MemoryOS Three-Tier Storage Engine

**Files:**
- Create: `twixi/memory/os_memory.py`
- Modify: `twixi/memory/store.py` (schema tables only or helper connection access)
- Test: `tests/test_memory_os.py`

**Interfaces:**
- Consumes: `MemoryStore` SQLite DB path (or `store._conn` / `store._lock`), optional `embed_fn: Callable[[str], dict[str, float]] | None`.
- Produces:
  - `class MemoryOS`:
    - `__init__(self, store: MemoryStore, *, cfg: dict[str, Any] | None = None, embed_fn: Callable[[str], dict[str, float]] | None = None)`
    - `add_dialogue(self, query: str, response: str, *, timestamp: float | None = None) -> dict[str, Any]` (appends STM page; FIFO-migrates oldest page to MTM when `len(stm) > stm_size`; runs promotion check and eviction)
    - `retrieve(self, query: str, *, top_m: int = 5, top_k: int = 10) -> dict[str, Any]` (returns `{"stm_pages": [...], "mtm_pages": [...], "lpm_kb": [...], "lpm_user_traits": [...], "lpm_agent_traits": [...], "profile": {...}}`; updates `N_visit` and `last_access` on hit segments, promotes if `Heat > tau`)
    - `compute_heat(self, n_visit: int, l_interaction: int, last_access: float, now: float | None = None) -> float`
    - `f_score(self, seg_vec: dict[str, float], page_vec: dict[str, float], seg_keywords: set[str], page_keywords: set[str]) -> float`
    - `stats(self) -> dict[str, int]` (counts of STM pages, MTM segments, MTM pages, LPM KB, traits)

- [ ] **Step 1: Write failing tests in `tests/test_memory_os.py`**
  - `test_stm_fifo_migrates_oldest_to_mtm`: with `stm_size=3`, add 5 dialogues; assert STM holds the 3 newest and MTM holds the 2 oldest.
  - `test_mtm_merges_similar_topic_and_splits_unrelated`: add dialogues about `"python asyncio"` (merges into 1 segment when `F_score > theta`) and `"cooking pasta"` (creates separate segment).
  - `test_heat_promotion_to_lpm_resets_l_interaction`: create a hot segment with `Heat > tau` via repeated pages/retrievals; assert entry appears in `mem_lpm_user_kb` and segment's `l_interaction` resets to `0`.
  - `test_mtm_evicts_lowest_heat_not_oldest`: with `max_segments=3`, make oldest segment very hot via retrievals, add a 4th unrelated segment; assert the coldest (not oldest) segment is evicted.
  - `test_lpm_fifo_capacity_enforced`: with `lpm_capacity=5`, promote/insert 7 KB entries; assert only 5 newest remain.
  - `test_retrieve_returns_all_three_tiers`: asserts returned dict contains `stm_pages`, `mtm_pages`, `lpm_kb`, `lpm_user_traits`, `lpm_agent_traits`, `profile`.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest tests/test_memory_os.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'twixi.memory.os_memory'`).

- [ ] **Step 3: Implement `twixi/memory/os_memory.py`**
  - Create tables `mem_stm_pages`, `mem_mtm_segments`, `mem_mtm_pages`, `mem_lpm_user_kb`, `mem_lpm_user_traits`, `mem_lpm_agent_traits` in `MemoryOS._init_schema()`.
  - Default `embed_fn`: lowercase alphanumeric stopword-filtered term-frequency dict; cosine similarity + Jaccard over top keyword sets.
  - Exact formulas from spec: `Heat = alpha * N_visit + beta * L_interaction + gamma * exp(-dt / mu)`, `F_score = cos(e_s, e_p) + Jaccard(K_s, K_p)`.
  - Evict lowest-`Heat` segment(s) whenever segment count exceeds `max_segments`.

- [ ] **Step 4: Run test to verify it passes**
  - Run: `pytest tests/test_memory_os.py -v`
  - Expected: PASS

- [ ] **Step 5: Commit**
  - `git add twixi/memory/os_memory.py tests/test_memory_os.py`
  - `git commit -m "feat: add MemoryOS three-tier storage engine"`

---

### Task 3: Localhost Browser Bridge, Fallback Context Reader, and Cross-Browser Extension

**Files:**
- Create: `twixi/bridge.py`
- Create: `browser-extension/twixi-bridge/manifest.json` (Chromium MV3: Chrome/Brave/Edge/Chromium/Vivaldi)
- Create: `browser-extension/twixi-bridge/manifest.firefox.json` (Firefox/Zen/LibreWolf)
- Create: `browser-extension/twixi-bridge/background.js` (shared service worker / background script)
- Create: `browser-extension/twixi-bridge/content.js` (shared selection/excerpt reader)
- Create: `browser-extension/twixi-bridge/options.html`
- Create: `browser-extension/twixi-bridge/options.js`
- Create: `browser-extension/twixi-bridge/README.md` (short install instructions for Chromium & Firefox)
- Test: `tests/test_bridge.py`

**Interfaces:**
- Consumes: `cfg["bridge_port"]`, `ensure_bridge_token(cfg)`, optional GNOME `extension_call("get_context", {})`.
- Produces:
  - `class BridgeServer`:
    - `__init__(self, host: str = "127.0.0.1", port: int = 17499, token: str = "", stale_s: float = 60.0)`
    - `async def start(self) -> None`
    - `async def stop(self) -> None`
    - `def latest_context(self, *, max_age_s: float | None = None) -> dict[str, Any] | None` (returns `{url, title, selection, excerpt, captured_at, source: "browser"}` or `None` if empty/stale)
    - Endpoints:
      - `POST /context` (requires header `X-Twixi-Token == token`; returns `200 {"ok": true}`, `401` on bad/missing token, `400` on invalid JSON)
      - `GET /health` (requires `X-Twixi-Token`, returns `200 {"ok": true, "has_context": bool}`)
      - `OPTIONS /*` (CORS headers for extension origins)
  - `async def capture_current_context(bridge: BridgeServer | None, extension_call: ExtensionCaller | None, *, clipboard_fn: Callable[[], str] | None = None) -> dict[str, Any]`
    - Fallback order: fresh `bridge.latest_context()` → `wl-paste --no-newline` → `extension_call("get_context", {})` focused window metadata → empty dict.

- [ ] **Step 1: Write failing tests in `tests/test_bridge.py`**
  - `test_bridge_rejects_missing_or_wrong_token`: starts `BridgeServer` on port `0` (ephemeral), POSTs `/context` without token and with wrong token, asserts `401` and `latest_context() is None`.
  - `test_bridge_accepts_valid_context_and_expires_when_stale`: POSTs YouTube URL/title with valid `X-Twixi-Token`, asserts `200` and `latest_context()` returns it; asserts `latest_context(max_age_s=0)` returns `None`.
  - `test_capture_context_fallback_chain`: verifies priority: (1) fresh browser context wins over clipboard/window, (2) stale browser context falls back to clipboard (`clipboard_fn`), (3) empty clipboard falls back to GNOME focused window title/wm_class.
  - `test_extension_manifests_valid_json_and_shared_files`: parses both `manifest.json` and `manifest.firefox.json`, asserts both reference existing `background.js`, `content.js`, `options.html`, and host permission `http://127.0.0.1/*`.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest tests/test_bridge.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'twixi.bridge'`).

- [ ] **Step 3: Implement `twixi/bridge.py` and `browser-extension/twixi-bridge/*`**
  - Bind strictly to `127.0.0.1` via `asyncio.start_server`; expose `.bound_port` property for ephemeral port tests.
  - In `background.js`, support both `globalThis.browser` and `globalThis.chrome` APIs; push debounced active tab context on `tabs.onActivated`, `tabs.onUpdated`, and `runtime.onMessage` from `content.js` (selection/excerpt).
  - In `options.html`/`options.js`, allow pasting the token from `twixi bridge-token` and optional port (default `17499`), saving to `storage.local`.

- [ ] **Step 4: Run test to verify it passes**
  - Run: `pytest tests/test_bridge.py -v`
  - Expected: PASS

- [ ] **Step 5: Commit**
  - `git add twixi/bridge.py browser-extension/twixi-bridge tests/test_bridge.py`
  - `git commit -m "feat: add localhost browser context bridge and cross-browser extension"`

---

### Task 4: Cue-Gated Intent Classifier & Router Integration

**Files:**
- Create: `twixi/agent/intent.py`
- Modify: `twixi/agent/router.py`
- Test: `tests/test_intent_classifier.py`

**Interfaces:**
- Consumes: `cfg`, `MemoryStore`, optional `MemoryOS`.
- Produces:
  - `@dataclass class IntentResult`: `intent: str` (`"send_email" | "send_message" | "save_contact" | "general"`), `recipient_name: str = ""`, `recipient_email: str = ""`, `note: str = ""`, `include_context: bool = True`, `channel_inferred: bool = False`, `confidence: float = 0.0`.
  - `has_sharing_or_contact_cue(text: str) -> bool`
  - `classify_intent_locally(prompt: str) -> IntentResult`
  - `class IntentClassifier`:
    - `async def classify(self, prompt: str) -> IntentResult` (runs local rules first; calls Groq JSON classification **only** if `has_sharing_or_contact_cue(prompt)` is True and local confidence `< 0.8` and `groq_api_key` is set)
  - Update `IntentRouter.__init__` to accept optional `memory_os: MemoryOS | None = None` and `classifier: IntentClassifier | None = None`.
  - In `IntentRouter.route(prompt)`: run `classifier.classify(prompt)` first:
    - `send_email` → `PlannedAction(tool_name="share_via_email", args={...})`
    - `send_message` → `PlannedAction(tool_name="direct_reply", args={}, direct_reply="Messaging isn't connected yet — say 'email this to <name>' to send it via Gmail.")`
    - `save_contact` → `PlannedAction(tool_name="save_contact", args={...})`
    - `general` → existing `route_locally` / `_route_groq` flow (enriched with `memory_os.retrieve(prompt)` when `memory_os` is provided).

- [ ] **Step 1: Write failing tests in `tests/test_intent_classifier.py`**
  - `test_local_intent_distinguishes_email_vs_message_vs_contact_vs_general`:
    - `"Hey Twixi, email this to Aditya"` → `send_email`, `recipient_name="Aditya"`, `channel_inferred=False`
    - `"mail this to Aditya and tell him this video is good"` → `send_email`, `recipient_name="Aditya"`, `note` contains `"this video is good"`
    - `"send this to Aditya and tell him this video is good"` → `send_email`, `recipient_name="Aditya"`, `channel_inferred=True`
    - `"message this to Aditya"` / `"whatsapp this to Aditya"` / `"dm this to Aditya"` → `send_message`, `recipient_name="Aditya"`
    - `"save Aditya's email as aditya@example.com"` → `save_contact`, `recipient_name="Aditya"`, `recipient_email="aditya@example.com"`
    - `"what time is it"` / `"open Firefox"` → `general`
  - `test_cue_gated_classifier_skips_groq_for_general_commands`: mocks `httpx.AsyncClient` to raise if called; asserts `classify("what time is it")` and `classify("open Firefox")` return `general` without calling Groq.
  - `test_router_maps_intents_to_planned_actions`: verifies `IntentRouter.route()` maps `send_email` → `share_via_email`, `send_message` → polite `direct_reply` stub, and `save_contact` → `save_contact`.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest tests/test_intent_classifier.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'twixi.agent.intent'`).

- [ ] **Step 3: Implement `twixi/agent/intent.py` and integrate into `twixi/agent/router.py`**
  - Keep wake-word stripping consistent with `router._strip_wake_prefix`.
  - Keep `route_locally()` backwards compatible with all existing tests in `tests/test_router_and_permissions.py`.

- [ ] **Step 4: Run test to verify it passes**
  - Run: `pytest tests/test_intent_classifier.py tests/test_router_and_permissions.py -v`
  - Expected: PASS

- [ ] **Step 5: Commit**
  - `git add twixi/agent/intent.py twixi/agent/router.py tests/test_intent_classifier.py`
  - `git commit -m "feat: add cue-gated intent classifier and route sharing intents"`

---

### Task 5: Approval-Free Auto-Send Email, Contact Tools, and Daemon Wiring

**Files:**
- Modify: `twixi/agent/tools/email.py`
- Modify: `twixi/daemon.py`
- Test: `tests/test_email_share_flow.py`

**Interfaces:**
- Consumes: `MemoryStore` contacts CRUD, `MemoryOS`, `BridgeServer`, `capture_current_context`, `IntentClassifier`, `_send_email_sync`.
- Produces:
  - Updated `register_email_tools(registry: ToolRegistry, cfg: dict[str, Any], *, store: MemoryStore | None = None, context_provider: ContextProvider | None = None)`:
    - `send_email`: `risk_level = "confirm_required" if cfg.get("email_require_approval", False) else "read"`.
    - `share_via_email`: same `risk_level`; args `{recipient, note, include_context, subject}`. Resolves `recipient` (direct email or `store.find_contacts(recipient)`); refuses if 0 matches or >1 ambiguous matches; calls `context_provider()` when `include_context` is True; formats deterministic plain-text subject/body containing exact URL, title, user `note`, and short excerpt; calls `_send_email_sync`; records sent summary.
    - `save_contact`, `find_contact`, `list_contacts` (registered when `store is not None`, `risk_level="read"`).
  - `TwixiDaemon`:
    - Initializes `self.memory_os = MemoryOS(self.store, cfg=cfg)`.
    - Initializes `self.bridge = BridgeServer(port=int(cfg.get("bridge_port", 17499)), token=ensure_bridge_token(cfg), stale_s=float(cfg.get("bridge_stale_s", 60)))` when `cfg.get("bridge_enabled", True)`.
    - Starts/stops `self.bridge` in `run()`.
    - Passes `store=self.store` and `context_provider=self._capture_share_context` to `register_email_tools(...)`.
    - Passes `memory_os=self.memory_os` and `classifier=IntentClassifier(cfg)` to `IntentRouter(...)`.
    - On `job_done` in `_handle_worker_event` (when `status == "done"`), appends dialogue to `self.memory_os.add_dialogue(prompt, summary)` (tracking `job_id -> prompt` from `job_started`).

- [ ] **Step 1: Write failing tests in `tests/test_email_share_flow.py`**
  - `test_send_email_runs_without_approval_by_default`: registers tools with default `email_require_approval=False`, submits `send_email` to `JobWorker` with monkeypatched `_send_email_sync`; asserts zero `approval_required` events and job finishes `done`.
  - `test_send_email_requires_approval_when_flag_enabled`: registers with `email_require_approval=True`; asserts `approval_required` event fires.
  - `test_share_via_email_resolves_contact_and_includes_youtube_context`: saves `"Aditya" -> "aditya@example.com"`, mocks `context_provider` returning a YouTube URL/title, monkeypatches `_send_email_sync`, invokes `share_via_email`; asserts exact recipient email, YouTube URL, title, and spoken note `"this video is good"` appear in the sent email body.
  - `test_share_via_email_refuses_ambiguous_or_unknown_contact`: tests both 0 matches and 2 `"Aditya"` contacts; asserts `_send_email_sync` is NOT called and return message asks user to clarify.
  - `test_daemon_records_completed_job_in_memory_os`: runs a `TwixiDaemon` command end-to-end with temp DB and `bridge_enabled=False`; asserts `daemon.memory_os.stats()["stm_pages"] >= 1`.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest tests/test_email_share_flow.py -v`
  - Expected: FAIL (`share_via_email` not registered / `email_require_approval` not respected).

- [ ] **Step 3: Implement updates in `twixi/agent/tools/email.py` and `twixi/daemon.py`**
  - Keep `register_email_tools` backward-compatible with 2 positional args `(registry, cfg)`.
  - Ensure `share_via_email` handles missing SMTP config cleanly via `_send_email_sync`'s message.

- [ ] **Step 4: Run full test suite to verify everything passes**
  - Run: `pytest -v tests/`
  - Expected: PASS (all existing + new tests green).

- [ ] **Step 5: Commit**
  - `git add twixi/agent/tools/email.py twixi/daemon.py tests/test_email_share_flow.py`
  - `git commit -m "feat: add approval-free share_via_email, contact tools, and daemon wiring"`
