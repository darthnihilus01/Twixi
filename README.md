# Twixi

Always-on personal desktop AI companion for **Fedora / GNOME Wayland**, reusing the voice transcription core (`whisper_core.py`, MIT license) from [adityapokuri229/yap](https://github.com/adityapokuri229/yap).

## What's Included

- **`twixi/vendor/whisper_core.py`** — Vendored from `adityapokuri229/yap` (MIT, see `twixi/vendor/yap.LICENSE`) for silence gating, leading-click stripping, Groq `whisper-large-v3-turbo` transcription, and local `whisper-cli` fallback.
- **`twixi/voice.py`** — Always-on `parecord` / `pw-record` VAD + wake-word listener (`"hey twixi"`) with a voice toggle, wrapping `whisper_core.transcribe(..., use_llm=False)`. Never calls `ydotool` and never types into your active window.
- **`twixi/memory/store.py`** — Local SQLite + FTS5 memory store (`profile`, `episodes`, `jobs`, `approvals`, `reminders`).
- **`twixi/agent/`** — Non-blocking background `JobWorker` with approval gating (`read` vs `confirm_required`), `IntentRouter` (Groq tool-calling + offline fallback), and starter tools (time, reminders, file search, memory, read-only IMAP email triage, approval-gated `delete_file`).
- **`twixi/ipc.py`** — Async Unix socket server (`$XDG_RUNTIME_DIR/twixi.sock`) connecting the daemon, CLI, and GNOME Shell corner overlay.
- **`gnome-extension/twixi@local/`** — Lightweight GNOME Shell 46–50 extension rendering Twixi's corner orb, state faces, speech bubble, and Approve/Deny buttons.

## Quick Start

```bash
# 1. Create config (mode 0600)
python3 -m twixi init-config
# Optionally add groq_api_key (or export GROQ_API_KEY) and IMAP app-password fields

# 2. Start the daemon (add --no-voice to test without /dev/input permissions)
python3 -m twixi daemon

# 3. Talk to it via CLI (in another terminal)
python3 -m twixi ask "what time is it"
python3 -m twixi ask "remind me to review PRs"
python3 -m twixi ask "list my reminders"
python3 -m twixi ask "read my unread emails"
python3 -m twixi status
```

## Installing the GNOME Shell Corner Extension

```bash
ln -s /home/tinchu/Twix/gnome-extension/twixi@local ~/.local/share/gnome-shell/extensions/twixi@local
gnome-extensions enable twixi@local
```

(On Wayland, log out and back in once after first installing a new GNOME Shell extension.)

## Running Tests

```bash
pytest -v tests/
```
