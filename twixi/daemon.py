"""Main Twixi daemon coordinating IPC, voice input, memory, router, and background workers."""

from __future__ import annotations

import asyncio
import datetime
import shutil
import signal
import subprocess
import uuid
from typing import Any

from twixi.agent.intent import IntentClassifier
from twixi.agent.router import IntentRouter
from twixi.agent.tools.base import ToolRegistry
from twixi.agent.tools.context import register_context_tools
from twixi.agent.tools.desktop import register_desktop_tools
from twixi.agent.tools.email import register_email_tools
from twixi.agent.tools.knowledge import register_knowledge_tools
from twixi.agent.tools.productivity import register_productivity_tools
from twixi.agent.tools.system import register_system_tools
from twixi.agent.worker import JobWorker
from twixi.bridge import BridgeServer, capture_current_context
from twixi.config import ensure_bridge_token
from twixi.ipc import IPCServer
from twixi.memory.os_memory import MemoryOS
from twixi.memory.store import MemoryStore
from twixi.voice import VoiceListener


class TwixiDaemon:
    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg
        self.store = MemoryStore(cfg["memory_db_path"])
        self.memory_os = MemoryOS(self.store, cfg=cfg)
        self.registry = ToolRegistry()
        self._ext_waiters: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._job_prompts: dict[str, str] = {}
        self._nudged_reminders: set[int] = set()
        self._proactive_task: asyncio.Task[None] | None = None
        self._tts_muted: bool = not bool(cfg.get("tts_enabled", True))
        self._voice_enabled: bool = False

        self.bridge: BridgeServer | None = None
        if bool(cfg.get("bridge_enabled", True)):
            token = ensure_bridge_token(cfg)
            self.bridge = BridgeServer(
                host="127.0.0.1",
                port=int(cfg.get("bridge_port", 17499)),
                token=token,
                stale_s=float(cfg.get("bridge_stale_s", 60)),
            )

        register_system_tools(self.registry, self.store, cfg)
        register_email_tools(
            self.registry,
            cfg,
            store=self.store,
            context_provider=self._capture_share_context,
        )
        register_desktop_tools(self.registry, cfg, self.request_extension)
        register_context_tools(self.registry, self.store, cfg, self.request_extension)
        register_knowledge_tools(self.registry, self.store, cfg)
        register_productivity_tools(self.registry, cfg, self.request_extension)

        self.router = IntentRouter(
            cfg,
            self.store,
            self.registry,
            context_provider=self._get_live_context,
            memory_os=self.memory_os,
            classifier=IntentClassifier(cfg),
        )
        self.ipc = IPCServer(cfg["socket_path"], self._handle_ipc_command)
        self.worker = JobWorker(
            self.store,
            self.registry,
            self._handle_worker_event,
            job_timeout_s=float(cfg.get("job_timeout_s", 120)),
            approval_timeout_s=float(cfg.get("approval_timeout_s", 120)),
        )
        self._loop: asyncio.AbstractEventLoop | None = None
        self._voice: VoiceListener | None = None
        self._current_state = "idle"
        self._last_message = ""
        self._stop_event = asyncio.Event()

    async def request_extension(
        self, action: str, params: dict[str, Any] | None = None, timeout: float = 1.5
    ) -> dict[str, Any] | None:
        """Send an extension_request over IPC and await the GNOME extension's response."""
        req_id = uuid.uuid4().hex[:8]
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._ext_waiters[req_id] = fut
        try:
            await self.ipc.broadcast(
                {
                    "event": "extension_request",
                    "req_id": req_id,
                    "action": action,
                    "params": params or {},
                }
            )
            return await asyncio.wait_for(fut, timeout=timeout)
        except (asyncio.TimeoutError, Exception):
            return None
        finally:
            self._ext_waiters.pop(req_id, None)

    async def _get_live_context(self) -> dict[str, Any] | None:
        merged: dict[str, Any] = {}
        resp = await self.request_extension("get_context", {}, timeout=0.6)
        if resp and resp.get("ok") and resp.get("result"):
            merged.update(resp["result"])
        if self.bridge is not None:
            bctx = self.bridge.latest_context()
            if bctx:
                merged["browser_tab"] = {
                    k: bctx[k] for k in ("url", "title", "selection", "excerpt") if bctx.get(k)
                }
        return merged or None

    async def _capture_share_context(self) -> dict[str, Any]:
        return await capture_current_context(self.bridge, self.request_extension)

    async def _set_state(self, state: str, message: str = "") -> None:
        self._current_state = state
        self._last_message = message
        await self.ipc.broadcast({"event": "state_changed", "state": state, "message": message})

    def _notify(self, title: str, body: str) -> None:
        if self.cfg.get("desktop_notifications", True) and shutil.which("notify-send"):
            subprocess.Popen(
                ["notify-send", "-a", "Twixi", "-t", "5000", title, body[:240]],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    def _speak(self, text: str) -> None:
        if self._tts_muted:
            return
        from twixi.tts import speak_async

        speak_async(text, self.cfg)

    async def _handle_worker_event(self, event: dict[str, Any]) -> None:
        await self.ipc.broadcast(event)
        etype = event.get("event")
        if etype == "job_started":
            jid = str(event.get("job_id", ""))
            prompt_txt = str(event.get("prompt", ""))
            if jid:
                self._job_prompts[jid] = prompt_txt
            await self._set_state("working", f"Working on: {prompt_txt[:60]}")
        elif etype == "approval_required":
            await self._set_state("needs_approval", event.get("reason", "Approval required"))
            self._notify("Twixi needs approval", event.get("reason", "Approve action in corner widget"))
        elif etype == "job_done":
            jid = str(event.get("job_id", ""))
            orig_prompt = self._job_prompts.pop(jid, "")
            summary = event.get("summary", "Done.")
            status = event.get("status", "done")
            next_state = "done" if status == "done" else ("error" if status == "error" else "idle")
            await self._set_state(next_state, summary)
            self._notify(f"Twixi ({status})", summary)
            if status == "done":
                if orig_prompt:
                    self.memory_os.add_dialogue(orig_prompt, summary)
                self._speak(summary)

    async def submit_prompt(self, prompt: str) -> dict[str, Any]:
        prompt = prompt.strip()
        if not prompt:
            return {"ok": False, "error": "empty_prompt"}
        await self._set_state("thinking", f"Understanding: {prompt[:60]}")
        action = await self.router.route(prompt)
        job_id = await self.worker.submit(prompt, action)
        return {"ok": True, "job_id": job_id, "tool_name": action.tool_name}

    async def _handle_ipc_command(self, msg: dict[str, Any]) -> dict[str, Any]:
        cmd = str(msg.get("cmd", "")).strip()
        if cmd == "ping":
            return {"ok": True, "state": self._current_state}
        if cmd == "extension_response":
            req_id = str(msg.get("req_id", ""))
            fut = self._ext_waiters.get(req_id)
            if fut and not fut.done():
                fut.set_result({"ok": bool(msg.get("ok", False)), "result": msg.get("result") or {}})
            return {"ok": True}
        if cmd == "get_state":
            return {
                "ok": True,
                "state": self._current_state,
                "message": self._last_message,
                "tts_muted": self._tts_muted,
                "voice_enabled": self._voice_enabled,
                "active_jobs": self.worker.active_job_count(),
                "pending_approvals": self.store.list_pending_approvals(),
                "recent_jobs": self.store.list_jobs(limit=5),
                "ipc_clients": len(self.ipc._clients),
                "bridge_bound_port": self.bridge.bound_port if self.bridge else None,
                "bridge_has_context": bool(self.bridge.latest_context()) if self.bridge else False,
            }
        if cmd == "toggle_voice":
            new_state = self._set_voice_enabled(not self._voice_enabled)
            await self.ipc.broadcast({"event": "voice_state", "enabled": new_state})
            return {"ok": True, "voice_enabled": new_state}
        if cmd == "set_voice_enabled":
            new_state = self._set_voice_enabled(bool(msg.get("enabled", True)))
            await self.ipc.broadcast({"event": "voice_state", "enabled": new_state})
            return {"ok": True, "voice_enabled": new_state}
        if cmd == "toggle_tts":
            self._tts_muted = not self._tts_muted
            await self.ipc.broadcast({"event": "tts_state", "muted": self._tts_muted})
            return {"ok": True, "tts_muted": self._tts_muted}
        if cmd == "set_tts_muted":
            self._tts_muted = bool(msg.get("muted", True))
            await self.ipc.broadcast({"event": "tts_state", "muted": self._tts_muted})
            return {"ok": True, "tts_muted": self._tts_muted}
        if cmd == "ask":
            return await self.submit_prompt(str(msg.get("prompt", "")))
        if cmd == "approve":
            ok = await self.worker.resolve_approval(str(msg.get("approval_id", "")), True)
            return {"ok": ok}
        if cmd == "deny":
            ok = await self.worker.resolve_approval(str(msg.get("approval_id", "")), False)
            return {"ok": ok}
        if cmd == "cancel_job":
            ok = await self.worker.cancel_job(str(msg.get("job_id", "")))
            return {"ok": ok}
        if cmd == "dismiss":
            await self._set_state("idle", "")
            return {"ok": True}
        return {"ok": False, "error": f"unknown_cmd: {cmd}"}

    def _on_voice_transcript(self, text: str) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self.ipc.broadcast({"event": "transcript", "text": text}), self._loop
            )
            asyncio.run_coroutine_threadsafe(self.submit_prompt(text), self._loop)

    def _on_voice_level(self, level: float) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self.ipc.broadcast({"event": "level", "value": round(level, 3)}), self._loop
            )

    def _on_voice_state(self, state: str, message: str) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._set_state(state, message), self._loop)

    def _on_voice_error(self, message: str) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self.ipc.broadcast({"event": "error", "message": message}), self._loop
            )

    @staticmethod
    def _is_reminder_due(due_at: str, now: datetime.datetime) -> bool:
        raw = due_at.strip()
        if not raw:
            return False
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                parsed = datetime.datetime.strptime(raw, fmt)
                return parsed <= now.replace(tzinfo=None)
            except ValueError:
                continue
        try:
            parsed_iso = datetime.datetime.fromisoformat(raw)
            cmp_now = now if parsed_iso.tzinfo else now.replace(tzinfo=None)
            return parsed_iso <= cmp_now
        except ValueError:
            return False

    async def check_proactive_nudges(self) -> list[str]:
        """Surface due reminders gently without stealing window focus."""
        if self._current_state not in {"idle", "done"}:
            return []
        now = datetime.datetime.now().astimezone()
        triggered: list[str] = []
        for rem in self.store.list_reminders():
            rid = int(rem["id"])
            if rid in self._nudged_reminders:
                continue
            if self._is_reminder_due(str(rem.get("due_at", "")), now):
                self._nudged_reminders.add(rid)
                triggered.append(rem["text"])
        if triggered:
            msg = "Reminder due: " + "; ".join(triggered[:3])
            await self._set_state("done", msg)
            self._notify("Twixi Reminder", msg)
        return triggered

    async def _proactive_loop(self) -> None:
        interval = max(10, int(self.cfg.get("proactive_check_interval_s", 60)))
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
                break
            except asyncio.TimeoutError:
                await self.check_proactive_nudges()

    def _ensure_voice_listener(self) -> VoiceListener:
        if self._voice is None:
            self._voice = VoiceListener(
                self.cfg,
                on_transcript=self._on_voice_transcript,
                on_level=self._on_voice_level,
                on_state=self._on_voice_state,
                on_error=self._on_voice_error,
            )
        return self._voice

    def _set_voice_enabled(self, enabled: bool) -> bool:
        voice = self._ensure_voice_listener()
        self._voice_enabled = voice.set_enabled(enabled)
        return self._voice_enabled

    async def run(self, *, enable_voice: bool = True) -> None:
        self._loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                self._loop.add_signal_handler(sig, self._stop_event.set)
            except NotImplementedError:
                pass

        await self.ipc.start()
        print(f"[twixi] daemon listening on {self.cfg['socket_path']}", flush=True)

        if self.bridge is not None:
            await self.bridge.start()
            print(f"[twixi] browser bridge listening on http://127.0.0.1:{self.bridge.bound_port}", flush=True)

        if self.cfg.get("proactive_nudges", True):
            self._proactive_task = asyncio.create_task(self._proactive_loop())

        if enable_voice and bool(self.cfg.get("wake_word_enabled", True)):
            wake_phrase = str(self.cfg.get("wake_word", "hey twixi"))
            if self._set_voice_enabled(True):
                print(
                    f"[twixi] always-on voice listening active (say '{wake_phrase}')",
                    flush=True,
                )
            else:
                print("[twixi] voice listener unavailable; IPC/CLI mode still active", flush=True)

        await self._stop_event.wait()
        await self.shutdown()

    async def shutdown(self) -> None:
        if self._proactive_task and not self._proactive_task.done():
            self._proactive_task.cancel()
            try:
                await self._proactive_task
            except asyncio.CancelledError:
                pass
        if self._voice:
            self._voice.stop()
        if self.bridge is not None:
            await self.bridge.stop()
        await self.ipc.stop()
        self.store.close()
