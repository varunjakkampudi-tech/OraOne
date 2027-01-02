"""Conversational style for spoken replies: short, natural Indian-English.

Two layers, both deterministic and provider-free so the streaming pipeline
can reuse them without importing telephony code:

* :func:`voice_style_prompt` — the instruction block the model sees for a
  voice turn (wired into the ``call_centre`` persona profile).
* :func:`shape_spoken_reply` — a post-processor applied to the generated
  answer before it is persisted or spoken. It removes things that sound
  wrong aloud (citations, markdown, links, currency symbols), caps the
  reply at a configurable number of sentences/characters, and optionally
  adds one short backchannel ("Sure,") when the operator enables it.

Backchannel/filler is **off by default**: a filler on every turn sounds
scripted, so it is an explicit operator choice
(``VOICE_BACKCHANNEL_ENABLED``), with the phrase list overridable through
``VOICE_BACKCHANNEL_PHRASES`` (comma-separated, each phrase kept short).
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from typing import Mapping, Optional

DEFAULT_MAX_SENTENCES = 2
DEFAULT_MAX_CHARS = 320
DEFAULT_BACKCHANNEL_PHRASES: tuple[str, ...] = (
    "Sure,",
    "Of course,",
    "Yes,",
    "Right,",
)

_CITATION = re.compile(r"\s*\[\d+(?:\s*,\s*\d+)*\]")
_MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_BARE_URL = re.compile(r"https?://\S+|www\.\S+")
_MARKDOWN_NOISE = re.compile(r"[*#`_]+")
_BULLET = re.compile(r"(?m)^\s*(?:[-•]|\d+[.)])\s+")
_RUPEES = re.compile(r"₹\s*([\d,]+(?:\.\d+)?)")
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_WHITESPACE = re.compile(r"\s+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")
# Openings that already acknowledge the caller; a filler in front of these
# ("Sure, sorry...") sounds wrong, so shaping leaves them alone.
_ACK_OPENING = re.compile(
    r"^(sure|of course|yes|right|okay|ok|sorry|thanks|thank you|hello|hi)\b",
    re.IGNORECASE,
)


def _int_from_env(
    source: Mapping[str, str], key: str, default: int, low: int, high: int
) -> int:
    raw = (source.get(key) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(low, min(high, value))


def _bool_from_env(source: Mapping[str, str], key: str) -> bool:
    return (source.get(key) or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class VoiceStyleConfig:
    """Operator-tunable spoken-reply shape (env-driven, clamped)."""

    max_sentences: int = DEFAULT_MAX_SENTENCES
    max_chars: int = DEFAULT_MAX_CHARS
    backchannel_enabled: bool = False
    backchannel_phrases: tuple[str, ...] = DEFAULT_BACKCHANNEL_PHRASES

    @classmethod
    def from_env(cls, source: Optional[Mapping[str, str]] = None) -> "VoiceStyleConfig":
        env = os.environ if source is None else source
        phrases = tuple(
            phrase.strip()[:24]
            for phrase in (env.get("VOICE_BACKCHANNEL_PHRASES") or "").split(",")
            if phrase.strip()
        )
        return cls(
            max_sentences=_int_from_env(
                env, "VOICE_REPLY_MAX_SENTENCES", DEFAULT_MAX_SENTENCES, 1, 3
            ),
            max_chars=_int_from_env(
                env, "VOICE_REPLY_MAX_CHARS", DEFAULT_MAX_CHARS, 80, 600
            ),
            backchannel_enabled=_bool_from_env(env, "VOICE_BACKCHANNEL_ENABLED"),
            backchannel_phrases=phrases or DEFAULT_BACKCHANNEL_PHRASES,
        )


def voice_style_prompt(config: Optional[VoiceStyleConfig] = None) -> str:
    """Instruction block for one spoken turn (natural Indian-English)."""
    cfg = config or VoiceStyleConfig.from_env()
    sentences = (
        "one short sentence"
        if cfg.max_sentences == 1
        else (f"at most {cfg.max_sentences} short sentences")
    )
    return (
        "STYLE: Your reply is spoken aloud on a phone call, so write it the "
        "way a helpful person in India would say it. Use simple, natural "
        f"Indian-English in {sentences}: contractions are fine, be polite "
        'and direct ("Sure, please tell me your name"), and avoid American '
        "slang, sales language and filler words. Say amounts in words the "
        'caller can follow ("five hundred rupees", not a symbol), and say '
        'times plainly ("tomorrow morning at ten"). No lists, links, '
        "symbols, emojis or citation markers — they cannot be heard. Lead "
        "with the answer, then ask at most one question if you need a "
        "detail. If the caller asks for a person, say you are connecting "
        "them with a team member. Never claim to be human."
    )


def _clean_for_speech(text: str) -> str:
    cleaned = _MARKDOWN_LINK.sub(r"\1", text or "")
    cleaned = _BARE_URL.sub("", cleaned)
    cleaned = _CITATION.sub("", cleaned)
    cleaned = _BULLET.sub("", cleaned)
    cleaned = _MARKDOWN_NOISE.sub("", cleaned)
    cleaned = _RUPEES.sub(r"\1 rupees", cleaned)
    cleaned = _PERCENT.sub(r"\1 percent", cleaned)
    return _WHITESPACE.sub(" ", cleaned).strip(" ,")


def _cap(text: str, cfg: VoiceStyleConfig) -> str:
    sentences = [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]
    capped = " ".join(sentences[: cfg.max_sentences])
    if len(capped) <= cfg.max_chars:
        return capped
    window = capped[: cfg.max_chars]
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", window)]
    if ends and ends[-1] >= cfg.max_chars // 3:
        return window[: ends[-1]].rstrip()
    cut = window.rfind(" ")
    return (window[:cut] if cut > 0 else window).rstrip(" ,;")


def _backchannel(text: str, cfg: VoiceStyleConfig) -> str:
    if not cfg.backchannel_enabled or not text or _ACK_OPENING.match(text):
        return text
    phrases = cfg.backchannel_phrases
    # Stable per reply (same answer, same phrase) but varied across answers,
    # so the caller does not hear the identical filler every turn.
    index = int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16) % len(phrases)
    phrase = phrases[index].rstrip()
    if not phrase.endswith((",", ".", "!")):
        phrase += ","
    return f"{phrase} {text[0].lower()}{text[1:]}"


def shape_spoken_reply(
    text: Optional[str], config: Optional[VoiceStyleConfig] = None
) -> str:
    """Make a generated answer speakable: clean, short, optionally warm.

    Returns ``""`` for empty input so callers keep their own fallback line.
    """
    cfg = config or VoiceStyleConfig.from_env()
    cleaned = _clean_for_speech(text or "")
    if not cleaned:
        return ""
    return _backchannel(_cap(cleaned, cfg), cfg)


__all__ = [
    "DEFAULT_BACKCHANNEL_PHRASES",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_MAX_SENTENCES",
    "VoiceStyleConfig",
    "shape_spoken_reply",
    "voice_style_prompt",
]
