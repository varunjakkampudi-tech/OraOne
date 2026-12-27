"""Fixed-host provider responses must be bounded while reading, not after.

Twilio, Meta, Telegram, Google Drive, OAuth providers, the embeddings
endpoint, Resend, Turnstile and ElevenLabs are fixed hosts, so they need no
SSRF pinning — but a broken or hostile provider response (or a compromised
endpoint) must not be able to force the backend to buffer an unbounded body
before any size check runs. Status-only calls discard the body, small JSON
calls parse one object, and media/document downloads keep a generous cap
whose overflow is a failure, never a silently truncated payload.

Each test serves a counting body several times the cap and asserts the
reader stops near the cap instead of consuming the whole stream.
"""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from app.connectors.google_drive import GoogleDriveConnector
from app.providers.embeddings import EmbeddingError, OpenRouterEmbeddings
from app.services import oauth_service, resend_client, turnstile
from app.services.calls import campaign_service
from app.services.channels import adapters
from app.services.channels_service import verification
from app.services.voice import tts

_CHUNK = 64 * 1024
_STATUS_CAP = 64 * 1024
_JSON_CAP = 256 * 1024


class _CountingAsyncBody:
    def __init__(self, prefix: bytes, chunks: int, filler: bytes = b"x") -> None:
        self.prefix = prefix
        self.chunks = chunks
        self.filler = filler
        self.served = 0

    async def __aiter__(self):
        if self.prefix:
            self.served += len(self.prefix)
            yield self.prefix
        for _ in range(self.chunks):
            self.served += _CHUNK
            yield self.filler * _CHUNK


class _CountingSyncBody:
    def __init__(self, prefix: bytes, chunks: int, filler: bytes = b"x") -> None:
        self.prefix = prefix
        self.chunks = chunks
        self.filler = filler
        self.served = 0

    def __iter__(self):
        if self.prefix:
            self.served += len(self.prefix)
            yield self.prefix
        for _ in range(self.chunks):
            self.served += _CHUNK
            yield self.filler * _CHUNK


def _async_client_factory(monkeypatch, handler, *modules):
    real_client = httpx.AsyncClient

    def factory(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    for module in modules:
        monkeypatch.setattr(module.httpx, "AsyncClient", factory)


def _sync_seams(
    monkeypatch,
    module,
    prefix: bytes,
    chunks: int,
    status: int = 200,
    filler: bytes = b"x",
):
    """Serve a counting body through both the buffered and streaming seams.

    Returns every body created; exactly one seam is used, and the total
    served across both must stay near the cap.
    """
    bodies: list[_CountingSyncBody] = []

    def make_body() -> _CountingSyncBody:
        body = _CountingSyncBody(prefix, chunks, filler=filler)
        bodies.append(body)
        return body

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=make_body())

    real_client = httpx.Client

    def factory(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(module.httpx, "Client", factory)

    def buffered(*args, **kwargs):
        request = httpx.Request("POST", "https://provider.example/")
        response = httpx.Response(status, content=make_body(), request=request)
        response.read()
        return response

    monkeypatch.setattr(module.httpx, "post", buffered)
    monkeypatch.setattr(module.httpx, "get", buffered)
    return bodies


def _served(bodies) -> int:
    return sum(body.served for body in bodies)


# ── status-only channel sends ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_twilio_send_stops_reading_oversize_body(monkeypatch):
    body = _CountingAsyncBody(b"", chunks=16)  # 1 MiB, cap is 64 KiB
    _async_client_factory(
        monkeypatch,
        lambda request: httpx.Response(201, content=body),
        adapters,
    )
    monkeypatch.setattr(
        adapters,
        "get_channels_config",
        lambda: SimpleNamespace(
            twilio_account_sid="AC-test", twilio_auth_token="token-test"
        ),
    )
    parsed = adapters.ParsedInbound(
        channel="sms",
        provider="twilio",
        text="hi",
        to_address="+15550001111",
        reply_to="+15550002222",
    )
    ok = await adapters.TwilioMessagingAdapter().send(
        binding=SimpleNamespace(phone_number=None), parsed=parsed, text="hello"
    )
    assert ok is True
    assert body.served <= _STATUS_CAP + _CHUNK


@pytest.mark.asyncio
async def test_telegram_send_stops_reading_oversize_body(monkeypatch):
    body = _CountingAsyncBody(b"", chunks=16)
    _async_client_factory(
        monkeypatch,
        lambda request: httpx.Response(200, content=body),
        adapters,
    )
    parsed = adapters.ParsedInbound(
        channel="telegram",
        provider="telegram",
        text="hi",
        reply_to="42",
        bot_token="bot-token-test",
    )
    ok = await adapters.TelegramAdapter().send(
        binding=SimpleNamespace(configuration={}), parsed=parsed, text="hello"
    )
    assert ok is True
    assert body.served <= _STATUS_CAP + _CHUNK


# ── small JSON provider calls ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_place_call_stops_reading_oversize_body(monkeypatch):
    body = _CountingAsyncBody(b'{"sid": "CA-test"}', chunks=16, filler=b" ")
    _async_client_factory(
        monkeypatch,
        lambda request: httpx.Response(201, content=body),
        campaign_service,
    )
    cfg = SimpleNamespace(
        twilio_account_sid="AC-test",
        twilio_auth_token="token-test",
        twilio_phone_number="+15550001111",
        public_api_base_url="https://api.example.test",
    )
    monkeypatch.setattr(campaign_service, "get_channels_config", lambda: cfg)
    monkeypatch.setattr(campaign_service, "require_calling_config", lambda: None)
    sid = await campaign_service.place_call(
        SimpleNamespace(id="attempt-1"), to_number="+15550002222"
    )
    assert sid == "CA-test"
    assert body.served <= _JSON_CAP + _CHUNK


@pytest.mark.asyncio
async def test_meta_graph_verification_stops_reading_oversize_body(monkeypatch):
    body = _CountingAsyncBody(b'{"id": "123"}', chunks=16, filler=b" ")
    _async_client_factory(
        monkeypatch,
        lambda request: httpx.Response(200, content=body),
        SimpleNamespace(httpx=httpx),
    )
    monkeypatch.setattr(
        "app.services.channels.config.get_channels_config",
        lambda: SimpleNamespace(
            meta_whatsapp_access_token="token-test",
            meta_instagram_access_token="token-test",
        ),
    )
    row = SimpleNamespace(channel="whatsapp")
    assert await verification._verify_via_meta_graph(row, "123") is True
    assert body.served <= _JSON_CAP + _CHUNK


@pytest.mark.asyncio
async def test_turnstile_stops_reading_oversize_body(monkeypatch):
    body = _CountingAsyncBody(b'{"success": true}', chunks=16, filler=b" ")
    _async_client_factory(
        monkeypatch,
        lambda request: httpx.Response(200, content=body),
        turnstile,
    )
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret-test")
    await turnstile.verify_turnstile("token-test")
    assert body.served <= _JSON_CAP + _CHUNK


def test_oauth_token_stops_reading_oversize_body(monkeypatch):
    bodies = _sync_seams(
        monkeypatch, oauth_service, b'{"access_token": "a"}', 16, filler=b" "
    )
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-test")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret-test")
    cfg = oauth_service._cfg("google_drive")
    payload = oauth_service._post_token(cfg, {"grant_type": "refresh_token"})
    assert payload["access_token"] == "a"
    assert _served(bodies) <= _JSON_CAP + _CHUNK


def test_embeddings_stops_reading_oversize_body(monkeypatch):
    from app.providers import embeddings

    bodies = _sync_seams(monkeypatch, embeddings, b"", 64)  # 4 MiB of junk
    provider = OpenRouterEmbeddings("key-test", dim=3)
    with pytest.raises(EmbeddingError):
        provider.embed(["hello"])
    # Cap is sized from the batch shape (1 x 3) with a generous floor.
    assert _served(bodies) <= 1024 * 1024 + _CHUNK


# ── status-only sync provider call ───────────────────────────────────────────


def test_resend_stops_reading_oversize_body():
    body = _CountingSyncBody(b"", chunks=16)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
    ok = resend_client.send(
        api_key="key-test",
        from_address="sender@example.test",
        to="reader@example.test",
        subject="Code",
        html="<p>123456</p>",
        text="123456",
        idempotency_key="test-key",
        transport=transport,
    )
    assert ok is True
    assert body.served <= _STATUS_CAP + _CHUNK


# ── media / document downloads: overflow is a failure, not truncation ───────


@pytest.mark.asyncio
async def test_tts_oversize_audio_falls_back_instead_of_truncating(monkeypatch):
    monkeypatch.setattr(tts, "_MAX_AUDIO_BYTES", 1024 * 1024, raising=False)
    body = _CountingAsyncBody(b"", chunks=64)  # 4 MiB, cap patched to 1 MiB
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
    provider = tts.ElevenLabsProvider(
        api_key="key-test",
        voice_id="voice123",
        model_id="model-test",
        public_base_url="https://api.example.test",
        transport=transport,
    )
    with pytest.raises(tts.SpeechUnavailable):
        await provider.speak("hello")
    assert body.served <= 1024 * 1024 + _CHUNK


def test_drive_download_oversize_is_skipped_not_truncated(monkeypatch):
    from app.connectors import google_drive

    monkeypatch.setattr(google_drive, "_MAX_DOWNLOAD_BYTES", 1024 * 1024, raising=False)
    bodies = _sync_seams(monkeypatch, google_drive, b"", 64)  # 4 MiB
    connector = GoogleDriveConnector()
    assert connector._download("token-test", "file-1") is None
    assert _served(bodies) <= 1024 * 1024 + _CHUNK


def test_drive_list_stops_reading_oversize_body(monkeypatch):
    from app.connectors import google_drive

    bodies = _sync_seams(monkeypatch, google_drive, b'{"files": []}', 128, filler=b" ")
    connector = GoogleDriveConnector()
    assert connector._drive_list("token-test", q="trashed = false") == []
    assert _served(bodies) <= 4 * 1024 * 1024 + _CHUNK


def test_drive_download_small_body_unchanged(monkeypatch):
    from app.connectors import google_drive

    bodies = _sync_seams(monkeypatch, google_drive, b"small document", 0)
    connector = GoogleDriveConnector()
    assert connector._download("token-test", "file-1") == b"small document"
    assert _served(bodies) == len(b"small document")
