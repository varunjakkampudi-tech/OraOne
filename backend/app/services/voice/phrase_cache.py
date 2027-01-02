"""Pre-rendered greeting / common-phrase audio cache.

The greeting and a handful of fixed lines (checking, repeat, handoff,
goodbye) are spoken on nearly every call. Rendering them once and
reusing the audio removes synthesis latency from the first seconds of a
call, where callers judge responsiveness most.

Tenant safety: the cache key is a SHA-256 over the tenant id, voice id,
model id, voice-settings fingerprint and the normalised phrase text.
Two tenants therefore never share an entry — even for identical wording
— and a tuning or voice change produces a fresh key instead of serving
stale audio. A tenant id is required; there is no shared/global bucket.

The cache is process-local with a TTL (``VOICE_PHRASE_CACHE_TTL_SECONDS``,
default one hour) and an entry bound
(``VOICE_PHRASE_CACHE_MAX_ENTRIES``). It stores only audio bytes the
caller's renderer produced; rendering itself (provider choice, failure
fallback) stays with the speech pipeline, which passes a ``render``
callable. Concurrent requests for the same phrase share one render
(single-flight) so a burst of calls cannot stampede the provider.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Awaitable, Callable, Mapping, Optional, Sequence

DEFAULT_TTL_SECONDS = 3600
DEFAULT_MAX_ENTRIES = 512

_WHITESPACE = re.compile(r"\s+")

RenderFn = Callable[[str], Awaitable[bytes]]


def common_phrases(business_name: Optional[str] = None) -> tuple[str, ...]:
    """Fixed lines worth pre-rendering for one tenant.

    The greeting keeps the AI/transcription disclosure. The business
    name is included only when the caller supplies the tenant's own
    configured name; it is never invented here.
    """
    name = _WHITESPACE.sub(" ", (business_name or "")).strip()[:80]
    greeting = (
        f"Hello, thanks for calling {name}. " if name else "Hello, thanks for calling. "
    ) + (
        "You are speaking with an AI assistant, and this conversation may "
        "be transcribed and stored. How can I help you today?"
    )
    return (
        greeting,
        "One moment please, let me check that for you.",
        "Sorry, I didn't catch that. Could you say it again please?",
        "I'm connecting you with a member of our team now. One moment please.",
        "Sorry, I couldn't come up with an answer to that. Could you rephrase it?",
        "Thank you for calling. Goodbye.",
    )


def phrase_key(
    *,
    tenant_id: str,
    voice_id: str,
    model_id: str,
    settings_fingerprint: str,
    text: str,
) -> str:
    """Hash key binding one phrase render to exactly one tenant + voice setup."""
    tenant = (tenant_id or "").strip()
    if not tenant:
        raise ValueError("tenant_id is required for the phrase cache")
    normalised = _WHITESPACE.sub(" ", text or "").strip()
    material = "\x00".join(
        [tenant, voice_id or "", model_id or "", settings_fingerprint or "", normalised]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


@dataclass
class PhraseCacheStats:
    hits: int = 0
    misses: int = 0
    renders: int = 0
    render_failures: int = 0
    evictions: int = 0
    expirations: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "renders": self.renders,
            "render_failures": self.render_failures,
            "evictions": self.evictions,
            "expirations": self.expirations,
        }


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


class PhraseCache:
    """TTL + LRU cache for pre-rendered phrase audio, keyed per tenant."""

    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = max(1.0, float(ttl_seconds))
        self._max = max(1, int(max_entries))
        self._clock = clock
        self._entries: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
        self._locks: dict[str, asyncio.Lock] = {}
        self.stats = PhraseCacheStats()

    @classmethod
    def from_env(cls, source: Optional[Mapping[str, str]] = None) -> "PhraseCache":
        env = os.environ if source is None else source
        return cls(
            ttl_seconds=_int_from_env(
                env,
                "VOICE_PHRASE_CACHE_TTL_SECONDS",
                DEFAULT_TTL_SECONDS,
                60,
                86_400,
            ),
            max_entries=_int_from_env(
                env, "VOICE_PHRASE_CACHE_MAX_ENTRIES", DEFAULT_MAX_ENTRIES, 16, 8192
            ),
        )

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, key: str) -> Optional[bytes]:
        item = self._entries.get(key)
        if item is None:
            return None
        expires_at, audio = item
        if self._clock() >= expires_at:
            del self._entries[key]
            self.stats.expirations += 1
            return None
        self._entries.move_to_end(key)
        return audio

    def put(self, key: str, audio: bytes) -> None:
        if not audio:
            raise ValueError("refusing to cache empty audio")
        self._entries[key] = (self._clock() + self._ttl, audio)
        self._entries.move_to_end(key)
        while len(self._entries) > self._max:
            self._entries.popitem(last=False)
            self.stats.evictions += 1

    def clear(self) -> None:
        self._entries.clear()

    async def get_or_render(
        self,
        *,
        tenant_id: str,
        voice_id: str,
        model_id: str,
        settings_fingerprint: str,
        text: str,
        render: RenderFn,
    ) -> bytes:
        """Cached audio for one tenant phrase, rendering once on a miss."""
        key = phrase_key(
            tenant_id=tenant_id,
            voice_id=voice_id,
            model_id=model_id,
            settings_fingerprint=settings_fingerprint,
            text=text,
        )
        cached = self.get(key)
        if cached is not None:
            self.stats.hits += 1
            return cached
        lock = self._locks.setdefault(key, asyncio.Lock())
        try:
            async with lock:
                # Another caller may have rendered while we waited.
                cached = self.get(key)
                if cached is not None:
                    self.stats.hits += 1
                    return cached
                self.stats.misses += 1
                try:
                    audio = await render(text)
                except Exception:
                    self.stats.render_failures += 1
                    raise
                if not audio:
                    self.stats.render_failures += 1
                    raise ValueError("renderer returned empty audio")
                self.stats.renders += 1
                self.put(key, audio)
                return audio
        finally:
            if not lock.locked():
                self._locks.pop(key, None)


async def pre_render_common_phrases(
    cache: PhraseCache,
    *,
    tenant_id: str,
    voice_id: str,
    model_id: str,
    settings_fingerprint: str,
    render: RenderFn,
    phrases: Optional[Sequence[str]] = None,
) -> dict[str, int]:
    """Warm the cache for one tenant; per-phrase failures are counted, not raised.

    Returns ``{"requested", "rendered_or_cached", "failed"}`` so a caller
    (startup hook, admin action) can report honestly instead of claiming
    the greeting is ready when synthesis failed.
    """
    wanted = tuple(phrases) if phrases is not None else common_phrases()
    ok = 0
    failed = 0
    for phrase in wanted:
        try:
            await cache.get_or_render(
                tenant_id=tenant_id,
                voice_id=voice_id,
                model_id=model_id,
                settings_fingerprint=settings_fingerprint,
                text=phrase,
                render=render,
            )
            ok += 1
        except Exception:  # noqa: BLE001 - one bad phrase must not block the rest
            failed += 1
    return {"requested": len(wanted), "rendered_or_cached": ok, "failed": failed}


__all__ = [
    "DEFAULT_MAX_ENTRIES",
    "DEFAULT_TTL_SECONDS",
    "PhraseCache",
    "PhraseCacheStats",
    "common_phrases",
    "phrase_key",
    "pre_render_common_phrases",
]
