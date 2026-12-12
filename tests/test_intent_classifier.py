"""Tests for Task 4: cue-gated IntentClassifier and IntentRouter integration."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from twixi.agent.intent import IntentClassifier, classify_intent_locally, has_sharing_or_contact_cue
from twixi.agent.router import IntentRouter
from twixi.agent.tools.base import ToolRegistry
from twixi.memory.store import MemoryStore


def test_local_intent_distinguishes_email_vs_message_vs_contact_vs_general() -> None:
    r1 = classify_intent_locally("Hey Twixi, email this to Aditya")
    assert r1.intent == "send_email"
    assert r1.recipient_name == "Aditya"
    assert r1.channel_inferred is False

    r2 = classify_intent_locally("mail this to Aditya and tell him this video is good")
    assert r2.intent == "send_email"
    assert r2.recipient_name == "Aditya"
    assert "this video is good" in r2.note

    r3 = classify_intent_locally("send this to Aditya and tell him this video is good")
    assert r3.intent == "send_email"
    assert r3.recipient_name == "Aditya"
    assert r3.channel_inferred is True
    assert "this video is good" in r3.note

    for phrase in ("message this to Aditya", "whatsapp this to Aditya", "dm this to Aditya", "text this to Aditya"):
        rm = classify_intent_locally(phrase)
        assert rm.intent == "send_message", f"Failed on: {phrase}"
        assert rm.recipient_name == "Aditya"

    rc = classify_intent_locally("save Aditya's email as aditya@example.com")
    assert rc.intent == "save_contact"
    assert rc.recipient_name == "Aditya"
    assert rc.recipient_email == "aditya@example.com"

    assert classify_intent_locally("what time is it").intent == "general"
    assert classify_intent_locally("open Firefox").intent == "general"
    assert classify_intent_locally("read my unread emails").intent == "general"


def test_cue_gated_classifier_skips_groq_for_general_commands(monkeypatch) -> None:
    called = {"count": 0}

    class BoomClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            called["count"] += 1
            raise AssertionError("Groq should not be called for general non-cue utterances")

    monkeypatch.setattr(httpx, "AsyncClient", BoomClient)

    async def _run() -> None:
        clf = IntentClassifier({"groq_api_key": "fake-key", "llm_provider": "groq"})
        assert has_sharing_or_contact_cue("what time is it") is False
        assert has_sharing_or_contact_cue("open Firefox") is False
        assert (await clf.classify("what time is it")).intent == "general"
        assert (await clf.classify("open Firefox")).intent == "general"
        assert called["count"] == 0

    asyncio.run(_run())


def test_router_maps_intents_to_planned_actions(tmp_path: Path) -> None:
    async def _run() -> None:
        store = MemoryStore(tmp_path / "memory.db")
        registry = ToolRegistry()
        router = IntentRouter({"llm_provider": "local_only"}, store, registry)
        try:
            a_email = await router.route("Hey Twixi, email this to Aditya and tell him check it out")
            assert a_email.tool_name == "share_via_email"
            assert a_email.args["recipient"] == "Aditya"
            assert "check it out" in a_email.args["note"]

            a_msg = await router.route("message this to Aditya")
            assert a_msg.tool_name == "direct_reply"
            assert "email" in (a_msg.direct_reply or "").lower()

            a_contact = await router.route("save Aditya's email as aditya@example.com")
            assert a_contact.tool_name == "save_contact"
            assert a_contact.args["name"] == "Aditya"
            assert a_contact.args["email"] == "aditya@example.com"
        finally:
            store.close()

    asyncio.run(_run())
