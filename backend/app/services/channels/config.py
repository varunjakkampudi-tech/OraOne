"""Shared messaging-channel configuration (env-driven).

Twilio credentials are used by the omnichannel adapters (WhatsApp / SMS) to
send outbound replies and by the calling service to place calls. Optional at
import time so the server still boots without messaging credentials
configured; adapters degrade gracefully.

Twilio has two different credential uses, and they are not interchangeable:

* **REST API calls** (placing/fetching calls, sending messages) authenticate
  with HTTP basic auth. A Twilio API key pair
  (``TWILIO_API_KEY_SID`` / ``TWILIO_API_KEY_SECRET``) is preferred when both
  are set; otherwise the account SID + auth token pair is used. The account
  SID is always required, because it is part of every REST URL.
* **Webhook signature validation** (``X-Twilio-Signature`` on inbound
  messages, voice webhooks and call status callbacks) is an HMAC computed
  with the account **auth token** only. An API key secret cannot validate
  those signatures, so ``TWILIO_AUTH_TOKEN`` stays required whenever Twilio
  webhooks are in use, and every webhook keeps failing closed without it.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from functools import lru_cache

from app.services.voice.style import VoiceStyleConfig
from app.services.voice.tuning import ElevenLabsVoiceSettings


def _get(*keys: str, default: str = "") -> str:
    for k in keys:
        v = os.environ.get(k)
        if v:
            return v.strip()
    return default


class ChannelsConfig:
    """Lazily-read messaging channel settings. Built via :func:`get_channels_config`."""

    def __init__(self) -> None:
        self.twilio_account_sid = _get("TWILIO_ACCOUNT_SID")
        self.twilio_auth_token = _get("TWILIO_AUTH_TOKEN")
        # Optional Twilio API key pair, preferred for REST basic auth when
        # both are set. It never replaces the auth token for webhook
        # signature validation (see the module docstring).
        self.twilio_api_key_sid = _get("TWILIO_API_KEY_SID")
        self.twilio_api_key_secret = _get("TWILIO_API_KEY_SECRET")
        self.twilio_phone_number = _get("TWILIO_PHONE_NUMBER")
        # Meta WhatsApp Cloud API (direct). The access token sends replies; the app
        # secret verifies webhook signatures; the verify token answers Meta's handshake.
        self.meta_whatsapp_access_token = _get("META_WHATSAPP_ACCESS_TOKEN")
        self.meta_whatsapp_app_secret = _get("META_WHATSAPP_APP_SECRET")
        self.meta_whatsapp_verify_token = _get("META_WHATSAPP_VERIFY_TOKEN")
        # Instagram DMs (Messenger Platform) use the same app secret and verify token as
        # WhatsApp; only the page/IG-scoped access token is separate.
        self.meta_instagram_access_token = _get("META_INSTAGRAM_ACCESS_TOKEN")
        # Shared secret the email provider sends in the X-Email-Inbound-Secret header.
        # Unset means every inbound email webhook is refused (fail closed).
        self.email_inbound_secret = _get("EMAIL_INBOUND_SECRET")
        # Public origin Twilio calls (e.g. https://api.example.com). Twilio signs this exact URL,
        # so behind a proxy it must be configured rather than inferred from the request.
        self.public_api_base_url = _get("PUBLIC_API_BASE_URL").rstrip("/")
        # Voice agent: optional E.164 team number for live handoff, and the Twilio <Say> voice.
        self.voice_handoff_number = _get("VOICE_HANDOFF_NUMBER")
        self.voice_say_voice = _get("VOICE_SAY_VOICE", default="alice")
        # Optional ElevenLabs text-to-speech for voice replies. Both the key and the voice
        # id must be set to use it; otherwise spoken replies use Twilio's built-in voice.
        self.elevenlabs_api_key = _get("ELEVENLABS_API_KEY")
        self.elevenlabs_voice_id = _get("ELEVENLABS_VOICE_ID")
        self.elevenlabs_model_id = _get(
            "ELEVENLABS_MODEL_ID", default="eleven_flash_v2_5"
        )
        # Streaming voice (ConversationRelay). Off unless explicitly enabled;
        # when off or incompletely configured, calls keep the Gather flow.
        # The defaults favour short endpointing: Deepgram Flux end-of-turn
        # detection at 0.7 instead of waiting out a fixed silence timeout.
        self.voice_streaming_enabled = _get("VOICE_STREAMING_ENABLED").lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        self.voice_streaming_language = _get(
            "VOICE_STREAMING_LANGUAGE", default="en-US"
        )
        self.voice_streaming_transcription_provider = _get(
            "VOICE_STREAMING_TRANSCRIPTION_PROVIDER", default="Deepgram"
        )
        self.voice_streaming_speech_model = _get(
            "VOICE_STREAMING_SPEECH_MODEL", default="flux-general-en"
        )
        self.voice_streaming_eot_threshold = _get(
            "VOICE_STREAMING_EOT_THRESHOLD", default="0.7"
        )
        self.voice_streaming_interrupt_sensitivity = _get(
            "VOICE_STREAMING_INTERRUPT_SENSITIVITY", default="medium"
        )
        # Gather fallback endpointing: "auto" (Twilio decides) or whole
        # seconds of silence. Invalid values are treated as "auto".
        self.voice_gather_speech_timeout = _get(
            "VOICE_GATHER_SPEECH_TIMEOUT", default="auto"
        )
        # Voice naturalness tuning + spoken-reply style (env-driven, clamped;
        # see app.services.voice.tuning / .style). The speech pipeline merges
        # elevenlabs_voice_settings.to_payload() into synthesis requests.
        self.elevenlabs_voice_settings = ElevenLabsVoiceSettings.from_env()
        self.voice_style = VoiceStyleConfig.from_env()

    @property
    def twilio_rest_auth(self) -> tuple[str, str] | None:
        """Basic-auth pair for Twilio REST calls, or ``None`` if unset.

        The API key pair wins when both halves are set; a half-set API key
        is ignored here (startup checks refuse it in production) and the
        account SID + auth token pair is the fallback.
        """
        return twilio_rest_credentials(self)

    @property
    def twilio_rest_configured(self) -> bool:
        """True when REST calls can be made: account SID (URL) + credentials."""
        return bool(self.twilio_account_sid and self.twilio_rest_auth)

    @property
    def twilio_signature_configured(self) -> bool:
        """True when webhook signatures can be verified (auth token present).

        Routes additionally require ``PUBLIC_API_BASE_URL``; an API key
        secret never satisfies this.
        """
        return bool(self.twilio_auth_token)

    @property
    def twilio_configured(self) -> bool:
        """True when Twilio REST calls can be made (see ``twilio_rest_configured``).

        This does **not** imply inbound/status webhooks will be accepted:
        those additionally need the auth token for signature validation.
        """
        return self.twilio_rest_configured


def twilio_rest_credentials(cfg: object) -> tuple[str, str] | None:
    """REST basic-auth pair for a channels config, or ``None``.

    Prefers ``(TWILIO_API_KEY_SID, TWILIO_API_KEY_SECRET)`` when both are
    set, else ``(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)`` when both are set.
    Reads attributes defensively so plain namespace stand-ins in tests that
    predate the API-key settings keep working as auth-token-only configs.
    The returned secret must never be logged.
    """
    api_key_sid = (getattr(cfg, "twilio_api_key_sid", "") or "").strip()
    api_key_secret = (getattr(cfg, "twilio_api_key_secret", "") or "").strip()
    if api_key_sid and api_key_secret:
        return (api_key_sid, api_key_secret)
    account_sid = (getattr(cfg, "twilio_account_sid", "") or "").strip()
    auth_token = (getattr(cfg, "twilio_auth_token", "") or "").strip()
    if account_sid and auth_token:
        return (account_sid, auth_token)
    return None


@lru_cache(maxsize=1)
def get_channels_config() -> ChannelsConfig:
    return ChannelsConfig()


def twilio_env_configured(env: Mapping[str, str]) -> bool:
    """True when an environment fully configures Twilio (names only read).

    Requires the account SID (REST URLs), the auth token (webhook
    signature validation; an API key secret cannot verify signatures),
    REST credentials (the API key pair when set, else the auth token),
    and a complete-or-absent API key pair. Used by the admin operations
    listings so they never report Twilio configured on a lone SID.
    """

    def present(name: str) -> bool:
        return bool((env.get(name) or "").strip())

    api_key_sid = present("TWILIO_API_KEY_SID")
    api_key_secret = present("TWILIO_API_KEY_SECRET")
    if api_key_sid != api_key_secret:
        return False
    rest_ready = (api_key_sid and api_key_secret) or present("TWILIO_AUTH_TOKEN")
    return bool(
        present("TWILIO_ACCOUNT_SID") and present("TWILIO_AUTH_TOKEN") and rest_ready
    )
