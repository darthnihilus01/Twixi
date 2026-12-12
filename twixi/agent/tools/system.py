"""Safe local system tools for Twixi (files, reminders, notes, memory, time)."""

from __future__ import annotations

import asyncio
import datetime
import os
from pathlib import Path
from typing import Any

from twixi.agent.tools.base import ToolRegistry, ToolSpec
from twixi.memory.store import MemoryStore


def register_system_tools(
    registry: ToolRegistry, store: MemoryStore, cfg: dict[str, Any]
) -> None:
    allowed_dirs = [Path(p).expanduser().resolve() for p in cfg.get("allowed_dirs", [])]

    async def get_time(_args: dict[str, Any]) -> str:
        now = datetime.datetime.now().astimezone()
        return now.strftime("It is %A, %B %d, %Y at %I:%M %p %Z.")

    async def search_files(args: dict[str, Any]) -> str:
        query = str(args.get("query", "")).strip().lower()
        if not query:
            return "Please provide a filename keyword to search for."

        def _scan() -> list[str]:
            matches: list[str] = []
            for root in allowed_dirs:
                if not root.exists():
                    continue
                for dirpath, dirnames, filenames in os.walk(root):
                    # Skip hidden and heavy build directories
                    dirnames[:] = [
                        d for d in dirnames if not d.startswith(".") and d not in {"node_modules", "__pycache__"}
                    ]
                    for fname in filenames:
                        if query in fname.lower():
                            matches.append(os.path.join(dirpath, fname))
                            if len(matches) >= 15:
                                return matches
            return matches

        matches = await asyncio.to_thread(_scan)
        if not matches:
            return f"No files matching '{query}' found in allowlisted folders."
        return "Found files:\n" + "\n".join(f"- {m}" for m in matches)

    async def add_reminder(args: dict[str, Any]) -> str:
        text = str(args.get("text", "")).strip()
        due_at = str(args.get("due_at", "")).strip()
        if not text:
            return "Reminder text cannot be empty."
        rid = store.add_reminder(text, due_at)
        suffix = f" (due: {due_at})" if due_at else ""
        return f"Saved reminder #{rid}: {text}{suffix}"

    async def list_reminders(_args: dict[str, Any]) -> str:
        items = store.list_reminders()
        if not items:
            return "You have no active reminders."
        lines = []
        for item in items:
            due = f" — due {item['due_at']}" if item["due_at"] else ""
            lines.append(f"- #{item['id']}: {item['text']}{due}")
        return "Active reminders:\n" + "\n".join(lines)

    async def remember_fact(args: dict[str, Any]) -> str:
        key = str(args.get("key", "")).strip()
        value = str(args.get("value", "")).strip()
        if not key or not value:
            return "Need both key and value to save a memory fact."
        store.set_profile(key, value)
        store.add_episode("note", f"{key}: {value}")
        return f"Remembered {key} = {value}."

    async def recall_memory(args: dict[str, Any]) -> str:
        query = str(args.get("query", "")).strip()
        hits = store.search_episodes(query, limit=5) if query else store.recent_episodes(limit=5)
        profile = store.all_profile()
        parts: list[str] = []
        if profile:
            parts.append("Profile:\n" + "\n".join(f"- {k}: {v}" for k, v in profile.items()))
        if hits:
            parts.append("Recent/matching memory:\n" + "\n".join(f"- [{h['kind']}] {h['content']}" for h in hits))
        return "\n\n".join(parts) if parts else "I don't have any saved memories matching that yet."

    async def delete_file(args: dict[str, Any]) -> str:
        raw_path = str(args.get("path", "")).strip()
        if not raw_path:
            return "No file path provided."
        target = Path(raw_path).expanduser().resolve()
        if not any(target == root or root in target.parents for root in allowed_dirs):
            return f"Refused: {target} is outside allowlisted directories."
        if not target.exists():
            return f"File does not exist: {target}"
        target.unlink()
        return f"Deleted file: {target}"

    registry.register(
        ToolSpec(
            name="get_time",
            description="Get the current local date and time.",
            parameters={"type": "object", "properties": {}},
            risk_level="read",
            handler=get_time,
        )
    )
    registry.register(
        ToolSpec(
            name="search_files",
            description="Search filenames inside the user's allowlisted directories (e.g., Documents, Downloads).",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Substring to match in filenames."}},
                "required": ["query"],
            },
            risk_level="read",
            handler=search_files,
        )
    )
    registry.register(
        ToolSpec(
            name="add_reminder",
            description="Save a reminder for the user in local Twixi memory.",
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "What to remind the user about."},
                    "due_at": {"type": "string", "description": "Optional due date/time text."},
                },
                "required": ["text"],
            },
            risk_level="read",
            handler=add_reminder,
        )
    )
    registry.register(
        ToolSpec(
            name="list_reminders",
            description="List all active (not done) reminders.",
            parameters={"type": "object", "properties": {}},
            risk_level="read",
            handler=list_reminders,
        )
    )
    registry.register(
        ToolSpec(
            name="remember_fact",
            description="Store a persistent personal fact or preference about the user locally.",
            parameters={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "Short key, e.g., preferred_name or coffee_order."},
                    "value": {"type": "string", "description": "Fact value to remember."},
                },
                "required": ["key", "value"],
            },
            risk_level="read",
            handler=remember_fact,
        )
    )
    registry.register(
        ToolSpec(
            name="recall_memory",
            description="Search Twixi's local personal memory and profile.",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Topic or keyword to search for."}},
            },
            risk_level="read",
            handler=recall_memory,
        )
    )
    registry.register(
        ToolSpec(
            name="delete_file",
            description="Delete a file inside allowlisted directories (ALWAYS requires user approval).",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Path to file to delete."}},
                "required": ["path"],
            },
            risk_level="confirm_required",
            handler=delete_file,
        )
    )
