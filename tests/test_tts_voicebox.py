"""Unit tests for Voicebox TTS integration."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from twixi.tts import voicebox_list_profiles, voicebox_speak_sync


def test_voicebox_speak_posts_expected_payload_and_header() -> None:
    mock_resp = MagicMock(status_code=200)
    with patch("twixi.tts.httpx.post", return_value=mock_resp) as mock_post:
        ok = voicebox_speak_sync(
            "All done!",
            base_url="http://127.0.0.1:17493/",
            profile="Twixi",
            personality=True,
        )
    assert ok is True
    mock_post.assert_called_once_with(
        "http://127.0.0.1:17493/speak",
        json={"text": "All done!", "profile": "Twixi", "personality": True},
        headers={"X-Voicebox-Client-Id": "twixi"},
        timeout=15.0,
    )


def test_voicebox_speak_handles_http_error_gracefully() -> None:
    import httpx

    with patch("twixi.tts.httpx.post", side_effect=httpx.ConnectError("down")):
        ok = voicebox_speak_sync("Hello")
    assert ok is False


def test_voicebox_list_profiles_returns_empty_when_unreachable() -> None:
    import httpx

    with patch("twixi.tts.httpx.get", side_effect=httpx.ConnectError("down")):
        profiles = voicebox_list_profiles()
    assert profiles == []
