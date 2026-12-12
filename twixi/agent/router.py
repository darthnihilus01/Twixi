"""Intent router for Twixi.

Uses Groq's OpenAI-compatible tool-calling API when configured, and falls back
to a deterministic local rule router when offline or when no API key is set.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Awaitable, Callable

import httpx

from twixi.agent.intent import IntentClassifier
from twixi.agent.tools.base import ToolRegistry
from twixi.agent.worker import PlannedAction
from twixi.memory.os_memory import MemoryOS
from twixi.memory.store import MemoryStore

ContextProvider = Callable[[], Awaitable[dict[str, Any] | None]]

SYSTEM_PROMPT = (
    "You are Twixi, a concise, helpful personal AI companion living in the corner of the user's laptop. "
    "Never disturb the user's active window; when opening apps or sub-windows, always use Twixi's isolated "
    "workspace (e.g., Workspace 2) via launch_app or open_in_twixi_workspace unless the user asks to switch. "
    "Choose the best tool to fulfill the user's request. Keep direct replies brief (1-3 sentences)."
)


def _strip_wake_prefix(text: str) -> str:
    return re.sub(r"^\s*(hey|hi|ok|okay)?\s*twixi[,:\s]*", "", text, flags=re.IGNORECASE).strip()


def route_locally(prompt: str, store: MemoryStore) -> PlannedAction:
    """Deterministic zero-network fallback router for core Twixi commands."""
    clean = _strip_wake_prefix(prompt)
    low = clean.lower()

    if any(k in low for k in ("briefing", "catch me up", "what's on my plate", "daily summary")):
        return PlannedAction(tool_name="daily_briefing", args={}, reason="Prepare daily briefing")

    if any(k in low for k in ("active window", "what window", "what am i looking at", "current context", "which workspace")):
        return PlannedAction(tool_name="get_active_context", args={}, reason="Check active window and workspace")

    if re.search(r"\b(close|kill|clear)\b.*\b(twixi|your|second)\s+(windows?|workspace)\b", low):
        return PlannedAction(
            tool_name="close_twixi_windows",
            args={},
            reason="Close all windows in Twixi's workspace?",
        )

    if re.search(r"\b(bring|move)\b.*\b(here|to my workspace|to this workspace)\b", low):
        return PlannedAction(tool_name="workspace_control", args={"action": "bring_here"}, reason="Bring Twixi windows here")

    if re.search(r"\b(peek|show|open|switch to|go to)\b.*\b(twixi|your|second)\s+workspace\b", low):
        return PlannedAction(tool_name="workspace_control", args={"action": "peek_twixi"}, reason="Switch to Twixi's workspace")

    m_ws = re.search(r"\b(?:switch|go|move)\s+(?:to\s+)?workspace\s+(\d+|next|prev|previous|twixi)\b", low)
    if m_ws:
        return PlannedAction(
            tool_name="workspace_control",
            args={"action": "switch", "target": m_ws.group(1)},
            reason=f"Switch to workspace {m_ws.group(1)}",
        )
    if any(k in low for k in ("next workspace", "previous workspace", "prev workspace")):
        tgt = "next" if "next" in low else "prev"
        return PlannedAction(tool_name="workspace_control", args={"action": "switch", "target": tgt}, reason=f"Switch to {tgt} workspace")

    if "workspace status" in low or "list workspaces" in low:
        return PlannedAction(tool_name="workspace_control", args={"action": "status"}, reason="Check workspace status")

    if "screenshot" in low or "capture window" in low or "capture screen" in low:
        mode = "window" if "window" in low else "screen"
        return PlannedAction(tool_name="take_screenshot", args={"mode": mode}, reason=f"Take {mode} screenshot")

    if re.search(r"\b(unmute)\b", low):
        return PlannedAction(tool_name="volume_control", args={"action": "unmute"}, reason="Unmute audio")
    if re.search(r"\b(mute)\b", low):
        return PlannedAction(tool_name="volume_control", args={"action": "mute"}, reason="Mute audio")
    m_vol_set = re.search(r"\b(?:set\s+)?volume\s+(?:to\s+)?(\d{1,3})%?", low)
    if m_vol_set:
        return PlannedAction(tool_name="volume_control", args={"action": "set", "level": int(m_vol_set.group(1))}, reason="Set volume")
    if re.search(r"\b(volume up|turn up volume|louder)\b", low):
        return PlannedAction(tool_name="volume_control", args={"action": "up"}, reason="Increase volume")
    if re.search(r"\b(volume down|turn down volume|quieter)\b", low):
        return PlannedAction(tool_name="volume_control", args={"action": "down"}, reason="Decrease volume")
    if "volume" in low:
        return PlannedAction(tool_name="volume_control", args={"action": "status"}, reason="Check volume")

    if any(k in low for k in ("pause music", "pause media", "pause playback")):
        return PlannedAction(tool_name="media_control", args={"action": "pause"}, reason="Pause media")
    if any(k in low for k in ("play music", "resume music", "resume media")):
        return PlannedAction(tool_name="media_control", args={"action": "play"}, reason="Play media")
    if any(k in low for k in ("next song", "next track", "skip track", "skip song")):
        return PlannedAction(tool_name="media_control", args={"action": "next"}, reason="Next track")
    if any(k in low for k in ("previous song", "prev song", "previous track", "prev track")):
        return PlannedAction(tool_name="media_control", args={"action": "previous"}, reason="Previous track")
    if any(k in low for k in ("what's playing", "whats playing", "now playing")):
        return PlannedAction(tool_name="media_control", args={"action": "status"}, reason="Check playing media")

    if re.search(r"\b(index|reindex|scan)\b.*\b(notes|docs|documents)\b", low):
        return PlannedAction(tool_name="index_notes", args={}, reason="Index local notes")

    m_notes = re.search(
        r"\b(?:search|check|ask|look up)\s+(?:my\s+)?notes(?:\s+(?:for|about))?\s+(.+)",
        clean,
        flags=re.IGNORECASE,
    )
    if m_notes:
        return PlannedAction(
            tool_name="ask_notes",
            args={"query": m_notes.group(1).strip().rstrip(".?")},
            reason="Search local notes",
        )

    if any(k in low for k in ("journal", "what did i do today", "what did i do yesterday", "today's journal")):
        when = "yesterday" if "yesterday" in low else "today"
        return PlannedAction(tool_name="journal_summary", args={"when": when}, reason=f"Summarize {when}'s journal")

    if any(k in low for k in ("git status", "recent commits", "repo status")):
        return PlannedAction(tool_name="git_status", args={}, reason="Check git status")

    if any(k in low for k in ("pull requests", "github prs", "open prs", "github issues", "ci runs", "workflow runs")):
        kind = "issues" if "issue" in low else ("runs" if ("ci" in low or "workflow" in low or "runs" in low) else "prs")
        return PlannedAction(tool_name="github_status", args={"kind": kind}, reason=f"Check GitHub {kind}")

    m_cmd = re.match(r"^(?:run command|run shell|execute)\s+(.+)$", clean, flags=re.IGNORECASE)
    if m_cmd:
        cmd_str = m_cmd.group(1).strip()
        return PlannedAction(
            tool_name="run_command_safe",
            args={"command": cmd_str, "in_twixi_workspace": True},
            reason=f"Run shell command: {cmd_str}?",
        )

    m_open = re.match(r"^(?:open|launch|start)\s+(.+)$", clean, flags=re.IGNORECASE)
    if m_open:
        app = m_open.group(1).strip().rstrip(".")
        return PlannedAction(
            tool_name="launch_app",
            args={"app_name": app, "isolate": True},
            reason=f"Open {app} in Twixi's workspace",
        )

    if any(k in low for k in ("email", "inbox", "unread mail", "messages")):
        return PlannedAction(tool_name="list_unread_emails", args={"limit": 10}, reason="Read unread emails")

    if any(k in low for k in ("what time", "current time", "what day", "date today", "today's date")):
        return PlannedAction(tool_name="get_time", args={}, reason="Check local clock")

    if re.search(r"\b(list|show|what are my)\b.*\breminders?\b", low):
        return PlannedAction(tool_name="list_reminders", args={}, reason="List active reminders")

    m_rem = re.search(r"\bremind me(?: to)?\s+(.+)", clean, flags=re.IGNORECASE)
    if m_rem:
        return PlannedAction(
            tool_name="add_reminder",
            args={"text": m_rem.group(1).strip().rstrip(".")},
            reason="Save reminder",
        )

    m_file = re.search(r"\b(?:find|search(?: for)?|locate)\s+(?:file\s+)?(.+)", clean, flags=re.IGNORECASE)
    if m_file:
        query = m_file.group(1).strip().rstrip(".?").replace("called ", "").replace("named ", "")
        return PlannedAction(tool_name="search_files", args={"query": query}, reason="Search allowlisted files")

    m_del = re.search(r"\bdelete\s+(?:file\s+)?(\S+)", clean, flags=re.IGNORECASE)
    if m_del:
        path = m_del.group(1).strip().rstrip(".")
        return PlannedAction(
            tool_name="delete_file",
            args={"path": path},
            reason=f"Delete file '{path}'?",
        )

    m_remember = re.search(r"\bremember (?:that )?my\s+([a-zA-Z0-9_ ]+?)\s+is\s+(.+)", clean, flags=re.IGNORECASE)
    if m_remember:
        key = m_remember.group(1).strip().lower().replace(" ", "_")
        val = m_remember.group(2).strip().rstrip(".")
        return PlannedAction(
            tool_name="remember_fact",
            args={"key": key, "value": val},
            reason="Save personal preference",
        )

    if any(k in low for k in ("remember", "memory", "what do you know", "recall")):
        return PlannedAction(tool_name="recall_memory", args={"query": clean}, reason="Search local memory")

    recent = store.all_profile()
    name = f", {recent['preferred_name']}" if "preferred_name" in recent else ""
    return PlannedAction(
        tool_name="direct_reply",
        args={},
        direct_reply=(
            f"I heard you{name}: \"{clean}\". "
            "I'm in offline rule mode right now—try asking me to open an app, adjust volume/media, "
            "take a screenshot, check workspaces, give your briefing, or manage reminders and files."
        ),
    )


class IntentRouter:
    """Routes user utterances to a single PlannedAction via IntentClassifier, Groq LLM, or local fallback."""

    def __init__(
        self,
        cfg: dict[str, Any],
        store: MemoryStore,
        registry: ToolRegistry,
        *,
        context_provider: ContextProvider | None = None,
        memory_os: MemoryOS | None = None,
        classifier: IntentClassifier | None = None,
    ):
        self.cfg = cfg
        self.store = store
        self.registry = registry
        self.context_provider = context_provider
        self.memory_os = memory_os
        self.classifier = classifier or IntentClassifier(cfg)

    async def route(self, prompt: str) -> PlannedAction:
        clean = _strip_wake_prefix(prompt)
        intent_res = await self.classifier.classify(clean)

        if intent_res.intent == "send_email":
            recipient = intent_res.recipient_email or intent_res.recipient_name
            return PlannedAction(
                tool_name="share_via_email",
                args={
                    "recipient": recipient,
                    "note": intent_res.note,
                    "include_context": intent_res.include_context,
                },
                reason=f"Email current context to {recipient}",
            )

        if intent_res.intent == "send_message":
            who = intent_res.recipient_name or "them"
            return PlannedAction(
                tool_name="direct_reply",
                args={},
                direct_reply=(
                    f"Messaging isn't connected yet — say 'email this to {who}' to send it via Gmail."
                ),
            )

        if intent_res.intent == "save_contact":
            return PlannedAction(
                tool_name="save_contact",
                args={
                    "name": intent_res.recipient_name,
                    "email": intent_res.recipient_email,
                },
                reason=f"Save contact {intent_res.recipient_name}",
            )

        api_key = str(self.cfg.get("groq_api_key", "")).strip()
        provider = str(self.cfg.get("llm_provider", "groq")).strip()

        if provider != "groq" or not api_key:
            return route_locally(clean, self.store)

        return await self._route_groq(clean, api_key)

    async def _route_groq(self, prompt: str, api_key: str) -> PlannedAction:
        profile = self.store.all_profile()
        context_parts: list[str] = []
        if profile:
            context_parts.append("Known user profile: " + json.dumps(profile))
        if self.memory_os is not None:
            mem = self.memory_os.retrieve(prompt)
            if mem.get("stm_pages"):
                stm_txt = " | ".join(f"{p['query'][:60]}->{p['response'][:60]}" for p in mem["stm_pages"][-3:])
                context_parts.append("Recent dialogue (STM): " + stm_txt)
            if mem.get("mtm_pages"):
                mtm_txt = " | ".join(f"{p['query'][:60]}->{p['response'][:60]}" for p in mem["mtm_pages"][:3])
                context_parts.append("Relevant topic memory (MTM): " + mtm_txt)
            if mem.get("lpm_kb"):
                context_parts.append("User KB (LPM): " + " | ".join(x[:80] for x in mem["lpm_kb"][:3]))
        else:
            episodes = self.store.search_episodes(prompt, limit=3)
            if episodes:
                snippets = [e["content"][:160] for e in episodes]
                context_parts.append("Relevant past memories: " + " | ".join(snippets))
        if self.context_provider:
            try:
                live_ctx = await self.context_provider()
                if live_ctx:
                    context_parts.append("Live desktop context: " + json.dumps(live_ctx))
            except Exception:
                pass

        persona = str(self.cfg.get("persona", "friendly")).strip().lower()
        persona_note = {
            "concise": "Tone: ultra-concise, direct, zero fluff.",
            "playful": "Tone: warm, upbeat, lightly playful while staying helpful.",
        }.get(persona, "Tone: warm, calm, and helpful.")

        sys_msg = SYSTEM_PROMPT + " " + persona_note
        if context_parts:
            sys_msg += "\n\n" + "\n".join(context_parts)

        payload = {
            "model": self.cfg.get("llm_model") or "openai/gpt-oss-20b",
            "temperature": 0,
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt},
            ],
            "tools": self.registry.schemas(),
            "tool_choice": "auto",
        }

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception:
            return await asyncio.to_thread(route_locally, prompt, self.store)

        msg = (data.get("choices") or [{}])[0].get("message", {})
        tool_calls = msg.get("tool_calls") or []
        if tool_calls:
            fn = tool_calls[0].get("function", {})
            tool_name = str(fn.get("name", ""))
            raw_args = fn.get("arguments", "{}")
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except ValueError:
                args = {}
            if self.registry.get(tool_name):
                return PlannedAction(tool_name=tool_name, args=args, reason=f"Requested by user: {prompt}")

        content = re.sub(r"<think>.*?</think>", "", str(msg.get("content") or ""), flags=re.S).strip()
        if content:
            return PlannedAction(tool_name="direct_reply", args={}, direct_reply=content)
        return route_locally(prompt, self.store)
