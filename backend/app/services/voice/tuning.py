"""ElevenLabs voice-settings tuning, env-configurable with sane defaults.

This module only *describes* the settings; the speech pipeline merges
:meth:`ElevenLabsVoiceSettings.to_payload` into its synthesis request.
Keeping the parsing here (not in the streaming/TTS core) lets operators
tune naturalness without touching pipeline code, and lets the phrase
cache key on :meth:`ElevenLabsVoiceSettings.fingerprint` so a tuning
change never serves audio rendered with the old settings.

Defaults are chosen for a calm Indian-English front-desk voice:
moderate stability (some natural variation, not monotone), high
similarity to the chosen voice, low style exaggeration (style also adds
synthesis latency), normal speed, speaker boost on. Out-of-range values
are clamped to the provider's accepted ranges; unparseable values fall
back to the default rather than failing a call.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from typing import Any, Mapping, Optional

# Provider-accepted ranges (ElevenLabs voice_settings).
_RANGES = {
    "stability": (0.0, 1.0),
    "similarity_boost": (0.0, 1.0),
    "style": (0.0, 1.0),
    "speed": (0.7, 1.2),
}

_ENV_KEYS = {
    "stability": "ELEVENLABS_STABILITY",
    "similarity_boost": "ELEVENLABS_SIMILARITY_BOOST",
    "style": "ELEVENLABS_STYLE",
    "speed": "ELEVENLABS_SPEED",
}


def _float_from_env(
    source: Mapping[str, str], key: str, default: float, low: float, high: float
) -> float:
    raw = (source.get(key) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return max(low, min(high, value))


@dataclass(frozen=True)
class ElevenLabsVoiceSettings:
    """One tuning profile for spoken replies."""

    stability: float = 0.45
    similarity_boost: float = 0.75
    style: float = 0.15
    speed: float = 1.0
    use_speaker_boost: bool = True

    def __post_init__(self) -> None:
        # Clamp even when constructed directly, so no caller can build a
        # profile the provider would reject mid-call.
        for field, (low, high) in _RANGES.items():
            object.__setattr__(
                self, field, max(low, min(high, float(getattr(self, field))))
            )

    @classmethod
    def from_env(
        cls, source: Optional[Mapping[str, str]] = None
    ) -> "ElevenLabsVoiceSettings":
        env = os.environ if source is None else source
        defaults = cls()
        values = {
            field: _float_from_env(
                env, _ENV_KEYS[field], getattr(defaults, field), *_RANGES[field]
            )
            for field in _RANGES
        }
        raw_boost = (env.get("ELEVENLABS_USE_SPEAKER_BOOST") or "").strip().lower()
        boost = (
            defaults.use_speaker_boost
            if not raw_boost
            else raw_boost in {"1", "true", "yes", "on"}
        )
        return cls(**values, use_speaker_boost=boost)

    def to_payload(self) -> dict[str, Any]:
        """Request fragment to merge into a synthesis call."""
        return {
            "voice_settings": {
                "stability": self.stability,
                "similarity_boost": self.similarity_boost,
                "style": self.style,
                "speed": self.speed,
                "use_speaker_boost": self.use_speaker_boost,
            }
        }

    def fingerprint(self) -> str:
        """Short stable digest; changes whenever any setting changes."""
        canonical = json.dumps(
            self.to_payload()["voice_settings"], sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


__all__ = ["ElevenLabsVoiceSettings"]
