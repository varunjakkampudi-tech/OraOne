"""Direct unit coverage for the split chat conversation endpoints."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.chat import conversations as conv_api
from app.database.models.message import MessageSender
from app.middleware.org_context import OrgContext
from app.schemas.chat import (
    ConversationAssign,
    ConversationCreate,
    ConversationPatch,
    ConversationRename,
)

CTX = OrgContext(
    user_id=uuid.uuid4(),
    auth_subject="user-1",
    organization_id=uuid.uuid4(),
    membership_role="owner",
)


class FakeSession:
    def __init__(self, scalar_result=None, rows=None):
        self.added = []
        self.scalar_result = scalar_result
        self.rows = rows or []
        self.commits = 0

    def add(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        self.added.append(row)

    async def commit(self):
        self.commits += 1

    async def refresh(self, row):
        return None

    async def scalar(self, _stmt):
        return self.scalar_result

    async def scalars(self, _stmt):
        rows = self.rows
        return SimpleNamespace(all=lambda: rows)


def _conv(**over):
    base = dict(
        id=uuid.uuid4(),
        organization_id=CTX.organization_id,
        agent_id=uuid.uuid4(),
        user_id=CTX.user_id,
        title="Old",
        is_pinned=False,
        is_archived=False,
        is_favorite=False,
        folder_id=None,
        tags=None,
        status=None,
        deleted_at=None,
        assigned_to=None,
        share_token_hash=None,
        is_shared=False,
    )
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(conv_api, "_audit", lambda *a, **k: None)


def _load(monkeypatch, conv):
    async def fake_load(_session, _ctx, _cid):
        return conv

    monkeypatch.setattr(conv_api, "_load_thread", fake_load)


@pytest.mark.asyncio
async def test_create_conversation_and_missing_agent(monkeypatch):
    class Runtime:
        def __init__(self, *_a):
            pass

        async def load_agent(self, _agent_id):
            return SimpleNamespace(id=uuid.uuid4())

    monkeypatch.setattr(conv_api, "AgentRuntime", Runtime)
    session = FakeSession()
    conv = await conv_api.create_conversation(
        ConversationCreate(agent_id=uuid.uuid4(), title="Hi"), ctx=CTX, session=session
    )
    assert conv.title == "Hi"
    assert session.commits == 1

    class NoRuntime(Runtime):
        async def load_agent(self, _agent_id):
            return None

    monkeypatch.setattr(conv_api, "AgentRuntime", NoRuntime)
    with pytest.raises(HTTPException) as exc:
        await conv_api.create_conversation(
            ConversationCreate(agent_id=uuid.uuid4()), ctx=CTX, session=FakeSession()
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_list_conversations_all_filters_and_sorts():
    rows = [_conv(), _conv()]
    for sort in ("recent", "created", "title"):
        result = await conv_api.list_conversations(
            agent_id=uuid.uuid4(),
            folder_id=uuid.uuid4(),
            q="hello",
            archived=False,
            favorite=True,
            pinned=False,
            sort=sort,
            limit=10,
            offset=0,
            ctx=CTX,
            session=FakeSession(rows=rows),
        )
        assert result == rows


@pytest.mark.asyncio
async def test_get_rename_delete_and_not_found(monkeypatch):
    conv = _conv()
    _load(monkeypatch, conv)
    assert (
        await conv_api.get_conversation(conv.id, ctx=CTX, session=FakeSession()) is conv
    )
    renamed = await conv_api.rename_conversation(
        conv.id, ConversationRename(title="New"), ctx=CTX, session=FakeSession()
    )
    assert renamed.title == "New"
    resp = await conv_api.delete_conversation(conv.id, ctx=CTX, session=FakeSession())
    assert resp.status_code == 204
    assert conv.deleted_at is not None

    _load(monkeypatch, None)
    for call in (
        lambda: conv_api.get_conversation(uuid.uuid4(), ctx=CTX, session=FakeSession()),
        lambda: conv_api.rename_conversation(
            uuid.uuid4(), ConversationRename(title="x"), ctx=CTX, session=FakeSession()
        ),
        lambda: conv_api.delete_conversation(
            uuid.uuid4(), ctx=CTX, session=FakeSession()
        ),
    ):
        with pytest.raises(HTTPException):
            await call()


@pytest.mark.asyncio
async def test_patch_conversation_flags_folder_and_status(monkeypatch):
    conv = _conv()
    _load(monkeypatch, conv)
    folder_id = uuid.uuid4()
    patched = await conv_api.patch_conversation(
        conv.id,
        ConversationPatch(
            title="T",
            is_pinned=True,
            is_archived=True,
            is_favorite=True,
            folder_id=folder_id,
            tags=["a"],
        ),
        ctx=CTX,
        session=FakeSession(scalar_result=SimpleNamespace(id=folder_id)),
    )
    assert patched.is_pinned and patched.folder_id == folder_id

    cleared = await conv_api.patch_conversation(
        conv.id,
        ConversationPatch(clear_folder=True),
        ctx=CTX,
        session=FakeSession(),
    )
    assert cleared.folder_id is None

    with pytest.raises(HTTPException):
        await conv_api.patch_conversation(
            conv.id,
            ConversationPatch(folder_id=uuid.uuid4()),
            ctx=CTX,
            session=FakeSession(scalar_result=None),
        )


@pytest.mark.asyncio
async def test_assign_and_unassign(monkeypatch):
    conv = _conv()
    _load(monkeypatch, conv)
    member_id = uuid.uuid4()
    assigned = await conv_api.assign_conversation(
        conv.id,
        ConversationAssign(user_id=member_id),
        ctx=CTX,
        session=FakeSession(scalar_result=SimpleNamespace(user_id=member_id)),
    )
    assert assigned.assigned_to == member_id
    unassigned = await conv_api.assign_conversation(
        conv.id, ConversationAssign(user_id=None), ctx=CTX, session=FakeSession()
    )
    assert unassigned.assigned_to is None
    with pytest.raises(HTTPException):
        await conv_api.assign_conversation(
            conv.id,
            ConversationAssign(user_id=uuid.uuid4()),
            ctx=CTX,
            session=FakeSession(scalar_result=None),
        )


@pytest.mark.asyncio
async def test_export_and_share_toggle(monkeypatch):
    conv = _conv(title="Chat")
    _load(monkeypatch, conv)
    msg = SimpleNamespace(
        sender=MessageSender.customer,
        message="hello",
        created_at=None,
    )
    for fmt in ("json", "text", "markdown"):
        resp = await conv_api.export_conversation(
            conv.id, format=fmt, ctx=CTX, session=FakeSession(rows=[msg])
        )
        assert resp.status_code == 200

    shared = await conv_api.enable_share(conv.id, ctx=CTX, session=FakeSession())
    assert shared.is_shared is True
    assert shared.share_url and shared.share_url.startswith("/share/")
    unshared = await conv_api.disable_share(conv.id, ctx=CTX, session=FakeSession())
    assert unshared.is_shared is False


# ── messages module ──────────────────────────────────────────────────────

from datetime import datetime, timezone  # noqa: E402

from app.api.chat import messages as msg_api  # noqa: E402
from app.schemas.chat import MessageSend  # noqa: E402


class MsgSession(FakeSession):
    def __init__(self, scalar_results=None, rows=None):
        super().__init__(rows=rows)
        self.scalar_results = list(scalar_results or [])
        self.deleted = []

    async def scalar(self, _stmt):
        return self.scalar_results.pop(0) if self.scalar_results else None

    async def refresh(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        if getattr(row, "created_at", None) is None:
            row.created_at = datetime.now(timezone.utc)

    async def delete(self, row):
        self.deleted.append(row)

    async def flush(self):
        for row in self.added:
            if getattr(row, "id", None) is None:
                row.id = uuid.uuid4()
            if getattr(row, "created_at", None) is None:
                row.created_at = datetime.now(timezone.utc)


def _msg(sender=MessageSender.customer, text="hi"):
    return SimpleNamespace(
        id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        sender=sender,
        message=text,
        token_count=1,
        metadata_={},
        created_at=datetime.now(timezone.utc),
    )


class FakeRuntime:
    provider = SimpleNamespace(name="test")

    def __init__(self, *_a):
        pass

    async def load_agent(self, _agent_id):
        return SimpleNamespace(id=uuid.uuid4())

    async def build_payload(self, *_a, **_k):
        return ([SimpleNamespace(content="hi")], [])

    async def generate_reply(self, *_a, **_k):
        return SimpleNamespace(
            content="Answer",
            model="m",
            finish_reason="stop",
            usage=SimpleNamespace(
                total_tokens=3,
                as_dict=lambda: {"total_tokens": 3},
            ),
        )

    async def generate_title(self, _content):
        return "Title"

    async def stream_reply(self, *_a, **_k):
        yield "Streamed "
        yield "answer"


@pytest.fixture
def msg_patch(monkeypatch):
    monkeypatch.setattr(msg_api, "_audit", lambda *a, **k: None)
    monkeypatch.setattr(msg_api, "AgentRuntime", FakeRuntime)
    conv = _conv()

    async def fake_load(_s, _c, _cid):
        return conv

    monkeypatch.setattr(msg_api, "_load_thread", fake_load)
    return conv


@pytest.mark.asyncio
async def test_suggested_questions_fallback_and_ai(msg_patch, monkeypatch):
    conv = msg_patch
    result = await msg_api.suggested_questions(
        conv.id, ctx=CTX, session=MsgSession(scalar_results=[None])
    )
    assert len(result.questions) == 3
    last = _msg(MessageSender.agent, "summary")
    result = await msg_api.suggested_questions(
        conv.id, ctx=CTX, session=MsgSession(scalar_results=[last])
    )
    assert result.questions == ["Answer"]


@pytest.mark.asyncio
async def test_list_and_send_message(msg_patch):
    conv = msg_patch
    rows = [_msg(), _msg(MessageSender.agent, "yo")]
    listed = await msg_api.list_messages(
        conv.id, limit=10, offset=0, ctx=CTX, session=MsgSession(rows=rows)
    )
    assert [m.content for m in listed] == ["hi", "yo"]
    sent = await msg_api.send_message(
        conv.id,
        MessageSend(content="hello"),
        ctx=CTX,
        session=MsgSession(scalar_results=[0]),
    )
    assert sent.assistant_message.content == "Answer"
    assert sent.title == "Title"


@pytest.mark.asyncio
async def test_regenerate_last(msg_patch):
    conv = msg_patch
    last_user = _msg()
    session = MsgSession(scalar_results=[last_user], rows=[_msg(MessageSender.agent)])
    result = await msg_api.regenerate_last(conv.id, ctx=CTX, session=session)
    assert result.assistant_message.content == "Answer"
    assert len(session.deleted) == 1
    with pytest.raises(HTTPException):
        await msg_api.regenerate_last(
            conv.id, ctx=CTX, session=MsgSession(scalar_results=[None])
        )


@pytest.mark.asyncio
async def test_stream_message_events(msg_patch):
    conv = msg_patch
    resp = await msg_api.stream_message(
        conv.id,
        MessageSend(content="hello"),
        ctx=CTX,
        session=MsgSession(scalar_results=[0]),
    )
    body = ""
    async for chunk in resp.body_iterator:
        body += chunk if isinstance(chunk, str) else chunk.decode()
    assert "event: start" in body
    assert "event: token" in body
    assert "event: done" in body


@pytest.mark.asyncio
async def test_messages_not_found(monkeypatch):
    async def no_load(_s, _c, _cid):
        return None

    monkeypatch.setattr(msg_api, "_load_thread", no_load)
    for call in (
        lambda: msg_api.list_messages(uuid.uuid4(), ctx=CTX, session=MsgSession()),
        lambda: msg_api.send_message(
            uuid.uuid4(), MessageSend(content="x"), ctx=CTX, session=MsgSession()
        ),
        lambda: msg_api.stream_message(
            uuid.uuid4(), MessageSend(content="x"), ctx=CTX, session=MsgSession()
        ),
        lambda: msg_api.suggested_questions(
            uuid.uuid4(), ctx=CTX, session=MsgSession()
        ),
    ):
        with pytest.raises(HTTPException):
            await call()
