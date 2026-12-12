"""Command-line entrypoint for Twixi."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from twixi.config import CONFIG_PATH, ensure_bridge_token, load_config, save_config
from twixi.daemon import TwixiDaemon
from twixi.ipc import send_ipc_command
from twixi.memory.store import MemoryStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="twixi", description="Twixi personal AI companion")
    sub = parser.add_subparsers(dest="command", required=True)

    p_daemon = sub.add_parser("daemon", help="Run the Twixi background daemon")
    p_daemon.add_argument("--no-voice", action="store_true", help="Disable always-on wake-word voice listener")

    sub.add_parser("status", help="Query running Twixi daemon status")

    p_voice = sub.add_parser("voice", help="Toggle always-on wake-word listening")
    p_voice.add_argument(
        "mode",
        nargs="?",
        choices=("on", "off", "toggle"),
        default="toggle",
        help="Turn listening on, off, or toggle (default: toggle)",
    )

    p_ask = sub.add_parser("ask", help="Send a text command to the running Twixi daemon")
    p_ask.add_argument("prompt", help="Command text to run in the background")

    p_approve = sub.add_parser("approve", help="Approve a pending action")
    p_approve.add_argument("approval_id")

    p_deny = sub.add_parser("deny", help="Deny a pending action")
    p_deny.add_argument("approval_id")

    sub.add_parser("init-config", help="Write default ~/.config/twixi/config.json")
    sub.add_parser("bridge-token", help="Print (and generate if missing) the browser bridge auth token")
    sub.add_parser("mascot", help="Launch transparent GTK3 claymation mascot preview window")

    p_portal = sub.add_parser("portal", help="Run the Twixi Web Portal & Account Hub server")
    p_portal.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_portal.add_argument("--port", type=int, default=8420, help="Bind port (default: 8420)")

    p_contact = sub.add_parser("contact", help="Manage local contacts for email/messaging")
    contact_sub = p_contact.add_subparsers(dest="contact_command", required=True)
    p_c_add = contact_sub.add_parser("add", help="Add or update a contact")
    p_c_add.add_argument("name")
    p_c_add.add_argument("--email", default="")
    p_c_add.add_argument("--phone", default="")
    p_c_add.add_argument("--alias", default="", help="Comma-separated aliases")
    p_c_add.add_argument("--notes", default="")
    contact_sub.add_parser("list", help="List saved contacts")

    args = parser.parse_args(argv)
    cfg = load_config(path=CONFIG_PATH)

    if args.command == "init-config":
        path = save_config(cfg, path=CONFIG_PATH)
        print(f"Wrote config to {path} (mode 0600)")
        return 0

    if args.command == "bridge-token":
        token = ensure_bridge_token(cfg, path=CONFIG_PATH)
        print(token)
        return 0

    if args.command == "portal":
        try:
            import uvicorn
        except ImportError:
            print("Portal dependencies missing. Install with: pip install fastapi uvicorn", file=sys.stderr)
            return 1
        from twixi.portal.app import create_app

        host = args.host or str(cfg.get("portal_host", "127.0.0.1"))
        port = int(args.port or cfg.get("portal_port", 8420))
        app = create_app()
        uvicorn.run(app, host=host, port=port, log_level="info")
        return 0

    if args.command == "contact":
        store = MemoryStore(cfg["memory_db_path"])
        try:
            if args.contact_command == "add":
                aliases = [a.strip() for a in args.alias.split(",") if a.strip()] if args.alias else None
                cid = store.upsert_contact(
                    args.name,
                    email=args.email,
                    phone=args.phone,
                    aliases=aliases,
                    notes=args.notes,
                )
                print(f"Saved contact #{cid}: {args.name} <{args.email}>")
            elif args.contact_command == "list":
                contacts = store.list_contacts()
                if not contacts:
                    print("No contacts saved yet.")
                else:
                    for c in contacts:
                        alias_txt = f" (aliases: {', '.join(c['aliases'])})" if c["aliases"] else ""
                        print(f"- {c['name']} <{c['email']}>{alias_txt}")
        finally:
            store.close()
        return 0

    if args.command == "mascot":
        from twixi.mascot import run_mascot_preview

        run_mascot_preview(cfg["socket_path"])
        return 0

    if args.command == "daemon":
        daemon = TwixiDaemon(cfg)
        try:
            asyncio.run(daemon.run(enable_voice=not args.no_voice))
        except KeyboardInterrupt:
            pass
        return 0

    sock = cfg["socket_path"]
    try:
        if args.command == "status":
            resp = send_ipc_command(sock, {"cmd": "get_state"})
        elif args.command == "voice":
            if args.mode == "toggle":
                resp = send_ipc_command(sock, {"cmd": "toggle_voice"})
            else:
                resp = send_ipc_command(sock, {"cmd": "set_voice_enabled", "enabled": args.mode == "on"})
        elif args.command == "ask":
            resp = send_ipc_command(sock, {"cmd": "ask", "prompt": args.prompt})
        elif args.command == "approve":
            resp = send_ipc_command(sock, {"cmd": "approve", "approval_id": args.approval_id})
        elif args.command == "deny":
            resp = send_ipc_command(sock, {"cmd": "deny", "approval_id": args.approval_id})
        else:
            return 1
    except OSError as exc:
        print(f"Could not connect to Twixi daemon at {sock}: {exc}", file=sys.stderr)
        print(f"(Config path: {CONFIG_PATH})", file=sys.stderr)
        return 2

    print(json.dumps(resp, indent=2))
    return 0 if resp.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
