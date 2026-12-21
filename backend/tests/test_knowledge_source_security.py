"""Regression tests for public website ingestion safety."""

import pytest
from fastapi import HTTPException

from app.api.knowledge import sources
from app.services.egress_guard import PinnedTarget, UnsafeDestinationError


def test_guard_public_url_rejects_loopback_and_non_http_urls():
    with pytest.raises(HTTPException) as loopback:
        sources._guard_public_url("http://127.0.0.1:8000/internal")
    assert loopback.value.status_code == 422

    with pytest.raises(HTTPException) as scheme:
        sources._guard_public_url("file:///etc/passwd")
    assert scheme.value.status_code == 422


class _Response:
    def __init__(self, status_code, *, headers=None, body=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("upstream failure")

    async def aiter_bytes(self):
        yield self._body


class _Client:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requested = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    def stream(self, method, url, headers=None, extensions=None):
        self.requested.append((method, url, headers, extensions))
        return next(self.responses)


def _pin_public(url):
    """Pin public.example to a fixed public IP; refuse anything else."""
    if "public.example" not in url:
        raise UnsafeDestinationError("non_public", "private destination")
    return PinnedTarget(
        url=url.replace("public.example", "93.184.216.34"),
        address="93.184.216.34",
        host_header="public.example",
        sni_hostname="public.example",
    )


@pytest.mark.asyncio
async def test_fetch_public_page_revalidates_redirect_target(monkeypatch):
    start = "https://public.example/page"
    client = _Client(
        [
            _Response(302, headers={"location": "http://127.0.0.1:8000/admin"}),
        ]
    )

    monkeypatch.setattr(sources, "validate_url", lambda value, **_kw: value)
    monkeypatch.setattr(sources, "resolve_public_target", _pin_public)
    monkeypatch.setattr(sources.httpx, "AsyncClient", lambda **_kwargs: client)

    with pytest.raises(HTTPException) as exc:
        await sources._fetch_public_page(start)

    assert exc.value.status_code == 422
    # Only the first (pinned) request was made; the private redirect
    # target was refused before any connection to it.
    assert len(client.requested) == 1
    method, url, headers, extensions = client.requested[0]
    assert method == "GET"
    # Connected to the validated IP literal, not the hostname, so DNS
    # cannot be rebound between validation and connection.
    assert url == "https://93.184.216.34/page"
    assert headers["Host"] == "public.example"
    assert extensions == {"sni_hostname": "public.example"}


@pytest.mark.asyncio
async def test_fetch_public_page_refuses_private_initial_host(monkeypatch):
    client = _Client([])
    monkeypatch.setattr(sources, "validate_url", lambda value, **_kw: value)
    monkeypatch.setattr(sources, "resolve_public_target", _pin_public)
    monkeypatch.setattr(sources.httpx, "AsyncClient", lambda **_kwargs: client)

    with pytest.raises(HTTPException) as exc:
        await sources._fetch_public_page("http://169.254.169.254/latest/meta-data/")

    assert exc.value.status_code == 422
    assert client.requested == []


@pytest.mark.asyncio
async def test_fetch_public_page_enforces_response_size_cap(monkeypatch):
    start = "https://public.example/large"
    client = _Client(
        [
            _Response(
                200,
                headers={"content-length": str(sources._MAX_FETCH_BYTES + 1)},
                body=b"x",
            ),
        ]
    )
    monkeypatch.setattr(sources, "validate_url", lambda value, **_kw: value)
    monkeypatch.setattr(sources, "resolve_public_target", _pin_public)
    monkeypatch.setattr(sources.httpx, "AsyncClient", lambda **_kwargs: client)

    with pytest.raises(HTTPException) as exc:
        await sources._fetch_public_page(start)

    assert exc.value.status_code == 413
