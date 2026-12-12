"""Desktop, workspace-isolation, media, volume, and screenshot tools for Twixi."""

from __future__ import annotations

import asyncio
import configparser
import datetime
import os
import shlex
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable

from twixi.agent.tools.base import ToolRegistry, ToolSpec

ExtensionCaller = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any] | None]]

DESKTOP_APP_DIRS = (
    Path.home() / ".local/share/applications",
    Path.home() / ".local/share/flatpak/exports/share/applications",
    Path("/var/lib/flatpak/exports/share/applications"),
    Path("/usr/share/applications"),
)


def find_desktop_entry(app_query: str) -> tuple[str, str, list[str]] | None:
    """Resolve an app name to (desktop_id, display_name, exec_argv)."""
    query = app_query.strip().lower()
    if not query:
        return None

    best_exact: tuple[str, str, list[str]] | None = None
    best_partial: tuple[str, str, list[str]] | None = None

    for directory in DESKTOP_APP_DIRS:
        if not directory.exists():
            continue
        for desktop_file in sorted(directory.glob("*.desktop")):
            parser = configparser.ConfigParser(interpolation=None)
            try:
                parser.read(desktop_file, encoding="utf-8")
            except (configparser.Error, OSError):
                continue
            if not parser.has_section("Desktop Entry"):
                continue
            sec = parser["Desktop Entry"]
            if sec.get("NoDisplay", "").lower() == "true" or sec.get("Hidden", "").lower() == "true":
                continue
            if sec.get("Type", "Application") != "Application":
                continue

            name = sec.get("Name", desktop_file.stem).strip()
            exec_raw = sec.get("Exec", "").strip()
            if not exec_raw:
                continue

            # Strip freedesktop field codes (%u, %U, %f, %F, etc.)
            argv = [tok for tok in shlex.split(exec_raw) if not tok.startswith("%")]
            if not argv:
                continue

            stem = desktop_file.stem.lower()
            name_low = name.lower()
            bin_low = Path(argv[0]).name.lower()

            entry = (desktop_file.name, name, argv)
            if query in (stem, name_low, bin_low):
                best_exact = entry
                break
            if best_partial is None and (query in stem or query in name_low or query in bin_low):
                best_partial = entry
        if best_exact:
            break

    return best_exact or best_partial


def _run_cmd_sync(cmd: list[str], timeout: float = 5.0) -> tuple[int, str, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def _is_path_allowed(target: Path, allowed_dirs: list[Path]) -> bool:
    return any(target == root or root in target.parents for root in allowed_dirs)


def register_desktop_tools(
    registry: ToolRegistry,
    cfg: dict[str, Any],
    extension_call: ExtensionCaller,
) -> None:
    allowed_dirs = [Path(p).expanduser().resolve() for p in cfg.get("allowed_dirs", [])]
    isolate_default = bool(cfg.get("isolate_twixi_workspace", True))
    twixi_ws_cfg = int(cfg.get("twixi_workspace_index", -1))

    async def _launch_isolated(
        argv: list[str],
        *,
        hint: str,
        label: str,
        isolate: bool,
        cwd: str | None = None,
    ) -> str:
        token = uuid.uuid4().hex[:8]
        ext_info: dict[str, Any] | None = None
        if isolate:
            ext_info = await extension_call(
                "prepare_sandbox_launch",
                {
                    "token": token,
                    "hint": hint,
                    "requested_workspace": twixi_ws_cfg,
                },
            )

        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        if isolate and ext_info and ext_info.get("ok"):
            await extension_call(
                "attach_sandbox_pid",
                {"token": token, "pid": proc.pid},
            )
            res = ext_info.get("result") or {}
            twixi_ws = int(res.get("twixi_workspace", 1)) + 1
            return (
                f"Opened {label} in Twixi's workspace (Workspace {twixi_ws}) "
                "without disturbing your current window."
            )
        if isolate:
            return f"Launched {label} (GNOME Shell extension not connected for workspace pinning)."
        return f"Launched {label}."

    async def launch_app(args: dict[str, Any]) -> str:
        app_name = str(args.get("app_name", "")).strip()
        if not app_name:
            return "Please tell me which app to open."
        isolate = bool(args.get("isolate", isolate_default))

        entry = await asyncio.to_thread(find_desktop_entry, app_name)
        if entry:
            desktop_id, display_name, exec_argv = entry
            # Prefer gtk-launch when available so environment/dbus activation works cleanly;
            # fall back to exec_argv directly.
            if shutil.which("gtk-launch"):
                argv = ["gtk-launch", desktop_id]
            else:
                argv = exec_argv
            hint = Path(exec_argv[0]).name
            return await _launch_isolated(argv, hint=hint, label=display_name, isolate=isolate)

        # Fallback: direct binary on PATH
        binary = shutil.which(app_name)
        if binary:
            return await _launch_isolated([binary], hint=Path(binary).name, label=app_name, isolate=isolate)
        return f"Could not find an installed application matching '{app_name}'."

    async def open_in_twixi_workspace(args: dict[str, Any]) -> str:
        raw_path = str(args.get("path", "")).strip()
        app_pref = str(args.get("app", "")).strip().lower()
        if not raw_path:
            return "Please specify a file or folder path to open in Twixi's workspace."

        target = Path(raw_path).expanduser().resolve()
        if not _is_path_allowed(target, allowed_dirs):
            return f"Refused: {target} is outside allowlisted directories."
        if not target.exists():
            return f"Path does not exist: {target}"

        # Choose editor/terminal explicitly so it spawns a new isolated window
        if app_pref in {"code", "vscode"} and shutil.which("code"):
            argv = ["code", "--new-window", str(target)]
            hint, label = "code", f"VS Code ({target.name})"
        elif app_pref in {"terminal", "ptyxis", "gnome-terminal"}:
            term = shutil.which("ptyxis") or shutil.which("gnome-terminal") or shutil.which("kgx")
            if not term:
                return "No supported GNOME terminal binary found."
            cwd = str(target if target.is_dir() else target.parent)
            argv = [term, "--new-window"] if Path(term).name == "ptyxis" else [term]
            hint, label = Path(term).name, f"Terminal in {target.name}"
            return await _launch_isolated(argv, hint=hint, label=label, isolate=True, cwd=cwd)
        elif shutil.which("code") and target.is_dir():
            argv = ["code", "--new-window", str(target)]
            hint, label = "code", f"VS Code ({target.name})"
        elif shutil.which("gnome-text-editor") and target.is_file():
            argv = ["gnome-text-editor", "--new-window", str(target)]
            hint, label = "gnome-text-editor", f"Text Editor ({target.name})"
        elif shutil.which("xdg-open"):
            argv = ["xdg-open", str(target)]
            hint, label = "", target.name
        else:
            return "No editor or xdg-open available to open that path."

        return await _launch_isolated(argv, hint=hint, label=label, isolate=True)

    async def edit_file(args: dict[str, Any]) -> str:
        raw_path = str(args.get("path", "")).strip()
        find_text = str(args.get("find_text", ""))
        replace_text = str(args.get("replace_text", ""))
        if not raw_path or not find_text:
            return "Both 'path' and 'find_text' are required to edit a file."

        target = Path(raw_path).expanduser().resolve()
        if not _is_path_allowed(target, allowed_dirs):
            return f"Refused: {target} is outside allowlisted directories."
        if not target.is_file():
            return f"File does not exist: {target}"

        content = target.read_text(encoding="utf-8")
        if find_text not in content:
            return f"Could not find the target snippet in {target.name}."
        updated = content.replace(find_text, replace_text, 1)
        target.write_text(updated, encoding="utf-8")
        return f"Updated {target} cleanly without touching your active window."

    async def workspace_control(args: dict[str, Any]) -> str:
        action = str(args.get("action", "status")).strip().lower()
        target = str(args.get("target", "")).strip().lower()

        if action == "status":
            resp = await extension_call("get_context", {})
            if not resp or not resp.get("ok"):
                return "GNOME Shell extension is not connected right now."
            res = resp["result"]
            active_num = int(res.get("active_workspace", 0)) + 1
            total = int(res.get("total_workspaces", 1))
            twixi_idx = int(res.get("twixi_workspace", -1))
            twixi_str = f"Workspace {twixi_idx + 1}" if twixi_idx >= 0 else "not yet created"
            wins = res.get("twixi_windows") or []
            return (
                f"You are on Workspace {active_num} of {total}. "
                f"Twixi's workspace is {twixi_str} ({len(wins)} window(s) open)."
            )

        if action in {"peek_twixi", "twixi"}:
            resp = await extension_call("switch_workspace", {"target": "twixi"})
            if not resp or not resp.get("ok"):
                return "Could not switch to Twixi's workspace (GNOME extension not connected)."
            ws_num = int(resp["result"].get("active_workspace", 0)) + 1
            return f"Switched to Twixi's workspace (Workspace {ws_num})."

        if action == "bring_here":
            resp = await extension_call("bring_twixi_windows", {})
            if not resp or not resp.get("ok"):
                return "Could not move Twixi windows (GNOME extension not connected)."
            moved = int(resp["result"].get("moved", 0))
            return f"Moved {moved} Twixi window(s) to your current workspace."

        if action == "switch":
            params: dict[str, Any] = {}
            if target in {"next", "right"}:
                params["target"] = "next"
            elif target in {"prev", "previous", "left"}:
                params["target"] = "prev"
            elif target in {"twixi", "sandbox", "second"}:
                params["target"] = "twixi"
            elif target.isdigit():
                params["index"] = max(0, int(target) - 1)
            else:
                return f"Unknown workspace target '{target}'. Use next, prev, twixi, or a workspace number."

            resp = await extension_call("switch_workspace", params)
            if not resp or not resp.get("ok"):
                return "Could not switch workspace (GNOME extension not connected)."
            ws_num = int(resp["result"].get("active_workspace", 0)) + 1
            return f"Switched to Workspace {ws_num}."

        return f"Unknown workspace action '{action}'."

    async def close_twixi_windows(_args: dict[str, Any]) -> str:
        resp = await extension_call("close_twixi_windows", {})
        if not resp or not resp.get("ok"):
            return "Could not close Twixi windows (GNOME extension not connected)."
        closed = int(resp["result"].get("closed", 0))
        return f"Closed {closed} window(s) in Twixi's workspace."

    async def media_control(args: dict[str, Any]) -> str:
        action = str(args.get("action", "play-pause")).strip().lower()
        mapping = {
            "play": "play",
            "pause": "pause",
            "play-pause": "play-pause",
            "toggle": "play-pause",
            "next": "next",
            "skip": "next",
            "previous": "previous",
            "prev": "previous",
            "status": "metadata",
        }
        cmd_arg = mapping.get(action)
        if not cmd_arg:
            return f"Unsupported media action '{action}'."
        if not shutil.which("playerctl"):
            return "playerctl is not installed. Install it with `sudo dnf install playerctl`."

        if cmd_arg == "metadata":
            rc, out, err = await asyncio.to_thread(
                _run_cmd_sync, ["playerctl", "metadata", "--format", "{{status}}: {{artist}} - {{title}}"]
            )
            return out if rc == 0 and out else (err or "No active media player.")

        rc, _out, err = await asyncio.to_thread(_run_cmd_sync, ["playerctl", cmd_arg])
        if rc != 0:
            return err or f"No media player responded to '{cmd_arg}'."
        return f"Media: {cmd_arg}."

    async def volume_control(args: dict[str, Any]) -> str:
        action = str(args.get("action", "status")).strip().lower()
        level = args.get("level")
        if not shutil.which("wpctl"):
            return "wpctl (WirePlumber) is not installed."

        sink = "@DEFAULT_AUDIO_SINK@"
        if action == "status":
            rc, out, err = await asyncio.to_thread(_run_cmd_sync, ["wpctl", "get-volume", sink])
            return out if rc == 0 else (err or "Could not read volume.")
        if action == "mute":
            rc, _, err = await asyncio.to_thread(_run_cmd_sync, ["wpctl", "set-mute", sink, "1"])
            return "Muted audio." if rc == 0 else (err or "Mute failed.")
        if action == "unmute":
            rc, _, err = await asyncio.to_thread(_run_cmd_sync, ["wpctl", "set-mute", sink, "0"])
            return "Unmuted audio." if rc == 0 else (err or "Unmute failed.")
        if action == "up":
            step = int(level) if level is not None else 5
            rc, _, err = await asyncio.to_thread(_run_cmd_sync, ["wpctl", "set-volume", "-l", "1.0", sink, f"{step}%+"])
            return f"Turned volume up by {step}%." if rc == 0 else (err or "Volume up failed.")
        if action == "down":
            step = int(level) if level is not None else 5
            rc, _, err = await asyncio.to_thread(_run_cmd_sync, ["wpctl", "set-volume", sink, f"{step}%-"])
            return f"Turned volume down by {step}%." if rc == 0 else (err or "Volume down failed.")
        if action == "set" and level is not None:
            pct = max(0, min(100, int(level)))
            rc, _, err = await asyncio.to_thread(_run_cmd_sync, ["wpctl", "set-volume", sink, f"{pct}%"])
            return f"Set volume to {pct}%." if rc == 0 else (err or "Set volume failed.")
        return f"Unsupported volume action '{action}'."

    async def take_screenshot(args: dict[str, Any]) -> str:
        mode = str(args.get("mode", "screen")).strip().lower()
        shots_dir = Path.home() / "Pictures" / "Screenshots"
        shots_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        out_path = shots_dir / f"twixi-{stamp}.png"

        # Prefer native capture inside the active GNOME Shell extension (works on Wayland with no extra binary)
        ext_resp = await extension_call("take_screenshot", {"path": str(out_path), "mode": mode})
        if ext_resp and ext_resp.get("ok"):
            saved = (ext_resp.get("result") or {}).get("path") or str(out_path)
            return f"Saved screenshot to {saved}"

        if shutil.which("gnome-screenshot"):
            cmd = ["gnome-screenshot", "-f", str(out_path)]
            if mode == "window":
                cmd.insert(1, "-w")
        elif shutil.which("grim"):
            cmd = ["grim", str(out_path)]
        else:
            err_detail = ""
            if ext_resp and isinstance(ext_resp.get("result"), dict) and ext_resp["result"].get("error"):
                err_detail = f" Extension error: {ext_resp['result']['error']}"
            return f"Could not take screenshot: neither gnome-screenshot nor grim is installed.{err_detail}"

        rc, _out, err = await asyncio.to_thread(_run_cmd_sync, cmd, 10.0)
        if rc != 0:
            return f"Screenshot failed: {err or 'unknown error'}"
        return f"Saved screenshot to {out_path}"

    registry.register(
        ToolSpec(
            name="launch_app",
            description=(
                "Open an application on Twixi's dedicated background workspace (e.g., Workspace 2) "
                "so the user's current workspace and active window are never disturbed."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "Application name (e.g. firefox, code, terminal, files)."},
                    "isolate": {
                        "type": "boolean",
                        "description": "Whether to open on Twixi's separate workspace (default true).",
                    },
                },
                "required": ["app_name"],
            },
            risk_level="read",
            handler=launch_app,
            tags=("desktop", "workspace"),
        )
    )
    registry.register(
        ToolSpec(
            name="open_in_twixi_workspace",
            description=(
                "Open an allowlisted file or project folder in an editor or terminal on Twixi's separate "
                "workspace without touching the user's current window."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File or directory path inside allowlisted folders."},
                    "app": {"type": "string", "description": "Optional preferred app: code, terminal, or editor."},
                },
                "required": ["path"],
            },
            risk_level="read",
            handler=open_in_twixi_workspace,
            tags=("desktop", "workspace"),
        )
    )
    registry.register(
        ToolSpec(
            name="edit_file",
            description="Replace a specific snippet inside an allowlisted file (approval required).",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to file inside allowlisted folders."},
                    "find_text": {"type": "string", "description": "Exact existing text to replace."},
                    "replace_text": {"type": "string", "description": "Replacement text."},
                },
                "required": ["path", "find_text", "replace_text"],
            },
            risk_level="confirm_required",
            handler=edit_file,
            tags=("files", "edit"),
        )
    )
    registry.register(
        ToolSpec(
            name="workspace_control",
            description="Inspect workspaces, switch to Twixi's workspace, switch next/prev/number, or bring Twixi's windows here.",
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["status", "switch", "peek_twixi", "bring_here"],
                        "description": "Workspace action to perform.",
                    },
                    "target": {"type": "string", "description": "For switch: next, prev, twixi, or workspace number (1-based)."},
                },
                "required": ["action"],
            },
            risk_level="read",
            handler=workspace_control,
            tags=("desktop", "workspace"),
        )
    )
    registry.register(
        ToolSpec(
            name="close_twixi_windows",
            description="Close all windows currently open in Twixi's isolated workspace (approval required).",
            parameters={"type": "object", "properties": {}},
            risk_level="confirm_required",
            handler=close_twixi_windows,
            tags=("desktop", "workspace"),
        )
    )
    registry.register(
        ToolSpec(
            name="media_control",
            description="Control media playback (play, pause, play-pause, next, previous, status).",
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["play", "pause", "play-pause", "next", "previous", "status"],
                    }
                },
                "required": ["action"],
            },
            risk_level="read",
            handler=media_control,
            tags=("desktop", "media"),
        )
    )
    registry.register(
        ToolSpec(
            name="volume_control",
            description="Adjust or check system audio volume (status, up, down, mute, unmute, set).",
            parameters={
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["status", "up", "down", "mute", "unmute", "set"]},
                    "level": {"type": "integer", "description": "Percentage step or target volume level (0-100)."},
                },
                "required": ["action"],
            },
            risk_level="read",
            handler=volume_control,
            tags=("desktop", "audio"),
        )
    )
    registry.register(
        ToolSpec(
            name="take_screenshot",
            description="Take a screenshot of the screen or active window and save it to ~/Pictures/Screenshots.",
            parameters={
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "enum": ["screen", "window"], "description": "Default: screen."}
                },
            },
            risk_level="read",
            handler=take_screenshot,
            tags=("desktop",),
        )
    )
