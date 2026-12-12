"""Unit tests for Twixi's always-on wake-word voice pipeline and voice toggle."""

from __future__ import annotations

import asyncio
import math
import struct
from pathlib import Path
from unittest.mock import patch

import pytest

from twixi.config import DEFAULT_CONFIG
from twixi.daemon import TwixiDaemon
from twixi.voice import SAMPLE_RATE, VoiceListener, extract_wake_command, transcribe_pcm


def _make_sine_pcm(duration_s: float = 0.6, freq_hz: float = 440.0, amp: int = 8000) -> bytes:
    n = int(SAMPLE_RATE * duration_s)
    samples = [int(amp * math.sin(2.0 * math.pi * freq_hz * i / SAMPLE_RATE)) for i in range(n)]
    return struct.pack(f"<{n}h", *samples)


def test_transcribe_silence_skipped() -> None:
    silent_pcm = b"\x00\x00" * int(SAMPLE_RATE * 0.5)
    with patch("twixi.vendor.whisper_core.groq_transcribe") as mock_groq:
        result = transcribe_pcm(silent_pcm, {"groq_api_key": "test-key"})
    assert result == ""
    mock_groq.assert_not_called()


def test_transcribe_forces_use_llm_false_and_bypasses_cleanup() -> None:
    pcm = _make_sine_pcm(0.8)
    cfg = {
        "groq_api_key": "test-key",
        "use_llm": True,
        "intent_correction": True,
        "fix_mishearings": True,
        "whisper_prompt": "",
    }
    with (
        patch("twixi.vendor.whisper_core.groq_transcribe", return_value="um hey twixi read my emails") as mock_stt,
        patch("twixi.vendor.whisper_core.llm_cleanup") as mock_cleanup,
    ):
        result = transcribe_pcm(pcm, cfg)

    assert result == "um hey twixi read my emails"
    mock_stt.assert_called_once()
    mock_cleanup.assert_not_called()


def test_transcribe_uses_local_fallback_when_force_local() -> None:
    pcm = _make_sine_pcm(0.6)
    cfg = {"groq_api_key": "test-key", "force_local": True}
    with patch("twixi.vendor.whisper_core.groq_transcribe") as mock_stt:
        result = transcribe_pcm(pcm, cfg, local_fallback=lambda _wav: "check reminders")
    assert result == "check reminders"
    mock_stt.assert_not_called()


def test_extract_wake_command_variants() -> None:
    assert extract_wake_command("Hey Twixi, what time is it?") == (True, "what time is it?")
    assert extract_wake_command("hey twixi") == (True, "")
    assert extract_wake_command("okay twixy read my emails") == (True, "read my emails")
    assert extract_wake_command("um, hi twix! open notes") == (True, "open notes")
    assert extract_wake_command("twixi list reminders") == (True, "list reminders")
    assert extract_wake_command("what time is it, twixi?") == (True, "what time is it?")
    assert extract_wake_command("can you open spotify twixi") == (True, "can you open spotify")
    assert extract_wake_command("ask twixi to list my reminders") == (True, "list my reminders")
    assert extract_wake_command("tell twixi check my unread emails") == (True, "check my unread emails")
    assert extract_wake_command("yo so twixi can you remind me to sleep") == (
        True,
        "yo so can you remind me to sleep",
    )
    assert extract_wake_command("hello how are you") == (False, "")
    assert extract_wake_command("") == (False, "")
    assert extract_wake_command("hey nova check weather", wake_word="hey nova") == (True, "check weather")


def test_no_hotkey_listener_or_hotkey_config() -> None:
    assert not hasattr(VoiceListener, "start_hotkey_listener")
    assert "hotkey_chord" not in DEFAULT_CONFIG
    assert "hotkey_hold_ms" not in DEFAULT_CONFIG
    assert DEFAULT_CONFIG["wake_word_enabled"] is True


def test_wake_word_direct_and_follow_up_flow() -> None:
    transcripts: list[str] = []
    states: list[tuple[str, str]] = []
    listener = VoiceListener(
        {"wake_word": "hey twixi", "wake_follow_up_s": 6.0},
        on_transcript=transcripts.append,
        on_state=lambda s, m: states.append((s, m)),
    )
    listener._enabled = True

    pcm = _make_sine_pcm(0.6)

    # Unrelated chatter is ignored.
    with patch("twixi.voice.transcribe_pcm", return_value="just chatting with someone"):
        listener._process_utterance(pcm)
    assert transcripts == []

    # Wake word + command dispatches immediately.
    with patch("twixi.voice.transcribe_pcm", return_value="Hey Twixi, what time is it?"):
        listener._process_utterance(pcm)
    assert transcripts == ["what time is it?"]

    # Bare wake word opens follow-up window; next utterance dispatches directly.
    with patch("twixi.voice.transcribe_pcm", return_value="hey twixi"):
        listener._process_utterance(pcm)
    assert states[-1][0] == "listening"
    assert len(transcripts) == 1

    with patch("twixi.voice.transcribe_pcm", return_value="list my reminders"):
        listener._process_utterance(pcm)
    assert transcripts == ["what time is it?", "list my reminders"]

    # After follow-up is consumed, unrelated chatter is ignored again.
    with patch("twixi.voice.transcribe_pcm", return_value="background tv audio"):
        listener._process_utterance(pcm)
    assert len(transcripts) == 2


def test_daemon_voice_toggle_ipc(tmp_path: Path) -> None:
    async def _run() -> None:
        cfg = dict(DEFAULT_CONFIG)
        cfg["memory_db_path"] = str(tmp_path / "memory.db")
        cfg["socket_path"] = str(tmp_path / "twixi.sock")
        cfg["bridge_enabled"] = False
        daemon = TwixiDaemon(cfg)
        try:
            state0 = await daemon._handle_ipc_command({"cmd": "get_state"})
            assert state0["voice_enabled"] is False

            with patch.object(VoiceListener, "start_wake_word_listener", return_value=True) as mock_start:
                resp1 = await daemon._handle_ipc_command({"cmd": "toggle_voice"})
                assert resp1 == {"ok": True, "voice_enabled": True}
                mock_start.assert_called_once()

            state1 = await daemon._handle_ipc_command({"cmd": "get_state"})
            assert state1["voice_enabled"] is True

            resp2 = await daemon._handle_ipc_command({"cmd": "set_voice_enabled", "enabled": False})
            assert resp2 == {"ok": True, "voice_enabled": False}
            state2 = await daemon._handle_ipc_command({"cmd": "get_state"})
            assert state2["voice_enabled"] is False
        finally:
            await daemon.shutdown()

    asyncio.run(_run())
