"""Upload validation: pre-parse size caps on every upload route, image magic bytes.

All fixtures are fake/inert byte strings; no database, network or real storage.
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.api.branding import routes as branding
from app.middleware.upload_size_limit import (
    DEFAULT_UPLOAD_LIMITS,
    UploadSizeLimitMiddleware,
)
from app.services import lead_import_service

MB = 1024 * 1024

# Every POST route that accepts an UploadFile, with its in-route file cap.
# The middleware cap must cover the file plus multipart overhead, and stay
# close enough that an oversized body is refused before it is parsed/spooled.
UPLOAD_ROUTES = {
    "/api/documents/upload": 25 * MB,
    "/api/branding/logo": 2 * MB,
    "/api/branding/icon": 2 * MB,
    "/api/leads/import/preview": lead_import_service.MAX_FILE_BYTES,
    "/api/leads/import/commit": lead_import_service.MAX_FILE_BYTES,
}


def _run_middleware(path: str, headers: list[tuple[bytes, bytes]]):
    called: list[str] = []
    sent: list[dict] = []

    async def inner_app(scope, receive, send):
        called.append(scope["path"])

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": path, "headers": headers}
    asyncio.run(UploadSizeLimitMiddleware(inner_app)(scope, receive, send))
    status = sent[0]["status"] if sent else None
    return called, status


@pytest.mark.parametrize("path,file_cap", sorted(UPLOAD_ROUTES.items()))
def test_every_upload_route_has_a_pre_parse_size_cap(path, file_cap):
    limit = DEFAULT_UPLOAD_LIMITS.get(path)
    assert limit is not None, f"{path} has no declared-length cap"
    # Covers a max-size file plus multipart overhead, without opening a
    # much larger spooling window than the route itself allows.
    assert file_cap < limit <= file_cap + MB


@pytest.mark.parametrize("path", sorted(UPLOAD_ROUTES))
def test_declared_oversize_is_rejected_before_the_app_runs(path):
    limit = DEFAULT_UPLOAD_LIMITS[path]
    called, status = _run_middleware(
        path, [(b"content-length", str(limit + 1).encode())]
    )
    assert called == []
    assert status == 413


@pytest.mark.parametrize("path", sorted(UPLOAD_ROUTES))
def test_declared_at_cap_and_undeclared_requests_reach_the_app(path):
    limit = DEFAULT_UPLOAD_LIMITS[path]
    called, _ = _run_middleware(path, [(b"content-length", str(limit).encode())])
    assert called == [path]
    # Chunked/undeclared bodies are bounded by the in-route capped read.
    called, _ = _run_middleware(path, [])
    assert called == [path]


@pytest.mark.parametrize(
    "headers",
    [
        [(b"content-length", b"not-a-number")],
        [(b"content-length", b"-1")],
        # A small first header must not mask a huge second one.
        [(b"content-length", b"10"), (b"content-length", b"999999999")],
        [(b"content-length", b"999999999"), (b"content-length", b"10")],
    ],
)
def test_malformed_or_conflicting_content_length_fails_closed(headers):
    called, status = _run_middleware("/api/leads/import/preview", headers)
    assert called == []
    assert status in (400, 413)


# ─────────────────────── branding image content ───────────────────────

# Fake minimal signatures: header bytes only, not decodable images.
FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
FAKE_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
FAKE_GIF = b"GIF89a" + b"\x00" * 32
FAKE_WEBP = b"RIFF" + b"\x20\x00\x00\x00" + b"WEBP" + b"\x00" * 16
FAKE_HTML = b"<html><script>alert(1)</script></html>"


class _FakeUpload:
    def __init__(self, body: bytes, content_type: str):
        self._body = body
        self.content_type = content_type
        self.filename = "fake-upload"

    async def read(self, size: int = -1) -> bytes:
        chunk, self._body = self._body[:size], self._body[size:]
        return chunk


@pytest.fixture
def stored(monkeypatch):
    items: list[dict] = []
    monkeypatch.setattr(branding.storage, "put_object", lambda **kw: items.append(kw))
    monkeypatch.setattr(branding.branding_service, "set_branding_asset", AsyncMock())
    monkeypatch.setattr(
        branding.branding_service,
        "branding_view",
        AsyncMock(
            return_value={
                "plan_code": "fake-plan",
                "white_label_enabled": False,
                "primary_color": "#000000",
                "accent_color": "#ffffff",
                "hide_powered_by": False,
            }
        ),
    )
    monkeypatch.setattr(branding, "audit", lambda *a, **kw: None)
    return items


def _upload(body: bytes, content_type: str):
    ctx = SimpleNamespace(organization_id=uuid.uuid4(), user_id=uuid.uuid4())
    return asyncio.run(
        branding._upload_brand_asset(
            field="logo",
            file=_FakeUpload(body, content_type),
            ctx=ctx,
            session=object(),
        )
    )


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        (FAKE_PNG, "image/png"),
        (FAKE_JPEG, "image/jpeg"),
        (FAKE_GIF, "image/gif"),
        (FAKE_WEBP, "image/webp"),
    ],
)
def test_brand_asset_with_matching_image_signature_is_stored(
    stored, body, content_type
):
    _upload(body, content_type)
    assert len(stored) == 1


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        # Declared type alone must not be trusted: these bytes are not the
        # raster image the content type claims, yet would be stored and
        # served back from the API origin under an image extension.
        (FAKE_HTML, "image/png"),
        (FAKE_HTML, "image/jpeg"),
        (FAKE_PNG, "image/jpeg"),
        (FAKE_JPEG, "image/png"),
        (b"RIFF" + b"\x20\x00\x00\x00" + b"WAVE" + b"\x00" * 16, "image/webp"),
        (b"\x89PNG", "image/png"),  # truncated signature
    ],
)
def test_brand_asset_with_mismatched_content_is_refused_before_storage(
    stored, body, content_type
):
    with pytest.raises(HTTPException) as exc:
        _upload(body, content_type)
    assert exc.value.status_code == 415
    assert stored == []
