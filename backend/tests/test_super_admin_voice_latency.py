"""Per-turn voice latency in the Super Admin console (Monitoring page).

The query runs for real against in-memory SQLite copies of the
conversation/message tables. Only voice agent turns are returned,
latency comes from recorded message metadata (never estimated, never
transcript text), an empty store is an honest empty result, and an
unreadable store is a 503 rather than a false empty state.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN202
    return "JSON"


from app.api.super_admin.voice_latency import get_voice_latency
from app.database.models.conversation import (
    Conversation,
    ConversationChannel,
    ConversationStatus,
)
from app.database.models.message import Message, MessageSender
from app.services.platform_admin.voice_latency import (
    VoiceLatencyUnavailable,
    summarise_latencies,
    voice_turn_latency,
)

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)
ORG_ID = uuid.uuid4()
AGENT_ID = uuid.uuid4()
SECRET_TEXT = "caller-transcript-must-not-leak"


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        for model in (Conversation, Message):
            model.__table__.create(engine)
        self._session = Session(engine)
        self._session.add_all(rows)
        self._session.commit()
        self.info: dict = {}

    async def execute(self, stmt):
        return self._session.execute(stmt)


class _UnreadableSession:
    info: dict = {}

    async def execute(self, stmt):
        raise RuntimeError("store unavailable")


def _conversation(channel=ConversationChannel.voice) -> Conversation:
    return Conversation(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        agent_id=AGENT_ID,
        channel=channel,
        status=ConversationStatus.active,
        customer_phone="+910000000000",
        started_at=NOW - timedelta(hours=1),
        extra={},
        tags=[],
        created_at=NOW - timedelta(hours=1),
        updated_at=NOW - timedelta(hours=1),
    )


def _message(conversation, *, minutes_ago, sender=MessageSender.agent, metadata=None):
    return Message(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        sender=sender,
        message=SECRET_TEXT,
        metadata_=metadata or {},
        created_at=NOW - timedelta(minutes=minutes_ago),
        updated_at=NOW - timedelta(minutes=minutes_ago),
    )


def test_summarise_latencies_percentiles_and_empty():
    assert summarise_latencies([]) == {
        "turns_with_latency": 0,
        "avg_latency_ms": None,
        "p50_latency_ms": None,
        "p95_latency_ms": None,
        "max_latency_ms": None,
    }
    summary = summarise_latencies([3000, 1000, 2000, 4000])
    assert summary["turns_with_latency"] == 4
    assert summary["avg_latency_ms"] == 2500.0
    assert summary["p50_latency_ms"] == 2000
    assert summary["p95_latency_ms"] == 4000
    assert summary["max_latency_ms"] == 4000


async def test_voice_turn_latency_returns_recorded_turns_only():
    voice = _conversation()
    chat = _conversation(ConversationChannel.chat)
    rows = [
        voice,
        chat,
        _message(
            voice,
            minutes_ago=30,
            metadata={"latency_ms": 1200, "model": "model-a", "generated": True},
        ),
        _message(
            voice,
            minutes_ago=20,
            metadata={"latency_ms": 2400, "model": "model-a", "generated": True},
        ),
        # Recorded before latency existed: listed, no value, excluded.
        _message(voice, minutes_ago=10, metadata={"model": "model-a"}),
        # Not voice / not the agent: never returned.
        _message(chat, minutes_ago=5, metadata={"latency_ms": 10}),
        _message(
            voice,
            minutes_ago=1,
            sender=MessageSender.customer,
            metadata={"latency_ms": 10},
        ),
    ]
    result = await voice_turn_latency(_SqliteBackedSession(rows), now=NOW)

    assert result["generated_at"] == NOW.isoformat()
    assert result["turns_returned"] == 3
    # Newest first.
    assert [t["latency_ms"] for t in result["turns"]] == [None, 2400, 1200]
    assert result["summary"]["turns_with_latency"] == 2
    assert result["summary"]["avg_latency_ms"] == 1800.0
    assert result["summary"]["max_latency_ms"] == 2400
    turn = result["turns"][1]
    assert turn["organization_id"] == str(ORG_ID)
    assert turn["model"] == "model-a"
    assert turn["generated"] is True
    assert turn["reply_chars"] == len(SECRET_TEXT)
    # Transcript text and caller identity never leave the server.
    assert SECRET_TEXT not in str(result)
    assert "customer_phone" not in str(result)


async def test_voice_turn_latency_empty_store_is_honest_empty():
    result = await voice_turn_latency(_SqliteBackedSession(), now=NOW)
    assert result["turns_returned"] == 0
    assert result["turns"] == []
    assert result["summary"]["avg_latency_ms"] is None
    assert result["summary"]["turns_with_latency"] == 0


async def test_voice_turn_latency_unreadable_store_raises():
    with pytest.raises(VoiceLatencyUnavailable):
        await voice_turn_latency(_UnreadableSession(), now=NOW)


async def test_endpoint_503_on_unreadable_store(monkeypatch):
    from app.api.super_admin import voice_latency as endpoint

    monkeypatch.setattr(endpoint, "_audit", lambda *a, **k: None)
    admin = SimpleNamespace(user_id=uuid.uuid4())
    with pytest.raises(HTTPException) as excinfo:
        await get_voice_latency(limit=50, admin=admin, db=_UnreadableSession())
    assert excinfo.value.status_code == 503
