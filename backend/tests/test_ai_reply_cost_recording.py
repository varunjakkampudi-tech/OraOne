"""Every AI reply path records cost_usd or an explicit cost_status marker.

Paths covered: workspace chat send/regenerate/stream, public widget chat,
omnichannel inbound, public API chat, manual v2 message insert, human
inbox reply marker, the shared cost helper, the RAG result builder, and
the Super Admin console coverage math.

No database, no network, no real model: collaborators are stubbed and the
persisted Message rows are inspected.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Optional

import pytest

from app.api.chat import messages as msg_api
from app.api.public_api import chat as public_chat_api
from app.api.public_api import helpers as public_helpers
from app.api.v2 import routes as v2_api
from app.api.widgets import public_chat as widget_chat
from app.core.model_catalogue import cost_for, cost_metadata, cost_metadata_from_result
from app.database.models.agent import AgentStatus
from app.database.models.message import MessageSender
from app.middleware.org_context import OrgContext
from app.schemas.chat import MessageSend
from app.schemas.v2 import MessageIn
from app.services import lead_service, omnichannel_service, rag_answer
from app.services import visitor_service, widget_service, workflow_triggers
from app.services.platform_admin import console as console_mod

MODEL = "google/gemini-2.5-flash"
CTX = OrgContext(
    user_id=uuid.uuid4(),
    auth_subject="user-1",
    organization_id=uuid.uuid4(),
    membership_role="owner",
)


# ───────────────────────── shared helper ─────────────────────────


def test_cost_metadata_recorded_from_provider_usage():
    fields = cost_metadata(MODEL, 1000, 500)
    assert fields == {"cost_usd": cost_for(MODEL, 1000, 500), "cost_status": "recorded"}
    assert fields["cost_usd"] > 0


def test_cost_metadata_estimated_is_labelled():
    fields = cost_metadata(MODEL, 100, 50, estimated=True)
    assert fields["cost_status"] == "estimated"
    assert fields["cost_usd"] == cost_for(MODEL, 100, 50)


def test_cost_metadata_no_model_call_is_explicit_zero():
    assert cost_metadata(None, 0, 0, model_called=False) == {
        "cost_usd": 0.0,
        "cost_status": "no_model_call",
    }


def test_cost_metadata_usage_unavailable_invents_nothing():
    fields = cost_metadata(MODEL, 0, 0, model_called=True)
    assert fields == {"cost_status": "usage_unavailable"}
    assert "cost_usd" not in fields


def test_cost_metadata_from_result_prefers_stored_fields():
    result = {"cost_usd": 0.00123456, "cost_status": "recorded", "generated": True}
    assert cost_metadata_from_result(result) == {
        "cost_status": "recorded",
        "cost_usd": 0.001235,
    }
    unavailable = {"cost_usd": None, "cost_status": "usage_unavailable"}
    assert cost_metadata_from_result(unavailable) == {
        "cost_status": "usage_unavailable"
    }


def test_cost_metadata_from_result_recomputes_legacy_shape():
    generated = {
        "generated": True,
        "model": MODEL,
        "prompt_tokens": 200,
        "completion_tokens": 100,
    }
    assert cost_metadata_from_result(generated)["cost_usd"] == cost_for(MODEL, 200, 100)
    fallback = {
        "generated": False,
        "model": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
    }
    assert cost_metadata_from_result(fallback) == {
        "cost_usd": 0.0,
        "cost_status": "no_model_call",
    }


def test_rag_result_carries_cost_fields():
    usage = SimpleNamespace(prompt_tokens=300, completion_tokens=100, total_tokens=400)
    result = rag_answer._result(
        "Answer", scope=None, generated=True, model=MODEL, usage=usage
    )
    assert result["cost_status"] == "recorded"
    assert result["cost_usd"] == cost_for(MODEL, 300, 100)

    greeting = rag_answer._result("Hi!", scope=None)
    assert greeting["cost_status"] == "no_model_call"
    assert greeting["cost_usd"] == 0.0

    # Model answered but reported no usage: marker, no invented figure.
    silent = rag_answer._result("Answer", scope=None, generated=True, model=MODEL)
    assert silent["cost_status"] == "usage_unavailable"
    assert silent["cost_usd"] is None


# ───────────────────────── workspace chat ─────────────────────────


class _ChatSession:
    def __init__(self, scalar_results=None, rows=None):
        self.added: list[Any] = []
        self.scalar_results = list(scalar_results or [])
        self.rows = rows or []
        self.deleted: list[Any] = []

    def add(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        if getattr(row, "created_at", None) is None:
            row.created_at = datetime.now(timezone.utc)
        self.added.append(row)

    async def commit(self):
        return None

    async def flush(self):
        return None

    async def refresh(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        if getattr(row, "created_at", None) is None:
            row.created_at = datetime.now(timezone.utc)

    async def scalar(self, _stmt):
        return self.scalar_results.pop(0) if self.scalar_results else None

    async def scalars(self, _stmt):
        rows = self.rows
        return SimpleNamespace(all=lambda: rows)

    async def delete(self, row):
        self.deleted.append(row)

    def agent_messages(self):
        return [m for m in self.added if m.sender == MessageSender.agent]


class _Runtime:
    provider = SimpleNamespace(name="test")
    last_stream_model = MODEL

    def __init__(self, *_a):
        pass

    async def load_agent(self, _agent_id):
        return SimpleNamespace(id=uuid.uuid4(), model=MODEL)

    async def build_payload(self, *_a, **_k):
        return ([SimpleNamespace(content="hello there")], [])

    async def generate_reply(self, *_a, **_k):
        usage = SimpleNamespace(
            prompt_tokens=120,
            completion_tokens=30,
            total_tokens=150,
            as_dict=lambda: {
                "prompt_tokens": 120,
                "completion_tokens": 30,
                "total_tokens": 150,
            },
        )
        return SimpleNamespace(
            content="Answer", model=MODEL, finish_reason="stop", usage=usage
        )

    async def generate_title(self, _content):
        return "Title"

    async def stream_reply(self, *_a, **_k):
        yield "Streamed "
        yield "answer here"


@pytest.fixture
def chat_patch(monkeypatch):
    monkeypatch.setattr(msg_api, "_audit", lambda *a, **k: None)
    monkeypatch.setattr(msg_api, "AgentRuntime", _Runtime)
    conv = SimpleNamespace(
        id=uuid.uuid4(),
        agent_id=uuid.uuid4(),
        title="Old",
        last_message_at=None,
    )

    async def fake_load(_s, _c, _cid):
        return conv

    monkeypatch.setattr(msg_api, "_load_thread", fake_load)
    return conv


@pytest.mark.asyncio
async def test_chat_send_records_cost(chat_patch):
    session = _ChatSession(scalar_results=[0])
    await msg_api.send_message(
        chat_patch.id, MessageSend(content="hello"), ctx=CTX, session=session
    )
    [agent_msg] = session.agent_messages()
    assert agent_msg.metadata_["cost_status"] == "recorded"
    assert agent_msg.metadata_["cost_usd"] == cost_for(MODEL, 120, 30)


@pytest.mark.asyncio
async def test_chat_regenerate_records_cost(chat_patch):
    last_user = SimpleNamespace(
        id=uuid.uuid4(),
        conversation_id=chat_patch.id,
        token_count=1,
        metadata_={},
        message="hi",
        sender=MessageSender.customer,
        created_at=datetime.now(timezone.utc),
    )
    session = _ChatSession(scalar_results=[last_user], rows=[])
    await msg_api.regenerate_last(chat_patch.id, ctx=CTX, session=session)
    [agent_msg] = session.agent_messages()
    assert agent_msg.metadata_["cost_status"] == "recorded"
    assert agent_msg.metadata_["cost_usd"] == cost_for(MODEL, 120, 30)


@pytest.mark.asyncio
async def test_chat_stream_records_estimated_cost(chat_patch):
    session = _ChatSession(scalar_results=[0])
    resp = await msg_api.stream_message(
        chat_patch.id, MessageSend(content="hello"), ctx=CTX, session=session
    )
    async for _chunk in resp.body_iterator:
        pass
    [agent_msg] = session.agent_messages()
    assert agent_msg.metadata_["model"] == MODEL
    assert agent_msg.metadata_["cost_status"] == "estimated"
    usage = agent_msg.metadata_["usage"]
    assert agent_msg.metadata_["cost_usd"] == cost_for(
        MODEL, usage["prompt_tokens"], usage["completion_tokens"]
    )
    assert agent_msg.metadata_["cost_usd"] > 0


# ───────────────────────── omnichannel + widget ─────────────────────────


class _Session:
    def __init__(self, agent_row: Optional[SimpleNamespace] = None) -> None:
        self._agent_row = agent_row
        self.added: list[Any] = []

    def add(self, obj: Any) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        self.added.append(obj)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def scalar(self, _stmt: Any) -> Any:
        return self._agent_row

    def agent_messages(self) -> list[Any]:
        return [
            m for m in self.added if getattr(m, "sender", None) == MessageSender.agent
        ]


def _rag(**over) -> dict[str, Any]:
    base = {
        "answer": "We open at 9am.",
        "sources": [],
        "confidence": 0.9,
        "related_questions": [],
        "context_chunks": 1,
        "grounded": True,
        "generated": True,
        "model": MODEL,
        "prompt_tokens": 200,
        "completion_tokens": 40,
        "total_tokens": 240,
    }
    base.update(over)
    return base


def _patch_omnichannel(monkeypatch, rag):
    async def _claim(_s, _m):
        return True

    async def _thread(_s, _m, _p, _c):
        return SimpleNamespace(id=uuid.uuid4(), last_message_at=None)

    async def _answer(*_a, **_k):
        return rag

    async def _noop(*_a, **_k):
        return None

    async def _upsert(*_a, **_k):
        return SimpleNamespace()

    monkeypatch.setattr(omnichannel_service, "_claim_provider_message", _claim)
    monkeypatch.setattr(omnichannel_service, "_find_or_create_thread", _thread)
    monkeypatch.setattr(omnichannel_service, "answer_query", _answer)
    monkeypatch.setattr(visitor_service, "upsert_profile", _upsert)
    monkeypatch.setattr(visitor_service, "link_conversation", lambda *a, **k: None)
    monkeypatch.setattr(visitor_service, "build_memory_digest", lambda *a, **k: "")
    monkeypatch.setattr(visitor_service, "append_memory", lambda *a, **k: None)
    monkeypatch.setattr(workflow_triggers, "fire_message_received", _noop)


def _inbound():
    return omnichannel_service.InboundMessage(
        channel="whatsapp",
        organization_id=uuid.uuid4(),
        agent_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        text="When do you open?",
        phone="+14155550123",
        provider_message_id="whatsapp:wamid.cost",
    )


@pytest.mark.asyncio
async def test_omnichannel_reply_records_cost(monkeypatch):
    _patch_omnichannel(monkeypatch, _rag())
    session = _Session()
    await omnichannel_service.handle_inbound(session, _inbound())
    [agent_msg] = session.agent_messages()
    assert agent_msg.metadata_["cost_status"] == "recorded"
    assert agent_msg.metadata_["cost_usd"] == cost_for(MODEL, 200, 40)
    assert agent_msg.token_count == 240


@pytest.mark.asyncio
async def test_omnichannel_fallback_records_no_model_call(monkeypatch):
    _patch_omnichannel(
        monkeypatch,
        _rag(
            answer="I will pass that to the team.",
            generated=False,
            model=None,
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
        ),
    )
    session = _Session()
    await omnichannel_service.handle_inbound(session, _inbound())
    [agent_msg] = session.agent_messages()
    assert agent_msg.metadata_["cost_status"] == "no_model_call"
    assert agent_msg.metadata_["cost_usd"] == 0.0
    assert agent_msg.token_count is None


@pytest.mark.asyncio
async def test_widget_reply_records_cost(monkeypatch):
    widget = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        project_id=None,
        agent_id=uuid.uuid4(),
        knowledge_base_id=None,
    )
    ws = SimpleNamespace(
        id=uuid.uuid4(),
        visitor_id="visitor-1",
        conversation_id=uuid.uuid4(),
        user_context={},
        message_count=0,
        last_active_at=None,
    )
    session = _Session(
        agent_row=SimpleNamespace(status=AgentStatus.active, config=None, model=MODEL)
    )
    conversation = SimpleNamespace(id=ws.conversation_id, last_message_at=None)

    async def _resolve(_s, _w):
        return widget.agent_id

    async def _answer(*_a, **_k):
        return _rag()

    async def _noop(*_a, **_k):
        return None

    async def _upsert(*_a, **_k):
        return SimpleNamespace()

    async def _reserve(_s, _w):
        return True

    async def _get(_model, _id):
        return conversation

    session.get = _get  # type: ignore[method-assign]
    monkeypatch.setattr(widget_chat, "_effective_knowledge_base_ids", lambda *a: None)
    monkeypatch.setattr(widget_service, "resolve_agent_id", _resolve)
    monkeypatch.setattr(widget_service, "reserve_widget_daily_message", _reserve)
    monkeypatch.setattr(widget_service, "log_event", _noop)
    monkeypatch.setattr(widget_chat, "answer_query", _answer)
    monkeypatch.setattr(lead_service, "upsert_conversation_lead", _noop)
    monkeypatch.setattr(visitor_service, "upsert_profile", _upsert)
    monkeypatch.setattr(visitor_service, "link_conversation", lambda *a, **k: None)
    monkeypatch.setattr(visitor_service, "build_memory_digest", lambda *a, **k: "")
    monkeypatch.setattr(visitor_service, "append_memory", lambda *a, **k: None)

    out = await widget_chat._persist_and_answer(session, widget, ws, "When open?")
    assert out["answer"] == "We open at 9am."
    [agent_msg] = session.agent_messages()
    assert agent_msg.metadata_["cost_status"] == "recorded"
    assert agent_msg.metadata_["cost_usd"] == cost_for(MODEL, 200, 40)
    assert agent_msg.token_count == 240


# ───────────────────────── public API + v2 ─────────────────────────


class _PublicSession:
    def __init__(self, agent):
        self.agent = agent
        self.added: list[Any] = []

    def add(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        self.added.append(row)

    def add_all(self, rows):
        for row in rows:
            self.add(row)

    async def flush(self):
        return None

    async def commit(self):
        return None

    async def get(self, _model, _id):
        return self.agent


@pytest.mark.asyncio
async def test_public_api_chat_records_cost_and_status(monkeypatch):
    org_id, project_id = uuid.uuid4(), uuid.uuid4()
    agent = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        project_id=project_id,
        deleted_at=None,
    )

    async def _answer(*_a, **_k):
        return _rag(latency_ms=12)

    monkeypatch.setattr(public_chat_api, "answer_query", _answer)
    session = _PublicSession(agent)
    key = SimpleNamespace(
        organization_id=org_id,
        project_id=project_id,
        prefix="ora_live_ab",
        scopes=["chat:write"],
    )
    result = await public_chat_api.chat_v1(
        public_helpers.ChatRequest(message="When open?", agent_id=agent.id),
        key=key,
        session=session,
    )
    [agent_msg] = [
        m for m in session.added if getattr(m, "sender", None) == MessageSender.agent
    ]
    assert agent_msg.metadata_["cost_status"] == "recorded"
    assert agent_msg.metadata_["cost_usd"] == cost_for(MODEL, 200, 40)
    assert result["usage"]["cost_usd"] == cost_for(MODEL, 200, 40)
    assert result["usage"]["cost_status"] == "recorded"


@pytest.mark.asyncio
async def test_public_api_chat_usage_unavailable_is_not_zero(monkeypatch):
    org_id, project_id = uuid.uuid4(), uuid.uuid4()
    agent = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        project_id=project_id,
        deleted_at=None,
    )

    async def _answer(*_a, **_k):
        return _rag(prompt_tokens=0, completion_tokens=0, total_tokens=0, latency_ms=5)

    monkeypatch.setattr(public_chat_api, "answer_query", _answer)
    session = _PublicSession(agent)
    key = SimpleNamespace(
        organization_id=org_id,
        project_id=project_id,
        prefix="ora_live_ab",
        scopes=["chat:write"],
    )
    result = await public_chat_api.chat_v1(
        public_helpers.ChatRequest(message="When open?", agent_id=agent.id),
        key=key,
        session=session,
    )
    [agent_msg] = [
        m for m in session.added if getattr(m, "sender", None) == MessageSender.agent
    ]
    assert agent_msg.metadata_["cost_status"] == "usage_unavailable"
    assert "cost_usd" not in agent_msg.metadata_
    assert result["usage"]["cost_usd"] is None


@pytest.mark.asyncio
async def test_v2_manual_agent_message_gets_usage_unavailable_marker(monkeypatch):
    captured = {}

    class _Repo:
        def __init__(self, *_a):
            pass

        async def add_to_conversation(self, msg, conversation_id):
            msg.conversation_id = conversation_id
            msg.id = uuid.uuid4()
            msg.created_at = datetime.now(timezone.utc)
            captured["msg"] = msg

    monkeypatch.setattr(v2_api, "OrgScopedMessageRepository", _Repo)
    session = _ChatSession()
    out = await v2_api.create_message(
        uuid.uuid4(),
        MessageIn(sender="agent", message="Manual note"),
        ctx=CTX,
        session=session,
    )
    assert captured["msg"].metadata_["cost_status"] == "usage_unavailable"
    assert out.cost_usd is None


@pytest.mark.asyncio
async def test_v2_caller_supplied_cost_is_labelled(monkeypatch):
    captured = {}

    class _Repo:
        def __init__(self, *_a):
            pass

        async def add_to_conversation(self, msg, conversation_id):
            msg.conversation_id = conversation_id
            msg.id = uuid.uuid4()
            msg.created_at = datetime.now(timezone.utc)
            captured["msg"] = msg

    monkeypatch.setattr(v2_api, "OrgScopedMessageRepository", _Repo)
    await v2_api.create_message(
        uuid.uuid4(),
        MessageIn(sender="agent", message="Imported", metadata={"cost_usd": 0.5}),
        ctx=CTX,
        session=_ChatSession(),
    )
    assert captured["msg"].metadata_["cost_status"] == "caller_supplied"


# ───────────────────────── console coverage math ─────────────────────────


def test_cost_coverage_pct_math():
    assert console_mod.cost_coverage_pct(0, 0) is None
    assert console_mod.cost_coverage_pct(0, 10) == 0.0
    assert console_mod.cost_coverage_pct(10, 10) == 100.0
    assert console_mod.cost_coverage_pct(1, 3) == 33.3
    assert console_mod.cost_coverage_pct(2, 3) == 66.7


@pytest.mark.asyncio
async def test_console_full_coverage_note_is_not_a_floor():
    # tokens, messages, ai_replies, cost_rows, status_rows, stored sum
    values = iter([9000, 40, 20, 20, 20, 0.25])

    class _S:
        async def scalar(self, _stmt):
            return next(values)

    result = await console_mod._ai_usage(_S(), datetime.now(timezone.utc))
    assert result["cost_coverage_pct"] == 100.0
    assert result["messages_without_stored_cost"] == 0
    assert "Every AI reply" in result["cost_note"]
    # Auxiliary cost is recorded by purpose now; only windows from
    # before that recording remain a floor.
    assert "recorded separately by purpose" in result["cost_note"]
    assert "older windows remain a floor" in result["cost_note"]


@pytest.mark.asyncio
async def test_console_no_ai_replies_coverage_is_none_not_zero():
    values = iter([0, 3, 0, 0, 0])

    class _S:
        async def scalar(self, _stmt):
            return next(values)

    result = await console_mod._ai_usage(_S(), datetime.now(timezone.utc))
    assert result["ai_replies"] == 0
    assert result["cost_coverage_pct"] is None
    assert result["stored_cost_usd"] is None
