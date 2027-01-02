"""Streaming voice pipeline pieces: config gate, session token, latency, TTS.

Transport choice
----------------
The streaming transport is Twilio ConversationRelay: Twilio runs speech
recognition with turn detection and streams ElevenLabs text-to-speech while
this server exchanges JSON text over one WebSocket per call. That fits the
existing model directly — the webhook that already resolves the tenant
binding and meters the call returns ``<Connect><ConversationRelay>`` TwiML,
the WebSocket handshake carries Twilio's signature, and a short-lived signed
session token (below) binds the socket to the organization/agent/call the
webhook admitted. Media Streams was rejected for this step: it delivers raw
audio, so it would need a separate streaming speech-recognition provider,
our own endpointing and playback pacing, none of which is configured today.

Because ConversationRelay owns the audio, the direct ElevenLabs streaming
client in this module (:func:`stream_elevenlabs_tts`) is not on that path;
Twilio synthesises the text tokens we send. The client is the audio-path
building block (mu-law 8 kHz, the format Twilio media expects) and is what
the simulated latency test measures first-byte time against. It must not be
described as live until a transport actually plays its bytes.

Everything here is fail-closed and off by default: streaming is used only
when ``VOICE_STREAMING_ENABLED`` is on and every required setting validates;
otherwise callers keep the existing Gather flow.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable, Optional

import httpx

from app.services.voice.tts import SpeechUnavailable
from app.services.voice.tuning import ElevenLabsVoiceSettings

log = logging.getLogger("app.voice.streaming")

SESSION_TOKEN_TTL_SECONDS = 1800
_TOKEN_DOMAIN = b"oraone-voice-relay-session-v1\x00"
_VOICE_ID = re.compile(r"^[A-Za-z0-9]{8,64}$")
_LANGUAGE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
_SPEECH_MODEL = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_TRANSCRIPTION_PROVIDERS = {"Deepgram", "Google"}
_INTERRUPT_SENSITIVITIES = {"low", "medium", "high"}

ELEVENLABS_STREAM_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream"
ELEVENLABS_STREAM_TIMEOUT_SECONDS = 15.0
# mu-law at 8 kHz is 8 kB/s; 2 MiB is over four minutes, far beyond one turn.
_MAX_STREAM_AUDIO_BYTES = 2 * 1024 * 1024


def streaming_ready(cfg: Any) -> tuple[bool, str]:
    """Whether the streaming transport may be offered for a new call.

    Returns ``(ready, reason)``; the reason is for operator logs only and
    never reaches the caller. Any doubt means not ready, and the caller
    falls back to the Gather flow.
    """
    if not getattr(cfg, "voice_streaming_enabled", False):
        return False, "disabled"
    base = (getattr(cfg, "public_api_base_url", "") or "").strip()
    if not base.startswith("https://"):
        return False, "public base url is not https"
    if not (getattr(cfg, "twilio_auth_token", "") or "").strip():
        return False, "twilio auth token missing"
    voice_id = (getattr(cfg, "elevenlabs_voice_id", "") or "").strip()
    if not _VOICE_ID.match(voice_id):
        return False, "elevenlabs voice id missing or malformed"
    provider = getattr(cfg, "voice_streaming_transcription_provider", "") or ""
    if provider not in _TRANSCRIPTION_PROVIDERS:
        return False, "transcription provider not supported"
    model = getattr(cfg, "voice_streaming_speech_model", "") or ""
    if model and not _SPEECH_MODEL.match(model):
        return False, "speech model malformed"
    language = getattr(cfg, "voice_streaming_language", "") or ""
    if not _LANGUAGE.match(language):
        return False, "language malformed"
    sensitivity = getattr(cfg, "voice_streaming_interrupt_sensitivity", "") or ""
    if sensitivity not in _INTERRUPT_SENSITIVITIES:
        return False, "interrupt sensitivity not supported"
    try:
        eot = float(getattr(cfg, "voice_streaming_eot_threshold", ""))
    except (TypeError, ValueError):
        return False, "end-of-turn threshold malformed"
    if not 0.0 < eot < 1.0:
        return False, "end-of-turn threshold out of range"
    return True, "ready"


def relay_websocket_url(cfg: Any) -> str:
    """Public ``wss://`` URL Twilio connects to, derived from the https base."""
    base = (getattr(cfg, "public_api_base_url", "") or "").rstrip("/")
    if base.startswith("https://"):
        base = "wss://" + base[len("https://") :]
    elif base.startswith("http://"):
        base = "ws://" + base[len("http://") :]
    return base + "/api/voice/relay"


# ── Signed session token ─────────────────────────────────────────────────────
# The webhook mints this after signature verification, tenant binding
# resolution and call metering; it travels as a ConversationRelay
# <Parameter> and comes back in the setup message. It binds the socket to
# exactly that admission, so a socket cannot invent a tenant or replay a
# token for another call. Keyed with the Twilio auth token under a domain
# separator; the token itself is never logged.


def mint_session_token(
    payload: dict[str, Any],
    *,
    key: str,
    ttl_seconds: int = SESSION_TOKEN_TTL_SECONDS,
    now: float | None = None,
) -> str:
    if not key:
        raise ValueError("session token key is required")
    body = dict(payload)
    body["exp"] = int((time.time() if now is None else now) + ttl_seconds)
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    signature = hmac.new(
        key.encode("utf-8"), _TOKEN_DOMAIN + raw, hashlib.sha256
    ).digest()
    encode = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")  # noqa: E731
    return f"{encode(raw)}.{encode(signature)}"


def verify_session_token(
    token: str | None, *, key: str, now: float | None = None
) -> Optional[dict[str, Any]]:
    """Return the token payload, or None for any malformed/expired/forged token."""
    if not token or not key or token.count(".") != 1:
        return None
    encoded_body, encoded_signature = token.split(".")
    try:
        pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
        raw = base64.urlsafe_b64decode(pad(encoded_body))
        signature = base64.urlsafe_b64decode(pad(encoded_signature))
    except Exception:  # noqa: BLE001 - malformed input is simply refused
        return None
    expected = hmac.new(
        key.encode("utf-8"), _TOKEN_DOMAIN + raw, hashlib.sha256
    ).digest()
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(payload, dict):
        return None
    expires = payload.get("exp")
    if not isinstance(expires, (int, float)):
        return None
    if expires <= (time.time() if now is None else now):
        return None
    return payload


# ── Per-turn latency ─────────────────────────────────────────────────────────


@dataclass
class TurnLatency:
    """Monotonic timestamps for one spoken turn, summarised as milliseconds.

    ``stt_end`` is when the final transcript reached this server (the
    provider's own endpointing time before that is not observable here).
    On ConversationRelay, ``first_audio`` is the moment the first text token
    was handed to Twilio for synthesis — a proxy, labelled as such in the
    summary — because Twilio owns playback and reports no first-byte time.
    On a direct audio path, ``tts_first_byte`` and ``first_audio`` are the
    first synthesised byte received and handed on.
    """

    transport: str
    call_sid: str = ""
    clock: Callable[[], float] = field(default=time.monotonic, repr=False)
    stt_end: Optional[float] = None
    llm_first_token: Optional[float] = None
    first_sentence: Optional[float] = None
    tts_first_byte: Optional[float] = None
    first_audio: Optional[float] = None
    interrupted: bool = False
    outcome: str = "completed"

    def mark_stt_end(self) -> None:
        if self.stt_end is None:
            self.stt_end = self.clock()

    def mark_llm_first_token(self) -> None:
        if self.llm_first_token is None:
            self.llm_first_token = self.clock()

    def mark_first_sentence(self) -> None:
        if self.first_sentence is None:
            self.first_sentence = self.clock()

    def mark_tts_first_byte(self) -> None:
        if self.tts_first_byte is None:
            self.tts_first_byte = self.clock()

    def mark_first_audio(self) -> None:
        if self.first_audio is None:
            self.first_audio = self.clock()

    def _ms(self, start: Optional[float], end: Optional[float]) -> Optional[int]:
        if start is None or end is None:
            return None
        return max(0, round((end - start) * 1000))

    def summary(self) -> dict[str, Any]:
        return {
            "transport": self.transport,
            "call_sid": self.call_sid,
            "outcome": self.outcome,
            "interrupted": self.interrupted,
            "llm_first_token_ms": self._ms(self.stt_end, self.llm_first_token),
            "first_sentence_ms": self._ms(self.stt_end, self.first_sentence),
            "tts_first_byte_ms": self._ms(self.stt_end, self.tts_first_byte),
            "first_audio_ms": self._ms(self.stt_end, self.first_audio),
            "first_audio_is_proxy": self.transport == "conversation_relay",
        }

    def log(self) -> dict[str, Any]:
        """Emit one structured log line for the turn and return the summary."""
        summary = self.summary()
        log.info("voice_turn_latency %s", json.dumps(summary, sort_keys=True))
        return summary


# ── ElevenLabs streaming TTS (direct audio path) ─────────────────────────────


async def stream_elevenlabs_tts(
    text: str,
    *,
    api_key: str,
    voice_id: str,
    model_id: str,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    on_first_byte: Optional[Callable[[], None]] = None,
    voice_settings: Optional[ElevenLabsVoiceSettings] = None,
) -> AsyncIterator[bytes]:
    """Yield mu-law 8 kHz audio bytes as ElevenLabs synthesises ``text``.

    Raises :class:`SpeechUnavailable` on any provider failure so callers can
    fall back; logs carry status codes and exception types only.
    """
    if not api_key or not _VOICE_ID.match(voice_id or ""):
        raise SpeechUnavailable("elevenlabs is not configured")
    url = ELEVENLABS_STREAM_URL.format(voice_id=voice_id)
    params = {
        "output_format": "ulaw_8000",
        # Deprecated upstream but still accepted; 3 is maximum latency
        # optimisation without disabling text normalisation (that is 4,
        # which can mispronounce numbers and dates).
        "optimize_streaming_latency": "3",
    }
    headers = {"xi-api-key": api_key, "accept": "audio/basic"}
    body = {
        "text": text,
        "model_id": model_id,
        **(voice_settings or ElevenLabsVoiceSettings.from_env()).to_payload(),
    }
    total = 0
    try:
        async with httpx.AsyncClient(
            timeout=ELEVENLABS_STREAM_TIMEOUT_SECONDS, transport=transport
        ) as client:
            async with client.stream(
                "POST", url, params=params, headers=headers, json=body
            ) as resp:
                if resp.status_code != 200:
                    log.warning(
                        "ElevenLabs streaming TTS failed: HTTP %s", resp.status_code
                    )
                    raise SpeechUnavailable(f"HTTP {resp.status_code}")
                async for chunk in resp.aiter_bytes():
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > _MAX_STREAM_AUDIO_BYTES:
                        raise SpeechUnavailable("audio too large")
                    if total == len(chunk) and on_first_byte is not None:
                        on_first_byte()
                    yield chunk
    except SpeechUnavailable:
        raise
    except Exception as e:  # noqa: BLE001 - transport errors can embed headers
        log.warning("ElevenLabs streaming TTS request failed (%s)", type(e).__name__)
        raise SpeechUnavailable("request failed") from None
    if total == 0:
        raise SpeechUnavailable("empty audio")


async def run_tts_pipeline(
    sentences: AsyncIterator[str],
    tts_factory: Callable[[str], AsyncIterator[bytes]],
    latency: TurnLatency,
) -> AsyncIterator[bytes]:
    """Speak sentences as they arrive, marking first-byte/first-audio times.

    Sentences are synthesised in order; the first audio byte of the first
    sentence is the turn's first audio. Cancellation (barge-in) propagates
    into both the sentence source and the in-flight synthesis.
    """
    async for sentence in sentences:
        latency.mark_first_sentence()
        async for chunk in tts_factory(sentence):
            latency.mark_tts_first_byte()
            latency.mark_first_audio()
            yield chunk
