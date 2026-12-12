"""Deep personal memory & local notes RAG tools for Twixi."""

from __future__ import annotations

import asyncio
import datetime
import os
import re
from pathlib import Path
from typing import Any

from twixi.agent.tools.base import ToolRegistry, ToolSpec
from twixi.memory.store import MemoryStore

INDEXABLE_EXTS = {".md", ".txt", ".rst", ".org", ".py", ".ts", ".js", ".toml", ".yaml", ".yml"}
SKIP_DIRS = {"node_modules", "__pycache__", ".git", ".venv", "venv", "dist", "build"}
MAX_FILE_BYTES = 200_000
MAX_FILES = 500


def _index_roots_sync(roots: list[Path], store: MemoryStore) -> tuple[int, int]:
    indexed = 0
    scanned = 0
    for root in roots:
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS]
            for fname in filenames:
                if scanned >= MAX_FILES:
                    return indexed, scanned
                fpath = Path(dirpath) / fname
                if fpath.suffix.lower() not in INDEXABLE_EXTS:
                    continue
                try:
                    st = fpath.stat()
                except OSError:
                    continue
                if st.st_size > MAX_FILE_BYTES or st.st_size == 0:
                    continue
                scanned += 1
                prev_mtime = store.get_note_mtime(str(fpath))
                if prev_mtime is not None and abs(prev_mtime - st.st_mtime) < 1e-3:
                    continue
                try:
                    text = fpath.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if not text.strip():
                    continue
                title = fpath.stem
                for line in text.splitlines()[:10]:
                    s = line.strip()
                    if s.startswith("#"):
                        title = s.lstrip("#").strip() or title
                        break
                store.upsert_note_doc(str(fpath), title, text, st.st_mtime)
                indexed += 1
    return indexed, scanned


def register_knowledge_tools(
    registry: ToolRegistry, store: MemoryStore, cfg: dict[str, Any]
) -> None:
    allowed_dirs = [Path(p).expanduser().resolve() for p in cfg.get("allowed_dirs", [])]
    raw_notes_dirs = cfg.get("notes_dirs") or cfg.get("allowed_dirs", [])
    notes_dirs = [Path(p).expanduser().resolve() for p in raw_notes_dirs]

    async def index_notes(args: dict[str, Any]) -> str:
        raw_dir = str(args.get("directory", "")).strip()
        if raw_dir:
            target = Path(raw_dir).expanduser().resolve()
            if not any(target == root or root in target.parents for root in allowed_dirs):
                return f"Refused: {target} is outside allowlisted directories."
            roots = [target]
        else:
            roots = notes_dirs
        indexed, scanned = await asyncio.to_thread(_index_roots_sync, roots, store)
        total = store.count_notes()
        return f"Indexed {indexed} updated/new file(s) out of {scanned} scanned ({total} total docs in local knowledge base)."

    async def ask_notes(args: dict[str, Any]) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return "Please provide a topic or question to search in your notes."
        if store.count_notes() == 0:
            await asyncio.to_thread(_index_roots_sync, notes_dirs, store)
        hits = store.search_notes(query, limit=5)
        if not hits:
            return f"No local notes matched '{query}'."
        lines = [f"- {h['title']} ({h['path']}): {h['excerpt']}" for h in hits]
        return "Matching local notes:\n" + "\n".join(lines)

    async def track_entity(args: dict[str, Any]) -> str:
        kind = str(args.get("kind", "note")).strip().lower()
        if kind not in {"person", "project", "preference"}:
            kind = "project"
        name = str(args.get("name", "")).strip()
        note = str(args.get("note", "")).strip()
        if not name or not note:
            return "Need both 'name' and 'note' to track a person or project."
        slug = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_") or "item"
        store.set_profile(f"{kind}:{slug}", f"{name} — {note}")
        store.add_episode(kind, f"{name}: {note}", {"kind": kind, "name": name})
        return f"Saved {kind} note for {name}: {note}"

    async def journal_summary(args: dict[str, Any]) -> str:
        when = str(args.get("when", "today")).strip().lower()
        today = datetime.datetime.now().astimezone().date()
        if when == "yesterday":
            target_date = today - datetime.timedelta(days=1)
        elif when in {"", "today"}:
            target_date = today
        else:
            try:
                target_date = datetime.date.fromisoformat(when)
            except ValueError:
                return "Specify 'today', 'yesterday', or YYYY-MM-DD."

        tz = datetime.datetime.now().astimezone().tzinfo
        start_dt = datetime.datetime.combine(target_date, datetime.time.min, tzinfo=tz)
        end_dt = start_dt + datetime.timedelta(days=1)
        episodes = store.episodes_between(start_dt.timestamp(), end_dt.timestamp(), limit=15)
        jobs = store.jobs_between(start_dt.timestamp(), end_dt.timestamp(), limit=15)

        if not episodes and not jobs:
            return f"No recorded activity or notes for {target_date.isoformat()}."

        lines = [f"Journal for {target_date.isoformat()}:"]
        if jobs:
            done_jobs = [j for j in jobs if j["status"] == "done"]
            lines.append(f"- Completed {len(done_jobs)}/{len(jobs)} task(s):")
            for j in done_jobs[:5]:
                lines.append(f"  - {j['prompt'][:60]} -> {j['summary'][:80]}")
        if episodes:
            lines.append(f"- Recorded {len(episodes)} memory note(s):")
            for ep in episodes[:5]:
                lines.append(f"  - [{ep['kind']}] {ep['content'][:90]}")
        return "\n".join(lines)

    registry.register(
        ToolSpec(
            name="index_notes",
            description="Index local Markdown/text notes and docs in allowlisted folders into Twixi's FTS5 knowledge base.",
            parameters={
                "type": "object",
                "properties": {
                    "directory": {"type": "string", "description": "Optional allowlisted folder to index."}
                },
            },
            risk_level="read",
            handler=index_notes,
            tags=("knowledge", "rag"),
        )
    )
    registry.register(
        ToolSpec(
            name="ask_notes",
            description="Search your indexed local notes, Markdown files, and docs to answer a question.",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Keywords or question to look up."}},
                "required": ["query"],
            },
            risk_level="read",
            handler=ask_notes,
            tags=("knowledge", "rag"),
        )
    )
    registry.register(
        ToolSpec(
            name="track_entity",
            description="Remember a structured note about a person or project for future recall.",
            parameters={
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["person", "project", "preference"]},
                    "name": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["kind", "name", "note"],
            },
            risk_level="read",
            handler=track_entity,
            tags=("knowledge", "memory"),
        )
    )
    registry.register(
        ToolSpec(
            name="journal_summary",
            description="Summarize Twixi's daily journal (completed tasks and notes) for today, yesterday, or a YYYY-MM-DD date.",
            parameters={
                "type": "object",
                "properties": {
                    "when": {"type": "string", "description": "'today', 'yesterday', or YYYY-MM-DD."}
                },
            },
            risk_level="read",
            handler=journal_summary,
            tags=("knowledge", "journal"),
        )
    )
