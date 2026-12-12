"""Proactive companion & active desktop context tools for Twixi."""

from __future__ import annotations

import datetime
from typing import Any, Awaitable, Callable

from twixi.agent.tools.base import ToolRegistry, ToolSpec
from twixi.agent.tools.email import _fetch_unread_sync
from twixi.memory.store import MemoryStore

ExtensionCaller = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any] | None]]


def register_context_tools(
    registry: ToolRegistry,
    store: MemoryStore,
    cfg: dict[str, Any],
    extension_call: ExtensionCaller,
) -> None:
    async def get_active_context(_args: dict[str, Any]) -> str:
        resp = await extension_call("get_context", {})
        if not resp or not resp.get("ok"):
            return "Active desktop context unavailable (GNOME Shell extension not connected)."
        res = resp.get("result") or {}
        ws_num = int(res.get("active_workspace", 0)) + 1
        total_ws = int(res.get("total_workspaces", 1))
        twixi_idx = int(res.get("twixi_workspace", -1))
        focus = res.get("focused_window") or {}
        focus_title = focus.get("title") or "(none)"
        focus_app = focus.get("wm_class") or "unknown"
        twixi_wins = res.get("twixi_windows") or []

        lines = [
            f"Active workspace: {ws_num}/{total_ws}",
            f"Focused window: {focus_app} — {focus_title}",
        ]
        if twixi_idx >= 0:
            lines.append(f"Twixi workspace: Workspace {twixi_idx + 1} ({len(twixi_wins)} window(s))")
            for w in twixi_wins[:5]:
                lines.append(f"  - {w.get('wm_class') or 'app'}: {w.get('title') or '(untitled)'}")
        return "\n".join(lines)

    async def daily_briefing(_args: dict[str, Any]) -> str:
        now = datetime.datetime.now().astimezone()
        parts: list[str] = [now.strftime("Briefing for %A, %b %d at %I:%M %p:")]

        reminders = store.list_reminders()
        if reminders:
            parts.append(
                f"- Reminders ({len(reminders)}): "
                + "; ".join(
                    f"{r['text']}" + (f" (due {r['due_at']})" if r.get("due_at") else "")
                    for r in reminders[:5]
                )
            )
        else:
            parts.append("- Reminders: none pending.")

        if cfg.get("imap_host") and cfg.get("imap_user") and cfg.get("imap_password"):
            import asyncio

            try:
                email_summary = await asyncio.to_thread(_fetch_unread_sync, cfg, 3)
                parts.append("- " + email_summary.replace("\n", " "))
            except Exception as exc:
                parts.append(f"- Unread emails: unavailable ({exc})")

        episodes = store.recent_episodes(limit=2)
        if episodes:
            parts.append("- Recent notes: " + " | ".join(e["content"][:80] for e in episodes))

        resp = await extension_call("get_context", {})
        if resp and resp.get("ok"):
            res = resp.get("result") or {}
            ws_num = int(res.get("active_workspace", 0)) + 1
            twixi_wins = res.get("twixi_windows") or []
            if twixi_wins:
                parts.append(f"- Twixi workspace has {len(twixi_wins)} background window(s) open.")
            else:
                parts.append(f"- You're on Workspace {ws_num}.")

        return "\n".join(parts)

    registry.register(
        ToolSpec(
            name="get_active_context",
            description="Check the user's current workspace, focused window/app, and Twixi's background workspace windows.",
            parameters={"type": "object", "properties": {}},
            risk_level="read",
            handler=get_active_context,
            tags=("context", "workspace"),
        )
    )
    registry.register(
        ToolSpec(
            name="daily_briefing",
            description="Give a concise daily briefing of reminders, recent notes, unread emails (if configured), and workspace status.",
            parameters={"type": "object", "properties": {}},
            risk_level="read",
            handler=daily_briefing,
            tags=("context", "proactive"),
        )
    )
