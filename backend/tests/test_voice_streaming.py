"""Streaming voice: chunking, latency, session token, relay socket, fallback.

No network and no real calls. Twilio messages are simulated JSON frames and
the model/TTS are fakes with stated delays, so the simulated first-audio
measurement is a pipeline budget check, not a provider latency claim.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from twilio.request_validator import RequestValidator

from app.api.voice import routes as voice_routes
from app.database.session import get_db
from app.services import omnichannel_service, rag_answer
from app.services.voice import streaming, twiml
from app.services.voice.chunking import SentenceChunker
from app.services.voice.tts import SpeechUnavailable

AUTH_TOKEN = "test-auth-token"  # noqa: S105 - test fixture, not a credential
PUBLIC_BASE = "https://voice.example.test"
BUSINESS = "+15550000000"
CALLER = "+447700900123"
VOICE_ID = "voiceId12345"


def _cfg(**overrides):
    base = {
        "twilio_auth_token": AUTH_TOKEN,
        "public_api_base_url": PUBLIC_BASE,
        "voice_say_voice": "alice",
        "voice_handoff_number": "+15557654321",
        "elevenlabs_api_key": "",
        "elevenlabs_voice_id": VOICE_ID,
        "elevenlabs_model_id": "eleven_flash_v2_5",
        "voice_streaming_enabled": True,
        "voice_streaming_language": "en-US",
        "voice_streaming_transcription_provider": "Deepgram",
        "voice_streaming_speech_model": "flux-general-en",
        "voice_streaming_eot_threshold": "0.7",
        "voice_streaming_interrupt_sensitivity": "medium",
        "voice_gather_speech_timeout": "auto",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


# ── Sentence chunking ────────────────────────────────────────────────────────


def test_chunker_emits_sentences_as_deltas_arrive():
    chunker = SentenceChunker()
    assert chunker.feed("We are open from nine") == []
    assert chunker.feed(" to five. We close") == ["We are open from nine to five."]
    assert chunker.feed(" on Sundays.") == []  # end punctuation waits for lookahead
    assert chunker.flush() == ["We close on Sundays."]


def test_chunker_keeps_decimals_and_abbreviations_together():
    chunker = SentenceChunker()
    out = chunker.feed("Dr. Rao charges 3.5 thousand rupees. Bookings open Monday. ")
    assert out == [
        "Dr. Rao charges 3.5 thousand rupees.",
        "Bookings open Monday.",
    ]


def test_chunker_first_clause_leaves_early_for_latency():
    chunker = SentenceChunker(first_clause_min_chars=40)
    out = chunker.feed(
        "We are open from nine in the morning until five in the evening, "
        "and the team can also help"
    )
    assert out == ["We are open from nine in the morning until five in the evening,"]


def test_chunker_cleans_markdown_and_citations_and_caps_length():
    chunker = SentenceChunker(max_chunk_chars=60)
    out = chunker.feed("**Hours** are nine to five [1][2]. " + "word " * 40)
    assert out[0] == "Hours are nine to five."
    assert all(len(chunk) <= 60 for chunk in out)


# ── Latency accounting ───────────────────────────────────────────────────────


def test_turn_latency_summary_milliseconds_and_proxy_label():
    ticks = iter([100.0, 100.25, 100.4, 100.55])
    latency = streaming.TurnLatency(
        transport="conversation_relay", call_sid="CA1", clock=lambda: next(ticks)
    )
    latency.mark_stt_end()
    latency.mark_llm_first_token()
    latency.mark_first_sentence()
    latency.mark_first_audio()
    summary = latency.summary()
    assert summary["llm_first_token_ms"] == 250
    assert summary["first_sentence_ms"] == 400
    assert summary["first_audio_ms"] == 550
    assert summary["tts_first_byte_ms"] is None
    assert summary["first_audio_is_proxy"] is True


@pytest.mark.asyncio
async def test_simulated_first_audio_under_800ms():
    """Pipeline budget with stated fake delays: 120 ms model, 150 ms TTS.

    This measures our chunking/pipeline overhead on top of those fakes. It
    does not measure Twilio, ElevenLabs or model provider latency.
    """
    latency = streaming.TurnLatency(transport="simulated_audio", call_sid="CA-sim")
    latency.mark_stt_end()

    async def sentences():
        await asyncio.sleep(0.12)  # simulated model time to first sentence
        latency.mark_llm_first_token()
        yield "We are open from nine to five."

    async def fake_tts(_sentence):
        await asyncio.sleep(0.15)  # simulated TTS time to first byte
        yield b"\xff" * 160

    started = time.monotonic()
    chunks = [
        chunk
        async for chunk in streaming.run_tts_pipeline(sentences(), fake_tts, latency)
    ]
    elapsed_ms = (time.monotonic() - started) * 1000
    assert chunks
    summary = latency.summary()
    assert summary["first_audio_ms"] is not None
    assert summary["first_audio_ms"] < 800
    assert elapsed_ms < 800


# ── Session token and config gate ────────────────────────────────────────────


def test_session_token_roundtrip_tamper_and_expiry():
    payload = {"org_id": "o1", "call_sid": "CA1"}
    token = streaming.mint_session_token(payload, key=AUTH_TOKEN, now=1000.0)
    assert (
        streaming.verify_session_token(token, key=AUTH_TOKEN, now=1001.0)["call_sid"]
        == "CA1"
    )
    body, signature = token.split(".")
    assert (
        streaming.verify_session_token(
            body + "." + signature[::-1], key=AUTH_TOKEN, now=1001.0
        )
        is None
    )
    assert streaming.verify_session_token(token, key="other", now=1001.0) is None
    assert (
        streaming.verify_session_token(token, key=AUTH_TOKEN, now=1000.0 + 1801) is None
    )
    assert streaming.verify_session_token("garbage", key=AUTH_TOKEN) is None
    assert streaming.verify_session_token(None, key=AUTH_TOKEN) is None


def test_streaming_ready_is_off_by_default_and_fail_closed():
    assert streaming.streaming_ready(_cfg(voice_streaming_enabled=False))[0] is False
    assert streaming.streaming_ready(_cfg(elevenlabs_voice_id=""))[0] is False
    assert (
        streaming.streaming_ready(_cfg(public_api_base_url="http://x.test"))[0] is False
    )
    assert (
        streaming.streaming_ready(_cfg(voice_streaming_eot_threshold="2"))[0] is False
    )
    assert streaming.streaming_ready(_cfg())[0] is True
    assert (
        streaming.relay_websocket_url(_cfg())
        == "wss://voice.example.test/api/voice/relay"
    )


# ── TwiML ────────────────────────────────────────────────────────────────────


def test_conversation_relay_twiml_shape_and_escaping():
    doc = twiml.conversation_relay(
        websocket_url="wss://voice.example.test/api/voice/relay",
        action=f"{PUBLIC_BASE}/api/voice/relay-ended?direction=inbound",
        welcome_greeting='Hello "caller" & welcome.',
        session_token="tok.en",
        voice_id=VOICE_ID,
        speech_model="flux-general-en",
        eot_threshold="0.7",
    )
    root = ET.fromstring(doc)
    connect = root.find("Connect")
    relay = connect.find("ConversationRelay")
    assert connect.get("action").endswith("direction=inbound")
    assert relay.get("ttsProvider") == "ElevenLabs"
    assert relay.get("voice") == VOICE_ID
    assert relay.get("interruptible") == "speech"
    assert relay.get("welcomeGreeting") == 'Hello "caller" & welcome.'
    assert relay.find("Parameter").get("value") == "tok.en"


# ── ElevenLabs streaming client ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_elevenlabs_streaming_tts_yields_bytes_and_marks_first_byte():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, content=b"\xff" * 320)

    first = []
    chunks = [
        chunk
        async for chunk in streaming.stream_elevenlabs_tts(
            "Hello there.",
            api_key="test-key",
            voice_id=VOICE_ID,
            model_id="eleven_flash_v2_5",
            transport=httpx.MockTransport(handler),
            on_first_byte=lambda: first.append(True),
        )
    ]
    assert b"".join(chunks) == b"\xff" * 320
    assert first == [True]
    assert "/stream" in seen["url"]
    assert "output_format=ulaw_8000" in seen["url"]


@pytest.mark.asyncio
async def test_elevenlabs_streaming_tts_failure_is_speech_unavailable():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"no")

    with pytest.raises(SpeechUnavailable):
        [
            chunk
            async for chunk in streaming.stream_elevenlabs_tts(
                "Hello.",
                api_key="test-key",
                voice_id=VOICE_ID,
                model_id="eleven_flash_v2_5",
                transport=httpx.MockTransport(handler),
            )
        ]
    with pytest.raises(SpeechUnavailable):
        [
            chunk
            async for chunk in streaming.stream_elevenlabs_tts(
                "Hello.", api_key="", voice_id=VOICE_ID, model_id="m"
            )
        ]


# ── Webhook selection and relay-ended fallback ───────────────────────────────


@pytest.fixture
def harness(monkeypatch):
    state = SimpleNamespace(
        cfg=_cfg(),
        binding=SimpleNamespace(
            organization_id=uuid.uuid4(), agent_id=uuid.uuid4(), project_id=None
        ),
        stream_events=None,
        partials=[],
    )

    async def fake_resolve(_db, _number):
        return state.binding

    async def fake_admit(_db, _org, _sid):
        return True

    async def fake_not_blocked(*_args, **_kwargs):
        return False

    async def fake_stamp(_db, *, organization_id):
        return None

    @asynccontextmanager
    async def fake_session_scope():
        yield SimpleNamespace()

    async def fake_stream(_db, msg, *, on_first_token=None, latency=None):
        if on_first_token is not None:
            on_first_token()
        for event in state.stream_events(msg):
            yield event

    monkeypatch.setattr(voice_routes, "get_channels_config", lambda: state.cfg)
    monkeypatch.setattr(voice_routes, "_resolve_binding", fake_resolve)
    monkeypatch.setattr(voice_routes, "_admit_inbound_call", fake_admit)
    monkeypatch.setattr(voice_routes, "_inbound_continuation_blocked", fake_not_blocked)
    monkeypatch.setattr(voice_routes, "_calling_blocked_for_org", fake_not_blocked)
    monkeypatch.setattr(voice_routes, "_calling_blocked_by_config", lambda: False)
    monkeypatch.setattr(voice_routes, "session_scope", fake_session_scope)
    monkeypatch.setattr(voice_routes, "stamp_org_context", fake_stamp)
    monkeypatch.setattr(
        voice_routes,
        "_record_partial_background",
        lambda org, conv, spoken: state.partials.append((org, conv, spoken)),
    )
    monkeypatch.setattr(omnichannel_service, "handle_inbound_stream", fake_stream)

    app = FastAPI()
    app.include_router(voice_routes.router)

    async def fake_db():
        yield SimpleNamespace()

    app.dependency_overrides[get_db] = fake_db
    state.client = TestClient(app)
    return state


def _sign(path: str, params: dict) -> str:
    return RequestValidator(AUTH_TOKEN).compute_signature(PUBLIC_BASE + path, params)


def _post(harness, path: str, data: dict):
    return harness.client.post(
        path, data=data, headers={"X-Twilio-Signature": _sign(path, data)}
    )


def _inbound_form():
    return {"To": BUSINESS, "From": CALLER, "CallSid": "CA123"}


def test_inbound_uses_streaming_when_enabled(harness):
    response = _post(harness, "/api/voice/inbound", _inbound_form())
    assert response.status_code == 200
    relay = ET.fromstring(response.text).find("Connect/ConversationRelay")
    assert relay is not None
    assert relay.get("url") == "wss://voice.example.test/api/voice/relay"
    assert "AI assistant" in relay.get("welcomeGreeting")
    token = relay.find("Parameter").get("value")
    payload = streaming.verify_session_token(token, key=AUTH_TOKEN)
    assert payload["call_sid"] == "CA123"
    assert payload["org_id"] == str(harness.binding.organization_id)


def test_inbound_falls_back_to_gather_when_streaming_off(harness):
    harness.cfg = _cfg(voice_streaming_enabled=False)
    response = _post(harness, "/api/voice/inbound", _inbound_form())
    root = ET.fromstring(response.text)
    assert root.find("Gather") is not None
    assert root.find("Connect") is None


def test_inbound_falls_back_to_gather_when_streaming_misconfigured(harness):
    harness.cfg = _cfg(elevenlabs_voice_id="")
    response = _post(harness, "/api/voice/inbound", _inbound_form())
    assert ET.fromstring(response.text).find("Gather") is not None


def test_relay_ended_failure_continues_on_gather(harness):
    data = {**_inbound_form(), "SessionStatus": "failed", "ErrorCode": "64101"}
    response = _post(harness, "/api/voice/relay-ended?direction=inbound", data)
    root = ET.fromstring(response.text)
    gather = root.find("Gather")
    assert gather is not None
    assert "continue" in gather.find("Say").text.lower()


def test_relay_ended_handoff_and_opt_out_and_normal_end(harness):
    handoff = {
        **_inbound_form(),
        "HandoffData": json.dumps({"reason": "handoff"}),
    }
    root = ET.fromstring(
        _post(harness, "/api/voice/relay-ended?direction=inbound", handoff).text
    )
    assert root.find("Dial") is not None

    opt_out = {**_inbound_form(), "HandoffData": json.dumps({"reason": "opt_out"})}
    root = ET.fromstring(
        _post(harness, "/api/voice/relay-ended?direction=inbound", opt_out).text
    )
    assert "removed" in root.find("Say").text

    normal = {**_inbound_form(), "SessionStatus": "ended"}
    root = ET.fromstring(
        _post(harness, "/api/voice/relay-ended?direction=inbound", normal).text
    )
    assert root.find("Hangup") is not None
    assert root.find("Say") is None


def test_relay_ended_unsigned_is_rejected(harness):
    response = harness.client.post(
        "/api/voice/relay-ended?direction=inbound", data=_inbound_form()
    )
    assert response.status_code == 401


# ── Relay WebSocket ──────────────────────────────────────────────────────────


def _ws_signature() -> str:
    return RequestValidator(AUTH_TOKEN).compute_signature(
        "wss://voice.example.test/api/voice/relay", {}
    )


def _setup_message(harness, token: str | None = None) -> dict:
    if token is None:
        token = streaming.mint_session_token(
            {
                "org_id": str(harness.binding.organization_id),
                "agent_id": str(harness.binding.agent_id),
                "project_id": None,
                "direction": "inbound",
                "call_sid": "CA123",
                "business": BUSINESS,
                "contact": CALLER,
            },
            key=AUTH_TOKEN,
        )
    return {
        "type": "setup",
        "callSid": "CA123",
        "from": CALLER,
        "to": BUSINESS,
        "customParameters": {"sessionToken": token},
    }


def _reply_events(_msg):
    conversation_id = uuid.uuid4()
    return [
        omnichannel_service.StreamedTurnEvent(
            "sentence", "We are open nine to five.", conversation_id=conversation_id
        ),
        omnichannel_service.StreamedTurnEvent(
            "sentence", "Anything else?", conversation_id=conversation_id
        ),
        omnichannel_service.StreamedTurnEvent(
            "final",
            reply=omnichannel_service.OutboundReply(text="done", handled=True),
            conversation_id=conversation_id,
        ),
    ]


def test_relay_socket_streams_sentence_tokens(harness):
    harness.stream_events = _reply_events
    with harness.client.websocket_connect(
        "/api/voice/relay", headers={"X-Twilio-Signature": _ws_signature()}
    ) as ws:
        ws.send_json(_setup_message(harness))
        ws.send_json(
            {"type": "prompt", "voicePrompt": "What are your hours?", "last": True}
        )
        first = ws.receive_json()
        second = ws.receive_json()
        last = ws.receive_json()
    assert first == {
        "type": "text",
        "token": "We are open nine to five. ",
        "last": False,
    }
    assert second["token"] == "Anything else? "
    assert last == {"type": "text", "token": "", "last": True}


def test_relay_socket_rejects_bad_handshake_signature(harness):
    harness.stream_events = _reply_events
    with pytest.raises(WebSocketDisconnect):
        with harness.client.websocket_connect(
            "/api/voice/relay", headers={"X-Twilio-Signature": "bogus"}
        ) as ws:
            ws.receive_json()


def test_relay_socket_rejects_forged_session_token(harness):
    harness.stream_events = _reply_events
    with harness.client.websocket_connect(
        "/api/voice/relay", headers={"X-Twilio-Signature": _ws_signature()}
    ) as ws:
        ws.send_json(_setup_message(harness, token="forged.token"))
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_relay_socket_human_request_ends_with_handoff(harness):
    harness.stream_events = _reply_events
    with harness.client.websocket_connect(
        "/api/voice/relay", headers={"X-Twilio-Signature": _ws_signature()}
    ) as ws:
        ws.send_json(_setup_message(harness))
        ws.send_json(
            {"type": "prompt", "voicePrompt": "Please talk to a person", "last": True}
        )
        message = ws.receive_json()
    assert message["type"] == "end"
    assert json.loads(message["handoffData"])["reason"] == "handoff"


def test_relay_socket_interrupt_cancels_turn_and_records_partial(harness, monkeypatch):
    conversation_id = uuid.uuid4()

    async def slow_stream(_db, msg, *, on_first_token=None, latency=None):
        yield omnichannel_service.StreamedTurnEvent(
            "sentence", "First part.", conversation_id=conversation_id
        )
        await asyncio.sleep(30)
        yield omnichannel_service.StreamedTurnEvent(
            "sentence", "Never heard.", conversation_id=conversation_id
        )

    async def fast_stream(_db, msg, *, on_first_token=None, latency=None):
        yield omnichannel_service.StreamedTurnEvent(
            "sentence", "Second answer.", conversation_id=conversation_id
        )
        yield omnichannel_service.StreamedTurnEvent(
            "final",
            reply=omnichannel_service.OutboundReply(text="done", handled=True),
            conversation_id=conversation_id,
        )

    streams = iter([slow_stream, fast_stream])
    monkeypatch.setattr(
        omnichannel_service,
        "handle_inbound_stream",
        lambda *a, **k: next(streams)(*a, **k),
    )
    with harness.client.websocket_connect(
        "/api/voice/relay", headers={"X-Twilio-Signature": _ws_signature()}
    ) as ws:
        ws.send_json(_setup_message(harness))
        ws.send_json(
            {"type": "prompt", "voicePrompt": "Tell me everything", "last": True}
        )
        assert ws.receive_json()["token"] == "First part. "
        ws.send_json({"type": "interrupt", "utteranceUntilInterrupt": "First"})
        ws.send_json({"type": "prompt", "voicePrompt": "Short version?", "last": True})
        assert ws.receive_json()["token"] == "Second answer. "
        assert ws.receive_json()["last"] is True
    assert harness.partials
    assert harness.partials[0][2] == "First part."


# ── Streaming answer grounding gate ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_answer_stream_never_speaks_unsupported_sentence(monkeypatch):
    chunk = SimpleNamespace(content="We are open from nine to five on weekdays.")

    async def fake_search(*_args, **_kwargs):
        return [chunk]

    async def fake_resolve_model(*_args, **_kwargs):
        return "test-model"

    async def fake_reserve(*_args, **_kwargs):
        return SimpleNamespace(token_estimate=100)

    async def fake_settle(*_args, **_kwargs):
        return None

    class FakeProvider:
        async def stream(self, *_args, **_kwargs):
            yield "We are open from nine to five on weekdays. "
            yield "We also deliver free pizzas across the whole city every night. "

    monkeypatch.setattr(rag_answer.rag_service, "hybrid_search", fake_search)
    monkeypatch.setattr(rag_answer.rag_service, "dedupe_sources", lambda _c: [])
    monkeypatch.setattr(
        rag_answer.rag_service, "compute_confidence", lambda _c, _q: 0.9
    )
    monkeypatch.setattr(
        rag_answer.rag_service,
        "build_context",
        lambda _c, max_chars=6000: chunk.content,
    )
    monkeypatch.setattr(rag_answer, "_resolve_model", fake_resolve_model)
    monkeypatch.setattr(rag_answer.usage_service, "reserve_ai_call", fake_reserve)
    monkeypatch.setattr(rag_answer.usage_service, "settle_ai_call", fake_settle)
    monkeypatch.setattr(rag_answer, "get_provider", lambda: FakeProvider())

    events = [
        event
        async for event in rag_answer.answer_query_stream(
            SimpleNamespace(),
            "What are your opening hours?",
            uuid.uuid4(),
            project_id=uuid.uuid4(),
        )
    ]
    sentences = [e.text for e in events if e.kind == "sentence"]
    assert sentences == ["We are open from nine to five on weekdays."]
    final = events[-1].result
    assert "pizza" not in final["answer"]
