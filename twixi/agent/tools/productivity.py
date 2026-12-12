"""Developer & productivity tools (Git, GitHub CLI, and approval-gated shell) for Twixi."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable

from twixi.agent.tools.base import ToolRegistry, ToolSpec

ExtensionCaller = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any] | None]]


def _run_sync(cmd: list[str], *, cwd: str | None = None, shell: bool = False, timeout: float = 20.0) -> tuple[int, str, str]:
    proc = subprocess.run(
        cmd if not shell else cmd[0],
        cwd=cwd,
        shell=shell,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def _resolve_allowed_dir(raw: str, allowed_dirs: list[Path]) -> Path | None:
    if not raw.strip():
        return allowed_dirs[0] if allowed_dirs else Path.home()
    target = Path(raw).expanduser().resolve()
    if any(target == root or root in target.parents for root in allowed_dirs):
        return target
    return None


def register_productivity_tools(
    registry: ToolRegistry,
    cfg: dict[str, Any],
    extension_call: ExtensionCaller,
) -> None:
    allowed_dirs = [Path(p).expanduser().resolve() for p in cfg.get("allowed_dirs", [])]
    twixi_ws_cfg = int(cfg.get("twixi_workspace_index", -1))

    async def git_status(args: dict[str, Any]) -> str:
        raw_repo = str(args.get("repo", "")).strip()
        repo_path = _resolve_allowed_dir(raw_repo, allowed_dirs)
        if repo_path is None:
            return f"Refused: '{raw_repo}' is outside allowlisted directories."
        if not repo_path.is_dir():
            return f"Directory does not exist: {repo_path}"
        if not shutil.which("git"):
            return "git is not installed."

        rc, status_out, err = await asyncio.to_thread(_run_sync, ["git", "status", "-sb"], cwd=str(repo_path))
        if rc != 0:
            return err or f"{repo_path} is not a git repository."
        _, log_out, _ = await asyncio.to_thread(_run_sync, ["git", "log", "-n", "5", "--oneline"], cwd=str(repo_path))
        parts = [f"Git status in {repo_path.name}:\n{status_out}"]
        if log_out:
            parts.append("Recent commits:\n" + log_out)
        return "\n\n".join(parts)

    async def github_status(args: dict[str, Any]) -> str:
        kind = str(args.get("kind", "prs")).strip().lower()
        repo = str(args.get("repo", "")).strip()
        if not shutil.which("gh"):
            return "GitHub CLI (`gh`) is not installed."

        cmd_map = {
            "prs": ["gh", "pr", "list", "--limit", "5"],
            "pr": ["gh", "pr", "list", "--limit", "5"],
            "issues": ["gh", "issue", "list", "--limit", "5"],
            "issue": ["gh", "issue", "list", "--limit", "5"],
            "runs": ["gh", "run", "list", "--limit", "5"],
            "ci": ["gh", "run", "list", "--limit", "5"],
        }
        cmd = list(cmd_map.get(kind, cmd_map["prs"]))
        cwd: str | None = None

        if repo:
            if "/" in repo and not repo.startswith("/") and not repo.startswith("~"):
                cmd.extend(["--repo", repo])
            else:
                resolved = _resolve_allowed_dir(repo, allowed_dirs)
                if resolved is None:
                    return f"Refused: '{repo}' is outside allowlisted directories."
                cwd = str(resolved)
        elif allowed_dirs and allowed_dirs[0].is_dir():
            cwd = str(allowed_dirs[0])

        rc, out, err = await asyncio.to_thread(_run_sync, cmd, cwd=cwd, timeout=20.0)
        if rc != 0:
            return err or "gh command failed (ensure `gh auth login` is set up)."
        return out or f"No open {kind} found."

    async def run_command_safe(args: dict[str, Any]) -> str:
        command = str(args.get("command", "")).strip()
        raw_cwd = str(args.get("cwd", "")).strip()
        in_workspace = bool(args.get("in_twixi_workspace", False))
        if not command:
            return "Command cannot be empty."

        cwd_path = _resolve_allowed_dir(raw_cwd, allowed_dirs)
        if cwd_path is None:
            return f"Refused: working directory '{raw_cwd}' is outside allowlisted directories."
        if not cwd_path.is_dir():
            cwd_path = Path.home()

        if in_workspace:
            term = shutil.which("ptyxis") or shutil.which("gnome-terminal") or shutil.which("kgx")
            if term:
                token = uuid.uuid4().hex[:8]
                ext_info = await extension_call(
                    "prepare_sandbox_launch",
                    {
                        "token": token,
                        "hint": Path(term).name,
                        "requested_workspace": twixi_ws_cfg,
                    },
                )
                shell_cmd = f"{command}; echo ''; read -n 1 -s -r -p 'Press any key to close...'"
                if Path(term).name == "ptyxis":
                    argv = [term, "--new-window", "--", "bash", "-lc", shell_cmd]
                else:
                    argv = [term, "--", "bash", "-lc", shell_cmd]
                proc = subprocess.Popen(
                    argv,
                    cwd=str(cwd_path),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                if ext_info and ext_info.get("ok"):
                    await extension_call("attach_sandbox_pid", {"token": token, "pid": proc.pid})
                    ws_num = int((ext_info.get("result") or {}).get("twixi_workspace", 1)) + 1
                    return f"Running `{command}` in a terminal on Twixi's workspace (Workspace {ws_num})."
                return f"Launched `{command}` in terminal."

        rc, out, err = await asyncio.to_thread(_run_sync, [command], cwd=str(cwd_path), shell=True, timeout=30.0)
        combined = "\n".join(part for part in (out, err) if part).strip()
        if len(combined) > 1200:
            combined = combined[:1200] + "\n...(truncated)"
        return f"Exit {rc}:\n{combined}" if combined else f"Command exited with code {rc} (no output)."

    registry.register(
        ToolSpec(
            name="git_status",
            description="Check read-only git status and recent commits for an allowlisted repository folder.",
            parameters={
                "type": "object",
                "properties": {
                    "repo": {"type": "string", "description": "Optional allowlisted folder path."}
                },
            },
            risk_level="read",
            handler=git_status,
            tags=("dev", "git"),
        )
    )
    registry.register(
        ToolSpec(
            name="github_status",
            description="Check read-only GitHub PRs, issues, or CI workflow runs using `gh`.",
            parameters={
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["prs", "issues", "runs"]},
                    "repo": {"type": "string", "description": "Optional owner/repo slug or allowlisted folder path."},
                },
            },
            risk_level="read",
            handler=github_status,
            tags=("dev", "github"),
        )
    )
    registry.register(
        ToolSpec(
            name="run_command_safe",
            description=(
                "Run a shell command in an allowlisted directory (ALWAYS requires user approval). "
                "Set in_twixi_workspace=true to open a visible terminal in Twixi's separate workspace."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to execute."},
                    "cwd": {"type": "string", "description": "Optional allowlisted working directory."},
                    "in_twixi_workspace": {
                        "type": "boolean",
                        "description": "Open a terminal in Twixi's isolated workspace instead of running headless.",
                    },
                },
                "required": ["command"],
            },
            risk_level="confirm_required",
            handler=run_command_safe,
            tags=("dev", "shell"),
        )
    )
