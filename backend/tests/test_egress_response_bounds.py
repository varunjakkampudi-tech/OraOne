"""Outbound fetch response bodies must be bounded while reading, not after.

The crawler truncates page bodies to ``MAX_BYTES`` and the webhook senders
only need the status code, but all three used to let ``httpx`` buffer the
entire response first. A hostile or broken remote server (a crawled site, a
redirect target, a webhook receiver) could therefore force unbounded memory
use in the shared backend/worker with one oversize or endless body. These
tests serve a counting body and assert the reader stops near the cap
instead of consuming the whole stream.
"""

from __future__ import annotations

import gzip
from types import SimpleNamespace

import httpx
import pytest

from app.services import egress_guard, webhook_service, website_crawler
from app.services.website_crawler.safety import MAX_BYTES
from app.services.workflow.webhook import _step_webhook

PUBLIC_IP = "93.184.216.34"
_CHUNK = 64 * 1024


def _resolver(host, port, *args, **kwargs):
    return [(2, 1, 6, "", (PUBLIC_IP, port or 0))]


class _CountingBody:
    """Async byte stream recording how much the reader actually pulled."""

    def __init__(self, chunks: int) -> None:
        self.chunks = chunks
        self.served = 0

    async def __aiter__(self):
        for _ in range(self.chunks):
            self.served += _CHUNK
            yield b"x" * _CHUNK


def _mock_client_factory(monkeypatch, handler, *modules):
    real_client = httpx.AsyncClient

    def factory(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    for module in modules:
        monkeypatch.setattr(module.httpx, "AsyncClient", factory)
    return factory


@pytest.mark.asyncio
async def test_crawler_fetch_stops_reading_at_page_cap(monkeypatch):
    monkeypatch.setattr(egress_guard.socket, "getaddrinfo", _resolver)
    body = _CountingBody(chunks=(MAX_BYTES // _CHUNK) * 2)  # 2x the cap

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html"}, content=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        status, _ctype, text = await website_crawler._fetch(
            client, "https://public.example/big"
        )

    assert status == 200
    assert len(text) == MAX_BYTES
    # Stopped near the cap (one chunk of slack), did not buffer all 2x.
    assert body.served <= MAX_BYTES + _CHUNK


@pytest.mark.asyncio
async def test_crawler_fetch_small_body_unchanged(monkeypatch):
    monkeypatch.setattr(egress_guard.socket, "getaddrinfo", _resolver)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content="<p>hello</p>".encode(),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        status, ctype, text = await website_crawler._fetch(
            client, "https://public.example/small"
        )

    assert status == 200
    assert "text/html" in ctype
    assert text == "<p>hello</p>"


@pytest.mark.asyncio
async def test_crawler_fetch_cap_applies_after_decompression(monkeypatch):
    """A small gzip body expanding past the cap is still truncated."""
    monkeypatch.setattr(egress_guard.socket, "getaddrinfo", _resolver)
    compressed = gzip.compress(b"y" * (MAX_BYTES * 2))
    assert len(compressed) < MAX_BYTES

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={
                "content-type": "text/html",
                "content-encoding": "gzip",
            },
            content=compressed,
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        status, _ctype, text = await website_crawler._fetch(
            client, "https://public.example/gzip"
        )

    assert status == 200
    assert len(text) == MAX_BYTES


@pytest.mark.asyncio
async def test_webhook_delivery_does_not_buffer_oversize_response(monkeypatch):
    monkeypatch.setattr(egress_guard.socket, "getaddrinfo", _resolver)
    body = _CountingBody(chunks=32)  # 2 MiB receiver response

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body)

    _mock_client_factory(monkeypatch, handler, webhook_service)
    endpoint = SimpleNamespace(url="https://hooks.public.example/in", secret="whsec_x")

    ok, status, error = await webhook_service._deliver_once(
        endpoint, b"{}", "test.event", delivery_id="d-bounds"
    )

    assert (ok, status, error) == (True, 200, None)
    # Only the status is used; the body must not be read to the end.
    assert body.served <= 4 * _CHUNK


@pytest.mark.asyncio
async def test_workflow_webhook_does_not_buffer_oversize_response(monkeypatch):
    monkeypatch.setattr(egress_guard.socket, "getaddrinfo", _resolver)
    body = _CountingBody(chunks=32)  # 2 MiB receiver response

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body)

    real_client = httpx.AsyncClient

    def factory(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)

    result = await _step_webhook(
        {"url": "https://hooks.public.example/in", "payload": {"a": 1}}, {}
    )

    assert result == {"status_code": 200, "ok": True, "text": "HTTP 200"}
    assert body.served <= 4 * _CHUNK
