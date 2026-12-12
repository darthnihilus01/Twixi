"""Cue-gated intent classifier for Twixi.

Runs deterministic local rules on every utterance to separate:
- send_email: "email/mail this to X", "send this to X on gmail", ambiguous "send/forward this to X"
- send_message: "message/text/dm/whatsapp this to X"
- save_contact: "save Aditya's email as aditya@example.com"
- general: everything else (falls straight through to IntentRouter)

Only invokes Groq structured JSON classification when sharing/contact cues are
present AND local confidence < 0.8, avoiding double LLM calls on general commands.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

_WAKE_RE = re.compile(r"^\s*(hey|hi|ok|okay)?\s*t(?:w|r)ixi[,:\s]*", flags=re.IGNORECASE)
_POLITE_RE = re.compile(
    r"^\s*(?:can|could|would|will)\s+you\s+(?:please\s+)?(?:just\s+)?",
    flags=re.IGNORECASE,
)
_LEADING_PLEASE_RE = re.compile(r"^\s*(?:please\s+|just\s+)+", flags=re.IGNORECASE)

_CUE_RE = re.compile(
    r"\b(send|email|mail|gmail|forward|message|text|dm|whatsapp|contact)\b",
    flags=re.IGNORECASE,
)

_EMAIL_READ_RE = re.compile(
    r"\b(read|check|list|show|fetch|unread|inbox)\b.*\b(email|mail|emails|mails|inbox)\b",
    flags=re.IGNORECASE,
)

_SAVE_CONTACT_RE = re.compile(
    r"(?:save|add|remember)\s+(?:contact\s+)?([A-Za-z][A-Za-z .'-]{0,40}?)(?:'s|’s)?\s+email\s+(?:as|is|to)\s+([^\s,;]+@[^\s,;]+)",
    flags=re.IGNORECASE,
)

_SHARE_RE = re.compile(
    r"^(?P<verb>email|mail|message|text|dm|whatsapp|send|forward)\s+"
    r"(?:(?:this|that|it|the\s+(?:link|video|page|article|tab))(?:\s+quickly)?\s+)?"
    r"to\s+(?P<recipient>[^\s,]+(?:\s+[^\s,]+)?)"
    r"(?:\s+(?:on|via)\s+(?P<channel>gmail|email|mail|whatsapp|telegram|sms))?"
    r"(?:\s*(?:,|\band\b|\bwith\b)\s*(?:(?:tell|say|let)\s+(?:him|her|them|to)?\s*(?:that\s+)?|(?:note|message|saying)\s*[:,-]?\s*)?(?P<note>.+))?$",
    flags=re.IGNORECASE,
)

_TRAIL_PUNCT = " .!?"


@dataclass
class IntentResult:
    intent: str  # "send_email" | "send_message" | "save_contact" | "general"
    recipient_name: str = ""
    recipient_email: str = ""
    note: str = ""
    include_context: bool = True
    channel_inferred: bool = False
    confidence: float = 0.0


def _normalize(text: str) -> str:
    clean = _WAKE_RE.sub("", text).strip()
    clean = _POLITE_RE.sub("", clean).strip()
    clean = _LEADING_PLEASE_RE.sub("", clean).strip()
    return clean.rstrip("?")


def has_sharing_or_contact_cue(text: str) -> bool:
    return bool(_CUE_RE.search(_normalize(text)))


def _clean_recipient(raw: str) -> tuple[str, str]:
    token = raw.strip().strip(",.")
    if "@" in token:
        return token, token
    # Trim trailing helper words that greedily matched into a 2-word recipient
    parts = token.split()
    if len(parts) == 2 and parts[1].lower() in {"quickly", "on", "via", "and", "with", "saying", "note", "that"}:
        token = parts[0]
    return token, ""


def classify_intent_locally(prompt: str) -> IntentResult:
    clean = _normalize(prompt)
    if not clean:
        return IntentResult(intent="general", confidence=1.0)

    # Read-only email triage should stay general (routed to list_unread_emails)
    if _EMAIL_READ_RE.search(clean):
        return IntentResult(intent="general", confidence=0.95)

    m_contact = _SAVE_CONTACT_RE.search(clean)
    if m_contact:
        name = m_contact.group(1).strip()
        addr = m_contact.group(2).strip().rstrip(_TRAIL_PUNCT)
        return IntentResult(
            intent="save_contact",
            recipient_name=name,
            recipient_email=addr,
            include_context=False,
            confidence=0.95,
        )

    m_share = _SHARE_RE.match(clean)
    if m_share:
        verb = m_share.group("verb").lower()
        raw_recip = m_share.group("recipient")
        # Handle "to Aditya and tell him ..." when regex captured "Aditya and"
        rec_parts = raw_recip.split()
        note_prefix = ""
        if len(rec_parts) == 2 and rec_parts[1].lower() in {"and", "with", "on", "via"}:
            raw_recip = rec_parts[0]
        rec_name, rec_email = _clean_recipient(raw_recip)

        channel = (m_share.group("channel") or "").lower()
        note = (m_share.group("note") or note_prefix).strip().rstrip(_TRAIL_PUNCT)
        # Clean stray "quickly" or leading channel words
        if note.lower() in {"quickly", "fast", "now"}:
            note = ""

        if verb in {"message", "text", "dm", "whatsapp"} or channel in {"whatsapp", "telegram", "sms"}:
            return IntentResult(
                intent="send_message",
                recipient_name=rec_name,
                recipient_email=rec_email,
                note=note,
                include_context=True,
                channel_inferred=False,
                confidence=0.92,
            )

        explicit_email = verb in {"email", "mail"} or channel in {"gmail", "email", "mail"}
        return IntentResult(
            intent="send_email",
            recipient_name=rec_name,
            recipient_email=rec_email,
            note=note,
            include_context=True,
            channel_inferred=not explicit_email,
            confidence=0.92 if explicit_email else 0.85,
        )

    if not has_sharing_or_contact_cue(clean):
        return IntentResult(intent="general", confidence=0.95)

    return IntentResult(intent="general", confidence=0.4)


class IntentClassifier:
    """Two-step cue-gated classifier: deterministic rules first, Groq only on ambiguous sharing/contact cues."""

    def __init__(self, cfg: dict[str, Any] | None = None):
        self.cfg = cfg or {}

    async def classify(self, prompt: str) -> IntentResult:
        local = classify_intent_locally(prompt)
        if local.confidence >= 0.8:
            return local
        if not has_sharing_or_contact_cue(prompt):
            return local

        api_key = str(self.cfg.get("groq_api_key", "")).strip()
        provider = str(self.cfg.get("llm_provider", "groq")).strip()
        if provider != "groq" or not api_key:
            return local

        return await self._classify_groq(prompt, api_key, fallback=local)

    async def _classify_groq(self, prompt: str, api_key: str, *, fallback: IntentResult) -> IntentResult:
        system = (
            "Classify the user utterance into strict JSON with keys: "
            "intent ('send_email'|'send_message'|'save_contact'|'general'), "
            "recipient_name (string), recipient_email (string), note (string), "
            "include_context (boolean), channel_inferred (boolean), confidence (number 0..1). "
            "If the user says 'email'/'mail'/'gmail' use 'send_email'. "
            "If they say 'message'/'text'/'dm'/'whatsapp' use 'send_message'. "
            "If they say ambiguous 'send this to X'/'forward this to X' use 'send_email' with channel_inferred=true. "
            "If they are asking to read/list unread emails, use 'general'. "
            "Return JSON only."
        )
        payload = {
            "model": self.cfg.get("llm_model") or "openai/gpt-oss-20b",
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                resp.raise_for_status()
                raw = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(raw)
            intent = str(parsed.get("intent", "general")).strip()
            if intent not in {"send_email", "send_message", "save_contact", "general"}:
                return fallback
            return IntentResult(
                intent=intent,
                recipient_name=str(parsed.get("recipient_name", "")).strip(),
                recipient_email=str(parsed.get("recipient_email", "")).strip(),
                note=str(parsed.get("note", "")).strip(),
                include_context=bool(parsed.get("include_context", True)),
                channel_inferred=bool(parsed.get("channel_inferred", False)),
                confidence=float(parsed.get("confidence", 0.7)),
            )
        except Exception:
            return fallback
