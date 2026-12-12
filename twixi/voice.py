"""Always-on wake-word voice input pipeline for Twixi.

Built on adityapokuri229/yap's whisper_core.py:
- NEVER types into the focused window (no ydotool).
- Always forces use_llm=False so voice commands reach Twixi's agent router raw.
- Replaces push-to-talk evdev hotkeys with an always-on VAD + wake-word listener
  ("hey twixi") and a clean voice listening toggle.
- Emits live RMS levels and transcripts via callbacks for the daemon / GNOME corner widget.
"""

from __future__ import annotations

import collections
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable

from twixi.vendor import whisper_core as core

SAMPLE_RATE = core.SAMPLE_RATE
FRAME_BYTES = core.FRAME_BYTES
FRAME_MS = 20

TranscriptCallback = Callable[[str], None]
LevelCallback = Callable[[float], None]
StateCallback = Callable[[str, str], None]
ErrorCallback = Callable[[str], None]

_WAKE_NAME_VARIANTS = ("twixi", "twixy", "twixie", "twix", "twiksy", "twixey")
_GREETING_WORDS = r"(?:hey|hi|ok|okay|yo|a|eh)"
_FILLER_PREFIX = r"(?:(?:um|uh|ah|oh|er|well)[\s,.;:!?-]*)*"


def extract_wake_command(text: str, wake_word: str = "hey twixi") -> tuple[bool, str]:
    """Detect any mention or reference to Twixi in a transcript and return (matched, command).

    Matches whether Twixi is at the start, middle, or end of the utterance:
        "Hey Twixi, what time is it?"        -> (True, "what time is it?")
        "what time is it, twixi?"            -> (True, "what time is it?")
        "ask twixi to list my reminders"     -> (True, "list my reminders")
        "hey twixi"                          -> (True, "")
        "hello how are you"                  -> (False, "")
    """
    raw = (text or "").strip()
    if not raw:
        return False, ""

    # Include the configured wake word's final token as a variant if customized.
    cfg_tokens = [tok for tok in re.split(r"\W+", wake_word.lower()) if tok]
    names = list(_WAKE_NAME_VARIANTS)
    if cfg_tokens and cfg_tokens[-1] not in names:
        names.append(re.escape(cfg_tokens[-1]))

    name_group = "(?:" + "|".join(names) + ")"
    mention_pat = rf"(?:{_GREETING_WORDS}[\s,.;:!?-]+)?\b{name_group}\b"
    custom_pat = (
        r"[\s,.;:!?-]+".join(re.escape(t) for t in cfg_tokens) if cfg_tokens else ""
    )

    # 1. Leading wake phrase (e.g. "um hey twixi, check my email")
    lead = re.match(
        rf"^\s*{_FILLER_PREFIX}{mention_pat}[\s,.;:!?-]*(.*)$",
        raw,
        flags=re.IGNORECASE,
    )
    if lead:
        return True, lead.group(1).strip()

    # 2. Trailing wake phrase (e.g. "what time is it, twixi?")
    trail = re.match(
        rf"^(.*?)[\s,.;:!?-]*{mention_pat}[\s,.;:-]*([?.!]*)\s*$",
        raw,
        flags=re.IGNORECASE,
    )
    if trail and trail.group(1).strip():
        body = trail.group(1).strip()
        punct = trail.group(2)
        return True, f"{body}{punct}".strip()

    # 3. Referring form (e.g. "ask twixi to list reminders", "tell twixi check mail")
    refer = re.search(
        rf"\b(?:ask|tell|have|get|let)\s+{name_group}\s+(?:to\s+)?(.*)$",
        raw,
        flags=re.IGNORECASE,
    )
    if refer:
        cmd = refer.group(1).strip(" ,.;:-")
        return True, cmd

    # 4. Mention anywhere else in the utterance (e.g. "yo so twixi can you open notes")
    if re.search(mention_pat, raw, flags=re.IGNORECASE):
        cleaned = re.sub(
            rf"[\s,.;:!?-]*{mention_pat}[\s,.;:!?-]*",
            " ",
            raw,
            count=1,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,.;:-")
        return True, cleaned

    # 5. Exact custom multi-word wake phrase anywhere (if configured differently)
    if custom_pat and re.search(rf"\b{custom_pat}\b", raw, flags=re.IGNORECASE):
        cleaned = re.sub(
            rf"[\s,.;:!?-]*\b{custom_pat}\b[\s,.;:!?-]*",
            " ",
            raw,
            count=1,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,.;:-")
        return True, cleaned

    return False, ""


def transcribe_pcm(
    pcm: bytes,
    cfg: dict[str, Any],
    *,
    local_fallback: Callable[[bytes], str] | None = None,
) -> str:
    """Transcribe 16kHz mono s16le PCM bytes using yap's whisper_core pipeline.

    Dictation LLM clean-up is explicitly forced off so agent commands stay intact.
    """
    cmd_cfg = dict(cfg)
    cmd_cfg["use_llm"] = False
    cmd_cfg["intent_correction"] = False
    cmd_cfg["fix_mishearings"] = False
    return core.transcribe(pcm, cmd_cfg, local_fallback=local_fallback)


class VoiceListener:
    """Always-on VAD + wake-word audio listener using parecord/pw-record + whisper_core."""

    def __init__(
        self,
        cfg: dict[str, Any],
        *,
        on_transcript: TranscriptCallback,
        on_level: LevelCallback | None = None,
        on_state: StateCallback | None = None,
        on_error: ErrorCallback | None = None,
    ):
        self.cfg = cfg
        self.on_transcript = on_transcript
        self.on_level = on_level
        self.on_state = on_state
        self.on_error = on_error

        self._lock = threading.Lock()
        self._enabled = False
        self._stop_event = threading.Event()
        self._rec_proc: subprocess.Popen[bytes] | None = None
        self._listen_thread: threading.Thread | None = None
        self._follow_up_until = 0.0

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def _emit_state(self, state: str, message: str = "") -> None:
        if self.on_state:
            self.on_state(state, message)

    def _emit_error(self, message: str) -> None:
        if self.on_error:
            self.on_error(message)

    def _local_whisper(self, wav: bytes) -> str:
        model_path = os.path.expanduser(str(self.cfg.get("model_path", "")))
        if not shutil.which("whisper-cli") or not os.path.exists(model_path):
            raise core.TranscriptionError(
                f"Offline and whisper-cli/model not found ({model_path})"
            )
        with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
            tmp.write(wav)
            tmp.flush()
            cmd = [
                "whisper-cli",
                "-m",
                model_path,
                "-f",
                tmp.name,
                "-t",
                str(self.cfg.get("threads", 4)),
                "-nt",
                "-np",
            ]
            prompt = str(self.cfg.get("whisper_prompt", "")).strip()
            if prompt:
                cmd += ["--prompt", prompt]
            res = subprocess.run(cmd, capture_output=True)
        if res.returncode != 0:
            raise core.TranscriptionError(res.stderr.decode("utf-8", "replace")[-200:])
        return " ".join(res.stdout.decode("utf-8", "replace").split())

    def _terminate_recorder(self) -> None:
        proc = self._rec_proc
        self._rec_proc = None
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _recorder_cmd(self) -> list[str] | None:
        if shutil.which("parecord"):
            return [
                "parecord",
                "--raw",
                f"--rate={SAMPLE_RATE}",
                "--channels=1",
                "--format=s16le",
                "--latency-msec=20",
            ]
        if shutil.which("pw-record"):
            return [
                "pw-record",
                f"--rate={SAMPLE_RATE}",
                "--channels=1",
                "--format=s16",
                "-",
            ]
        return None

    def _process_utterance(self, pcm: bytes) -> None:
        if not self.enabled or self._stop_event.is_set():
            return

        now = time.monotonic()
        in_follow_up = now < self._follow_up_until

        try:
            text = transcribe_pcm(pcm, self.cfg, local_fallback=self._local_whisper)
        except core.TranscriptionError as exc:
            self._emit_error(str(exc))
            self._emit_state("error", str(exc)[:120])
            return

        if not text:
            if in_follow_up:
                self._follow_up_until = 0.0
                self._emit_state("idle", "")
            return

        wake_word = str(self.cfg.get("wake_word", "hey twixi"))
        matched, command = extract_wake_command(text, wake_word=wake_word)

        if matched and command:
            self._follow_up_until = 0.0
            self.on_transcript(command)
        elif matched and not command:
            follow_up_s = max(2.0, float(self.cfg.get("wake_follow_up_s", 6.0)))
            self._follow_up_until = time.monotonic() + follow_up_s
            self._emit_state("listening", "Yes? I'm listening...")
        elif in_follow_up:
            self._follow_up_until = 0.0
            self.on_transcript(text)

    def _listen_loop(self) -> None:
        cmd = self._recorder_cmd()
        if not cmd:
            self._emit_error("Neither parecord nor pw-record found")
            with self._lock:
                self._enabled = False
            self._emit_state("idle", "")
            return

        threshold = float(self.cfg.get("vad_rms_threshold", max(core.SILENCE_RMS, 450)))
        silence_frames_limit = max(10, int(float(self.cfg.get("vad_silence_ms", 900)) / FRAME_MS))
        max_frames = max(50, int(float(self.cfg.get("vad_max_utterance_s", 10.0)) * 1000 / FRAME_MS))
        start_trigger_frames = 3

        core.warm_connections(self.cfg)

        while not self._stop_event.is_set() and self.enabled:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self._rec_proc = proc
            pre_roll: collections.deque[bytes] = collections.deque(maxlen=15)
            chunks: list[bytes] = []
            in_speech = False
            loud_streak = 0
            silent_streak = 0
            prev_level = 0.0
            chunk_idx = 0

            try:
                assert proc.stdout is not None
                while not self._stop_event.is_set() and self.enabled and proc.poll() is None:
                    data = proc.stdout.read(FRAME_BYTES)
                    if not data:
                        break
                    chunk_idx += 1
                    if chunk_idx <= 4:
                        continue  # ignore mic-open click (~80ms)

                    level = core.rms(data)
                    is_loud = level >= threshold

                    # Expire follow-up prompt quietly if user didn't speak in time.
                    if (
                        not in_speech
                        and self._follow_up_until > 0.0
                        and time.monotonic() >= self._follow_up_until
                    ):
                        self._follow_up_until = 0.0
                        self._emit_state("idle", "")

                    if not in_speech:
                        pre_roll.append(data)
                        if is_loud:
                            loud_streak += 1
                            if loud_streak >= start_trigger_frames:
                                in_speech = True
                                chunks = list(pre_roll)
                                pre_roll.clear()
                                silent_streak = 0
                                loud_streak = 0
                                if self.on_level:
                                    self.on_level(min(1.0, level / 1500.0))
                        else:
                            loud_streak = 0
                    else:
                        chunks.append(data)
                        shown, prev_level = min(level, prev_level), level
                        if self.on_level:
                            self.on_level(min(1.0, shown / 1500.0))

                        if is_loud:
                            silent_streak = 0
                        else:
                            silent_streak += 1

                        if silent_streak >= silence_frames_limit or len(chunks) >= max_frames:
                            pcm = b"".join(chunks)
                            chunks = []
                            in_speech = False
                            silent_streak = 0
                            prev_level = 0.0
                            threading.Thread(
                                target=self._process_utterance, args=(pcm,), daemon=True
                            ).start()
            finally:
                self._terminate_recorder()

            if not self._stop_event.is_set() and self.enabled:
                time.sleep(0.5)

    def start_wake_word_listener(self) -> bool:
        """Start always-on wake-word listening. Returns False if no audio recorder exists."""
        if not self._recorder_cmd():
            self._emit_error("Neither parecord nor pw-record found")
            return False

        with self._lock:
            if self._enabled and self._listen_thread and self._listen_thread.is_alive():
                return True
            self._stop_event.clear()
            self._enabled = True
            self._listen_thread = threading.Thread(target=self._listen_loop, daemon=True)
            self._listen_thread.start()
        return True

    def set_enabled(self, enabled: bool) -> bool:
        """Toggle always-on voice listening on or off. Returns the resulting enabled state."""
        if enabled:
            return self.start_wake_word_listener()

        with self._lock:
            self._enabled = False
            self._follow_up_until = 0.0
        self._terminate_recorder()
        self._emit_state("idle", "")
        return False

    def toggle(self) -> bool:
        """Flip always-on voice listening state and return the new enabled state."""
        return self.set_enabled(not self.enabled)

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            self._enabled = False
            self._follow_up_until = 0.0
        self._terminate_recorder()
        thread = self._listen_thread
        if thread and thread.is_alive():
            thread.join(timeout=1.5)
