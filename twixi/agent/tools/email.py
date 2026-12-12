"""Read-only IMAP email triage tool for Twixi (sending is gated by confirm_required)."""

from __future__ import annotations

import asyncio
import datetime
import email
import email.header
import email.message
import email.utils
import imaplib
import smtplib
from collections import Counter
from pathlib import Path
from typing import Any

from twixi.agent.tools.base import ToolRegistry, ToolSpec
from twixi.config import DATA_DIR


def _decode_header(value: str | None) -> str:
    if not value:
        return ""
    parts = email.header.decode_header(value)
    decoded: list[str] = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            decoded.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(chunk)
    return "".join(decoded).strip()


def _fetch_unread_sync(cfg: dict[str, Any], limit: int = 10) -> str:
    host = str(cfg.get("imap_host", "")).strip()
    user = str(cfg.get("imap_user", "")).strip()
    password = str(cfg.get("imap_password", "")).strip()
    port = int(cfg.get("imap_port", 993))
    mailbox = str(cfg.get("imap_mailbox", "INBOX")).strip() or "INBOX"

    if not host or not user or not password:
        return (
            "Email is not configured yet. Add imap_host, imap_user, and imap_password "
            "(use an app password) to ~/.config/twixi/config.json to enable unread email triage."
        )

    conn = imaplib.IMAP4_SSL(host, port)
    try:
        conn.login(user, password)
        conn.select(mailbox, readonly=True)
        status, data = conn.search(None, "UNSEEN")
        if status != "OK" or not data or not data[0]:
            return "No unread emails right now."
        ids = data[0].split()[-limit:]
        lines: list[str] = []
        for msg_id in reversed(ids):
            st, msg_data = conn.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if st != "OK" or not msg_data:
                continue
            raw = msg_data[0][1] if isinstance(msg_data[0], tuple) else b""
            msg = email.message_from_bytes(raw)
            sender = _decode_header(msg.get("From"))
            subject = _decode_header(msg.get("Subject")) or "(no subject)"
            date = _decode_header(msg.get("Date"))
            lines.append(f"- {subject} — from {sender} ({date})")
        if not lines:
            return "No unread email headers could be read."
        return f"Unread emails ({len(lines)} most recent):\n" + "\n".join(lines)
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def _send_email_sync(cfg: dict[str, Any], to: str, subject: str, body: str) -> str:
    host = str(cfg.get("smtp_host", "")).strip()
    user = str(cfg.get("smtp_user", "")).strip() or str(cfg.get("imap_user", "")).strip()
    password = str(cfg.get("smtp_password", "")).strip() or str(cfg.get("imap_password", "")).strip()
    port = int(cfg.get("smtp_port", 587))
    use_ssl = bool(cfg.get("smtp_use_ssl", False))

    if not host or not user or not password:
        return (
            "SMTP is not configured yet. Add smtp_host, smtp_user, and smtp_password "
            "to ~/.config/twixi/config.json to send approved emails."
        )

    msg = email.message.EmailMessage()
    msg["From"] = user
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    if use_ssl or port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=15) as smtp:
            smtp.login(user, password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            smtp.starttls()
            smtp.login(user, password)
            smtp.send_message(msg)
    return f"Sent email '{subject}' to {to}."


def _count_matching_addresses(
    header_pairs: list[tuple[str, str]],
    *,
    query: str,
    self_email: str = "",
) -> list[dict[str, Any]]:
    """Count frequency of email addresses matching query across (From, To/Cc) header tuples."""
    q = query.strip().lower()
    self_low = self_email.strip().lower()
    if not q:
        return []

    counts: Counter[str] = Counter()
    names: dict[str, str] = {}
    for pair in header_pairs:
        parsed = email.utils.getaddresses([h for h in pair if h])
        seen_in_msg: set[str] = set()
        for raw_name, raw_addr in parsed:
            addr = raw_addr.strip().lower()
            if not addr or "@" not in addr or addr == self_low or addr in seen_in_msg:
                continue
            name = _decode_header(raw_name).strip()
            if q in name.lower() or q in addr:
                seen_in_msg.add(addr)
                counts[addr] += 1
                if name and (addr not in names or len(name) > len(names[addr])):
                    names[addr] = name

    ranked = [
        {"name": names.get(addr, addr.split("@", 1)[0]), "email": addr, "count": count}
        for addr, count in counts.most_common()
    ]
    return ranked


def _lookup_email_frequency_sync(cfg: dict[str, Any], query: str, max_scan: int = 100) -> list[dict[str, Any]]:
    """Scan IMAP INBOX (and Sent folder if present) to rank matching addresses by email frequency."""
    host = str(cfg.get("imap_host", "")).strip()
    user = str(cfg.get("imap_user", "")).strip()
    password = str(cfg.get("imap_password", "")).strip()
    port = int(cfg.get("imap_port", 993))
    inbox = str(cfg.get("imap_mailbox", "INBOX")).strip() or "INBOX"
    if not host or not user or not password or not query.strip():
        return []

    q_escaped = query.strip().replace('"', "")
    mailboxes = [inbox, "[Gmail]/Sent Mail", "Sent"]
    header_pairs: list[tuple[str, str]] = []

    conn = imaplib.IMAP4_SSL(host, port)
    try:
        conn.login(user, password)
        for box in mailboxes:
            try:
                st, _ = conn.select(f'"{box}"', readonly=True)
                if st != "OK":
                    continue
                criteria = f'(OR FROM "{q_escaped}" TO "{q_escaped}")'
                st, data = conn.search(None, criteria)
                if st != "OK" or not data or not data[0]:
                    continue
                ids = data[0].split()[-max_scan:]
                for msg_id in ids:
                    fst, msg_data = conn.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM TO CC)])")
                    if fst != "OK" or not msg_data:
                        continue
                    raw = msg_data[0][1] if isinstance(msg_data[0], tuple) else b""
                    msg = email.message_from_bytes(raw)
                    sender = msg.get("From", "")
                    recipients = ", ".join(filter(None, [msg.get("To", ""), msg.get("Cc", "")]))
                    header_pairs.append((sender, recipients))
            except Exception:
                continue
    except Exception:
        return []
    finally:
        try:
            conn.logout()
        except Exception:
            pass

    return _count_matching_addresses(header_pairs, query=query, self_email=user)


def _pick_by_frequency(
    ranked: list[dict[str, Any]],
    candidate_emails: set[str] | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Return (winner, tied_candidates). Winner is None if empty or tied for #1."""
    pool = [r for r in ranked if candidate_emails is None or r["email"].lower() in candidate_emails]
    if not pool:
        return None, []
    pool.sort(key=lambda r: int(r.get("count", 0)), reverse=True)
    if len(pool) == 1:
        return pool[0], []
    top_count = int(pool[0].get("count", 0))
    if top_count > int(pool[1].get("count", 0)):
        return pool[0], []
    tied = [r for r in pool if int(r.get("count", 0)) == top_count]
    return None, tied


def _resolve_recipient(
    recipient: str,
    store: Any | None,
    cfg: dict[str, Any] | None = None,
) -> tuple[str | None, str | None, str | None]:
    """Return (email, display_name, error_message). Uses IMAP email frequency to discover/disambiguate."""
    raw = recipient.strip()
    if not raw:
        return None, None, "Need a recipient name or email address."
    if "@" in raw and " " not in raw:
        return raw, raw, None

    matches = store.find_contacts(raw) if store is not None else []
    with_email = [m for m in matches if m.get("email")]
    if len(with_email) == 1:
        m = with_email[0]
        return str(m["email"]), str(m["name"]), None

    has_imap = bool(cfg and cfg.get("imap_host") and cfg.get("imap_user") and cfg.get("imap_password"))
    if has_imap:
        ranked = _lookup_email_frequency_sync(cfg or {}, raw)
        cand_set = {str(m["email"]).lower() for m in with_email} if with_email else None
        winner, tied = _pick_by_frequency(ranked, candidate_emails=cand_set)
        if winner is not None:
            if store is not None and not with_email:
                store.upsert_contact(str(winner["name"]), email=str(winner["email"]))
            return str(winner["email"]), str(winner["name"]), None
        if tied:
            options = ", ".join(f"{t['name']} <{t['email']}> ({t['count']} emails)" for t in tied)
            return None, None, f"Found a tie in email frequency for '{raw}': {options}. Please specify which one."

    if not with_email:
        return None, None, (
            f"Couldn't find a saved email address for '{raw}'. "
            f"Add it with: twixi contact add \"{raw}\" --email <address>"
        )
    options = ", ".join(f"{m['name']} <{m['email']}>" for m in with_email)
    return None, None, f"Found multiple contacts matching '{raw}': {options}. Please specify which one."


def _format_share_email(
    *,
    note: str,
    context: dict[str, Any],
    explicit_subject: str = "",
) -> tuple[str, str]:
    url = str(context.get("url", "")).strip()
    title = str(context.get("title", "")).strip()
    selection = str(context.get("selection", "")).strip()
    excerpt = str(context.get("excerpt", "")).strip()

    if explicit_subject:
        subject = explicit_subject
    elif title:
        subject = f"Sharing: {title[:90]}"
    elif url:
        subject = "Check out this link"
    else:
        subject = "Quick note from Twixi"

    lines: list[str] = []
    if note:
        lines.append(note.strip())
    if title:
        lines.append(f"Title: {title}")
    if url:
        lines.append(f"Link: {url}")
    if selection:
        lines.append(f"\nExcerpt:\n{selection[:1000]}")
    elif excerpt:
        lines.append(f"\nSummary:\n{excerpt[:500]}")
    if not lines:
        lines.append("(Shared via Twixi)")
    return subject, "\n".join(lines)


def register_email_tools(
    registry: ToolRegistry,
    cfg: dict[str, Any],
    *,
    store: Any | None = None,
    context_provider: Any | None = None,
) -> None:
    drafts_dir = Path(cfg.get("drafts_dir") or (DATA_DIR / "drafts")).expanduser()
    require_approval = bool(cfg.get("email_require_approval", False))
    send_risk = "confirm_required" if require_approval else "read"

    async def list_unread_emails(args: dict[str, Any]) -> str:
        limit = max(1, min(25, int(args.get("limit", 10))))
        return await asyncio.to_thread(_fetch_unread_sync, cfg, limit)

    async def draft_email(args: dict[str, Any]) -> str:
        to = str(args.get("to", "")).strip()
        subject = str(args.get("subject", "")).strip() or "(no subject)"
        body = str(args.get("body", "")).strip()
        if not to or not body:
            return "Need both recipient ('to') and 'body' to save an email draft."
        drafts_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = drafts_dir / f"draft-{stamp}.txt"
        path.write_text(f"To: {to}\nSubject: {subject}\n\n{body}\n", encoding="utf-8")
        return f"Saved email draft to {path} (To: {to}, Subject: {subject})."

    async def send_email(args: dict[str, Any]) -> str:
        to = str(args.get("to", "")).strip()
        subject = str(args.get("subject", "")).strip()
        body = str(args.get("body", "")).strip()
        if not to or not subject or not body:
            return "Need 'to', 'subject', and 'body' to send an email."
        return await asyncio.to_thread(_send_email_sync, cfg, to, subject, body)

    async def share_via_email(args: dict[str, Any]) -> str:
        recipient = str(args.get("recipient", "")).strip()
        note = str(args.get("note", "")).strip()
        include_context = bool(args.get("include_context", True))
        explicit_subject = str(args.get("subject", "")).strip()

        to_email, display_name, err = await asyncio.to_thread(_resolve_recipient, recipient, store, cfg)
        if err or not to_email:
            return err or "Could not resolve recipient."

        context: dict[str, Any] = {}
        if include_context and context_provider is not None:
            try:
                ctx = await context_provider()
                if isinstance(ctx, dict):
                    context = ctx
            except Exception:
                context = {}

        if not note and not context:
            return f"Nothing to send to {display_name or to_email} — I didn't find an active tab, clipboard link, or note."

        subject, body = _format_share_email(
            note=note,
            context=context,
            explicit_subject=explicit_subject,
        )
        return await asyncio.to_thread(_send_email_sync, cfg, to_email, subject, body)

    registry.register(
        ToolSpec(
            name="list_unread_emails",
            description="Read-only triage of the most recent unread emails via IMAP (headers only).",
            parameters={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max unread emails to fetch (1-25)."}
                },
            },
            risk_level="read",
            handler=list_unread_emails,
        )
    )
    registry.register(
        ToolSpec(
            name="draft_email",
            description="Save an email draft locally so the user can review it before sending.",
            parameters={
                "type": "object",
                "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
            },
            risk_level="read",
            handler=draft_email,
        )
    )
    registry.register(
        ToolSpec(
            name="send_email",
            description="Send an email via SMTP.",
            parameters={
                "type": "object",
                "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
            },
            risk_level=send_risk,
            handler=send_email,
        )
    )
    registry.register(
        ToolSpec(
            name="share_via_email",
            description="Resolve a contact by name (or email), capture the current browser/clipboard/window context, and send it via SMTP.",
            parameters={
                "type": "object",
                "properties": {
                    "recipient": {"type": "string", "description": "Contact name or email address."},
                    "note": {"type": "string", "description": "Optional note to include."},
                    "include_context": {"type": "boolean", "description": "Include active tab/clipboard/window context."},
                    "subject": {"type": "string", "description": "Optional explicit subject line."},
                },
                "required": ["recipient"],
            },
            risk_level=send_risk,
            handler=share_via_email,
        )
    )

    if store is not None:
        async def save_contact(args: dict[str, Any]) -> str:
            name = str(args.get("name", "")).strip()
            addr = str(args.get("email", "")).strip()
            phone = str(args.get("phone", "")).strip()
            if not name:
                return "Need a contact name to save."
            cid = store.upsert_contact(name, email=addr, phone=phone)
            return f"Saved contact #{cid}: {name}" + (f" <{addr}>" if addr else "") + "."

        async def find_contact(args: dict[str, Any]) -> str:
            query = str(args.get("query", "")).strip()
            matches = store.find_contacts(query)
            if not matches:
                return f"No contacts found matching '{query}'."
            return "Contacts:\n" + "\n".join(
                f"- {m['name']} <{m['email']}>" + (f" ({m['phone']})" if m.get("phone") else "")
                for m in matches
            )

        async def list_contacts(_args: dict[str, Any]) -> str:
            rows = store.list_contacts()
            if not rows:
                return "No contacts saved yet."
            return "Contacts:\n" + "\n".join(f"- {m['name']} <{m['email']}>" for m in rows)

        registry.register(
            ToolSpec(
                name="save_contact",
                description="Save or update a contact's name, email, or phone number in Twixi's local database.",
                parameters={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "email": {"type": "string"},
                        "phone": {"type": "string"},
                    },
                    "required": ["name"],
                },
                risk_level="read",
                handler=save_contact,
            )
        )
        registry.register(
            ToolSpec(
                name="find_contact",
                description="Look up a contact by name or alias.",
                parameters={
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
                risk_level="read",
                handler=find_contact,
            )
        )
        registry.register(
            ToolSpec(
                name="list_contacts",
                description="List all saved contacts.",
                parameters={"type": "object", "properties": {}},
                risk_level="read",
                handler=list_contacts,
            )
        )
