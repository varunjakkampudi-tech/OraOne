"""Unit coverage for modules split out of the widget/chat god-files."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.chat.messages import _sse, _text_chunks
from app.api.chat.routes import router as chat_router
from app.api.widgets.public import public_router
from app.api.widgets.public_guards import _hash_session_token, _sanitize_context


def test_sanitize_context_keeps_only_allowlisted_keys() -> None:
    cleaned = _sanitize_context({"name": "Asha", "evil": "x", "email": "a@b.in"})
    assert cleaned == {"name": "Asha", "email": "a@b.in"}


def test_session_token_hash_is_stable_and_not_plaintext() -> None:
    digest = _hash_session_token("visitor-token")
    assert digest == _hash_session_token("visitor-token")
    assert "visitor-token" not in digest
    assert len(digest) == 64


def test_text_chunks_and_sse_framing() -> None:
    assert _text_chunks("aa bb cc", 5) == ["aa bb ", "cc"]
    assert _text_chunks("", 2) == []
    frame = _sse("token", {"text": "hi"})
    assert frame.startswith("event: token\n")
    assert '"text": "hi"' in frame


def test_split_routers_keep_original_paths() -> None:
    app = FastAPI()
    app.include_router(public_router)
    app.include_router(chat_router)
    paths = set(TestClient(app).get("/openapi.json").json()["paths"])
    assert {"/api/widget/config", "/api/widget/chat", "/api/widget/lead"} <= paths
    assert {
        "/api/conversations",
        "/api/conversations/{conversation_id}/stream",
    } <= paths
    assert not any("api/widget/api" in p for p in paths)
