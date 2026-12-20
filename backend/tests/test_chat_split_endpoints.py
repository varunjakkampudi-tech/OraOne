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
