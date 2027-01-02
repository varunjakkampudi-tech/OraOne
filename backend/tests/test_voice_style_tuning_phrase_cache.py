"""Voice naturalness: reply style, ElevenLabs tuning, phrase cache.

No provider is called: rendering is a fake callable, and the tuning /
style layers are pure configuration and text shaping.
"""

from __future__ import annotations

import asyncio

import pytest

from app.services import assistant_profiles
from app.services.voice.phrase_cache import (
    PhraseCache,
    common_phrases,
    phrase_key,
    pre_render_common_phrases,
)
from app.services.voice.style import (
    VoiceStyleConfig,
    shape_spoken_reply,
    voice_style_prompt,
)
from app.services.voice.tuning import ElevenLabsVoiceSettings

# ── style ────────────────────────────────────────────────────────────────


def test_voice_prompt_is_short_indian_english_and_discloses_no_human_claim():
    prompt = voice_style_prompt()
    assert "Indian-English" in prompt
    assert "at most 2 short sentences" in prompt
    assert "Never claim to be human" in prompt
    assert "citation" in prompt
    # The call_centre persona profile carries exactly this block.
    assert assistant_profiles.PROFILE_STYLE["call_centre"] == prompt
    assert prompt in assistant_profiles.system_prompt("call_centre")


def test_shape_strips_citations_markdown_links_and_symbols():
    shaped = shape_spoken_reply(
        "**Sure** — the plan is ₹500 per month [1], see https://example.com/plans "
        "for details [2]. It includes 10% off today."
    )
    assert "[" not in shaped and "http" not in shaped and "₹" not in shaped
    assert "500 rupees" in shaped
    assert "10 percent" in shaped


def test_shape_caps_sentences_and_chars():
    text = "One. Two. Three. Four."
    assert shape_spoken_reply(text) == "One. Two."
    long = "word " * 200
    capped = shape_spoken_reply(long.strip() + ".")
    assert len(capped) <= VoiceStyleConfig().max_chars
    assert shape_spoken_reply("") == ""
    assert shape_spoken_reply(None) == ""


def test_style_config_env_clamps_and_backchannel_is_opt_in():
    cfg = VoiceStyleConfig.from_env(
        {
            "VOICE_REPLY_MAX_SENTENCES": "9",
            "VOICE_REPLY_MAX_CHARS": "10",
            "VOICE_BACKCHANNEL_ENABLED": "true",
            "VOICE_BACKCHANNEL_PHRASES": "Sure, Yes please",
        }
    )
    assert cfg.max_sentences == 3
    assert cfg.max_chars == 80
    assert cfg.backchannel_enabled is True
    shaped = shape_spoken_reply("We open at ten in the morning.", cfg)
    assert shaped.startswith(("Sure,", "Yes please,"))

    # Default: no filler is added.
    assert shape_spoken_reply("We open at ten.") == "We open at ten."
    # An acknowledgement opening never gets a second filler.
    assert shape_spoken_reply("Sorry, we are closed today.", cfg).startswith("Sorry,")


# ── tuning ───────────────────────────────────────────────────────────────


def test_tuning_defaults_and_payload():
    settings = ElevenLabsVoiceSettings.from_env({})
    assert settings.stability == 0.45
    assert settings.similarity_boost == 0.75
    assert settings.style == 0.15
    assert settings.speed == 1.0
    assert settings.use_speaker_boost is True
    assert settings.to_payload() == {
        "voice_settings": {
            "stability": 0.45,
            "similarity_boost": 0.75,
            "style": 0.15,
            "speed": 1.0,
            "use_speaker_boost": True,
        }
    }


def test_tuning_env_clamps_and_invalid_falls_back():
    settings = ElevenLabsVoiceSettings.from_env(
        {
            "ELEVENLABS_STABILITY": "2",
            "ELEVENLABS_SPEED": "0.1",
            "ELEVENLABS_STYLE": "not-a-number",
            "ELEVENLABS_USE_SPEAKER_BOOST": "off",
        }
    )
    assert settings.stability == 1.0
    assert settings.speed == 0.7
    assert settings.style == 0.15
    assert settings.use_speaker_boost is False
    # Direct construction is clamped too, and the fingerprint tracks changes.
    assert ElevenLabsVoiceSettings(speed=9).speed == 1.2
    assert settings.fingerprint() != ElevenLabsVoiceSettings().fingerprint()
    assert settings.fingerprint() == settings.fingerprint()


# ── phrase cache ─────────────────────────────────────────────────────────


def test_phrase_key_is_tenant_and_setup_scoped():
    base = dict(
        voice_id="voice1",
        model_id="eleven_flash_v2_5",
        settings_fingerprint="abc",
        text="Hello, thanks for calling.",
    )
    key_a = phrase_key(tenant_id="org-a", **base)
    assert key_a == phrase_key(
        tenant_id="org-a", **{**base, "text": " Hello,  thanks for calling. "}
    )
    assert key_a != phrase_key(tenant_id="org-b", **base)
    assert key_a != phrase_key(
        tenant_id="org-a", **{**base, "settings_fingerprint": "xyz"}
    )
    assert key_a != phrase_key(tenant_id="org-a", **{**base, "voice_id": "voice2"})
    with pytest.raises(ValueError):
        phrase_key(tenant_id=" ", **base)


def test_common_phrases_keep_disclosure_and_never_invent_a_name():
    phrases = common_phrases()
    assert "AI assistant" in phrases[0]
    assert "transcribed and stored" in phrases[0]
    named = common_phrases("Example Clinics")
    assert "thanks for calling Example Clinics" in named[0]
    assert len(phrases) == len(named) >= 5


def test_phrase_cache_renders_once_per_tenant_and_expires():
    now = [1000.0]
    cache = PhraseCache(ttl_seconds=60, max_entries=4, clock=lambda: now[0])
    renders: list[str] = []

    async def render(text: str) -> bytes:
        renders.append(text)
        return b"audio:" + text.encode()

    async def run(tenant: str) -> bytes:
        return await cache.get_or_render(
            tenant_id=tenant,
            voice_id="voice1",
            model_id="m1",
            settings_fingerprint="fp",
            text="One moment please.",
            render=render,
        )

    assert asyncio.run(run("org-a")) == b"audio:One moment please."
    assert asyncio.run(run("org-a")) == b"audio:One moment please."
    assert len(renders) == 1  # second call was a hit
    # Same wording, different tenant: rendered again, never shared.
    asyncio.run(run("org-b"))
    assert len(renders) == 2
    assert cache.stats.hits == 1 and cache.stats.misses == 2

    now[0] += 61  # past the TTL
    asyncio.run(run("org-a"))
    assert len(renders) == 3
    assert cache.stats.expirations >= 1


def test_phrase_cache_single_flight_and_failure_not_cached():
    cache = PhraseCache(ttl_seconds=60, max_entries=4)
    calls = 0

    async def slow_render(text: str) -> bytes:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return b"audio"

    async def burst() -> list[bytes]:
        return await asyncio.gather(
            *[
                cache.get_or_render(
                    tenant_id="org-a",
                    voice_id="v",
                    model_id="m",
                    settings_fingerprint="fp",
                    text="Hello.",
                    render=slow_render,
                )
                for _ in range(5)
            ]
        )

    assert asyncio.run(burst()) == [b"audio"] * 5
    assert calls == 1

    async def failing(text: str) -> bytes:
        raise RuntimeError("provider down")

    with pytest.raises(RuntimeError):
        asyncio.run(
            cache.get_or_render(
                tenant_id="org-a",
                voice_id="v",
                model_id="m",
                settings_fingerprint="fp",
                text="Goodbye.",
                render=failing,
            )
        )
    assert cache.stats.render_failures == 1
    assert len(cache) == 1  # failure left nothing behind


def test_pre_render_counts_failures_honestly_and_lru_evicts():
    cache = PhraseCache(ttl_seconds=60, max_entries=2)

    async def render(text: str) -> bytes:
        if "Goodbye" in text:
            raise RuntimeError("no")
        return b"a:" + text.encode()

    result = asyncio.run(
        pre_render_common_phrases(
            cache,
            tenant_id="org-a",
            voice_id="v",
            model_id="m",
            settings_fingerprint="fp",
            render=render,
            phrases=["Hello.", "One moment please.", "Goodbye."],
        )
    )
    assert result == {"requested": 3, "rendered_or_cached": 2, "failed": 1}

    for i in range(3):
        cache.put(f"key-{i}", b"x")
    assert len(cache) == 2
    assert cache.stats.evictions >= 1
    with pytest.raises(ValueError):
        cache.put("empty", b"")


def test_phrase_cache_env_clamps():
    cache = PhraseCache.from_env(
        {
            "VOICE_PHRASE_CACHE_TTL_SECONDS": "5",
            "VOICE_PHRASE_CACHE_MAX_ENTRIES": "99999",
        }
    )
    assert cache._ttl == 60
    assert cache._max == 8192
