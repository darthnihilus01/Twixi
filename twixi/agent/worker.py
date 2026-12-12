"""Non-blocking background job worker with approval gating and timeouts."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from twixi.agent.tools.base import ToolRegistry
from twixi.memory.store import MemoryStore

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass
class PlannedAction:
    tool_name: str
    args: dict[str, Any]
    reason: str = ""
    direct_reply: str | None = None


class JobWorker:
    """Executes agent jobs in the background without stealing focus or blocking IPC."""

    def __init__(
        self,
        store: MemoryStore,
        registry: ToolRegistry,
        on_event: EventCallback,
        *,
        job_timeout_s: float = 120.0,
        approval_timeout_s: float = 120.0,
    ):
        self.store = store
        self.registry = registry
        self.on_event = on_event
        self.job_timeout_s = job_timeout_s
        self.approval_timeout_s = approval_timeout_s
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._approval_waiters: dict[str, asyncio.Future[bool]] = {}

    def active_job_count(self) -> int:
        return sum(1 for t in self._tasks.values() if not t.done())

    async def submit(self, prompt: str, action: PlannedAction) -> str:
        job_id = self.store.create_job(prompt, tool_name=action.tool_name)
        await self.on_event(
            {
                "event": "job_started",
                "job_id": job_id,
                "prompt": prompt,
                "tool_name": action.tool_name,
            }
        )
        task = asyncio.create_task(self._run_job(job_id, prompt, action))
        self._tasks[job_id] = task
        task.add_done_callback(lambda _t, jid=job_id: self._tasks.pop(jid, None))
        return job_id

    async def resolve_approval(self, approval_id: str, approved: bool) -> bool:
        resolved = self.store.resolve_approval(approval_id, approved)
        waiter = self._approval_waiters.pop(approval_id, None)
        if waiter and not waiter.done():
            waiter.set_result(approved)
        if resolved:
            await self.on_event(
                {
                    "event": "approval_resolved",
                    "approval_id": approval_id,
                    "job_id": resolved["job_id"],
                    "approved": approved,
                }
            )
            return True
        return False

    async def cancel_job(self, job_id: str) -> bool:
        task = self._tasks.get(job_id)
        if not task or task.done():
            return False
        task.cancel()
        return True

    async def wait_for_job(self, job_id: str) -> dict[str, Any] | None:
        task = self._tasks.get(job_id)
        if task:
            await task
        return self.store.get_job(job_id)

    async def _run_job(self, job_id: str, prompt: str, action: PlannedAction) -> None:
        self.store.update_job(job_id, status="running", tool_name=action.tool_name)
        try:
            if action.direct_reply is not None:
                summary = action.direct_reply
            else:
                tool = self.registry.get(action.tool_name)
                if not tool:
                    raise RuntimeError(f"Unknown tool: {action.tool_name}")

                if tool.risk_level == "confirm_required":
                    approval_id = self.store.create_approval(
                        job_id=job_id,
                        tool_name=tool.name,
                        args=action.args,
                        reason=action.reason or f"Run {tool.name} with {action.args}",
                    )
                    loop = asyncio.get_running_loop()
                    waiter: asyncio.Future[bool] = loop.create_future()
                    self._approval_waiters[approval_id] = waiter
                    self.store.update_job(job_id, status="needs_approval")
                    await self.on_event(
                        {
                            "event": "approval_required",
                            "approval_id": approval_id,
                            "job_id": job_id,
                            "tool_name": tool.name,
                            "args": action.args,
                            "reason": action.reason or f"Allow Twixi to run {tool.name}?",
                        }
                    )
                    try:
                        approved = await asyncio.wait_for(waiter, timeout=self.approval_timeout_s)
                    except asyncio.TimeoutError:
                        self._approval_waiters.pop(approval_id, None)
                        self.store.resolve_approval(approval_id, False)
                        approved = False

                    if not approved:
                        summary = f"Cancelled: '{tool.name}' was not approved."
                        self.store.update_job(job_id, status="cancelled", summary=summary)
                        await self.on_event(
                            {"event": "job_done", "job_id": job_id, "status": "cancelled", "summary": summary}
                        )
                        return

                    self.store.update_job(job_id, status="running")

                await self.on_event(
                    {
                        "event": "job_progress",
                        "job_id": job_id,
                        "message": f"Running {tool.name}...",
                    }
                )
                summary = await asyncio.wait_for(tool.handler(action.args), timeout=self.job_timeout_s)

            self.store.update_job(job_id, status="done", summary=summary)
            self.store.add_episode(
                "task",
                f"User: {prompt}\nTwixi: {summary}",
                metadata={"job_id": job_id, "tool_name": action.tool_name},
            )
            await self.on_event(
                {
                    "event": "job_done",
                    "job_id": job_id,
                    "status": "done",
                    "tool_name": action.tool_name,
                    "summary": summary,
                }
            )
        except asyncio.CancelledError:
            self.store.update_job(job_id, status="cancelled", summary="Job cancelled.")
            await self.on_event(
                {"event": "job_done", "job_id": job_id, "status": "cancelled", "summary": "Job cancelled."}
            )
        except Exception as exc:
            err = str(exc)
            self.store.update_job(job_id, status="error", error=err)
            await self.on_event(
                {"event": "job_done", "job_id": job_id, "status": "error", "summary": f"Error: {err}", "error": err}
            )
