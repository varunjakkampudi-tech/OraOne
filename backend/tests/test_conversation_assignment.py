"""Conversation assignment (POST /conversations/{id}/assign).

The endpoint follows the owner-scoped conversation surface: only the thread
owner in the organization can assign, and the assignee must be an active
member of that organization (the escalation assignment rule). ``null``
unassigns. Database-backed tests skip when Postgres is not reachable.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import AsyncIterator

import pytest
import pytest_asyncio
from fastapi import HTTPException


def _postgres_reachable() -> bool:
    import asyncpg

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        return False
    dsn = url.replace("postgresql+asyncpg://", "postgresql://").replace(
        "postgresql+psycopg2://", "postgresql://"
    )

    async def _probe() -> bool:
        try:
            conn = await asyncio.wait_for(asyncpg.connect(dsn), timeout=3)
            await conn.close()
            return True
        except Exception:
            return False

    try:
        return asyncio.run(_probe())
    except RuntimeError:
        return False


_DB_REACHABLE = _postgres_reachable()
db_only = pytest.mark.skipif(
    not _DB_REACHABLE, reason="Postgres is not reachable from this host."
)


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator:
    from app.database import session as db_session_module
    from app.database.session import dispose_engine, init_engine

    await dispose_engine()
    init_engine()
    maker = db_session_module.AsyncSessionLocal
    assert maker is not None
    async with maker() as s:
        # Seed/assert as the service context: under the RLS cutover the
        # suite connects as non-owner oraone_app, and unstamped seeding
        # would violate the users policy. App sessions stamp themselves.
        from app.database.rls import stamp_service_context

        await stamp_service_context(s, reason="test_seed")
        yield s
        await s.rollback()
    await dispose_engine()


# ─────────────────────── unit (no database) ───────────────────────


def test_assigned_to_column_is_nullable_fk_with_set_null():
    from app.database.models.conversation import Conversation

    column = Conversation.__table__.c.assigned_to
    assert column.nullable is True
    (fk,) = column.foreign_keys
    assert fk.column.table.name == "users"
    assert fk.ondelete == "SET NULL"


def test_conversation_serializer_carries_assigned_to():
    from app.schemas.chat import ChatConversationOut

    assignee = uuid.uuid4()
    row = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        agent_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        assigned_to=assignee,
        channel="chat",
        title="Delivery question",
        status="active",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        last_message_at=None,
        is_pinned=False,
        is_archived=False,
        is_favorite=False,
        folder_id=None,
        tags=[],
        share_token=None,
        shared_at=None,
    )
    out = ChatConversationOut.model_validate(row)
    assert out.assigned_to == assignee
    assert out.channel == "chat"


def test_assign_migration_is_the_single_head():
    import ast
    import glob
    import os as _os

    versions = _os.path.join(
        _os.path.dirname(__file__), "..", "alembic", "versions", "*.py"
    )
    revisions: dict[str, str] = {}
    referenced: set[str] = set()
    for path in glob.glob(versions):
        tree = ast.parse(open(path).read())
        for node in tree.body:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if not isinstance(target, ast.Name):
                continue
            if target.id == "revision":
                revisions[ast.literal_eval(node.value)] = path
            elif target.id == "down_revision":
                value = ast.literal_eval(node.value)
                if value:
                    referenced.update([value] if isinstance(value, str) else value)
    heads = [rev for rev in revisions if rev not in referenced]
    assert heads == ["0096_operational_alert_paging"]


# ─────────────────────── database-backed ───────────────────────


async def _seed(session):
    from app.core.security import hash_password
    from app.database.models.agent import Agent, AgentStatus, AgentType
    from app.database.models.conversation import (
        Conversation,
        ConversationChannel,
        ConversationStatus,
    )
    from app.database.models.organization import Organization, OrgPlan
    from app.database.models.organization_member import (
        MemberRole,
        MemberStatus,
        OrganizationMember,
    )
    from app.database.models.user import User

    suffix = uuid.uuid4().hex[:8]

    def make_user(label: str) -> User:
        return User(
            auth_subject=f"sub-assign-{label}-{suffix}",
            email=f"assign-{label}-{suffix}@example.test",
            full_name=f"Assign {label}",
            password_hash=hash_password("not-used-in-this-test-13"),
            is_email_verified=True,
        )

    owner, teammate, inactive, outsider = (
        make_user("owner"),
        make_user("teammate"),
        make_user("inactive"),
        make_user("outsider"),
    )
    session.add_all([owner, teammate, inactive, outsider])
    await session.flush()
    org = Organization(
        name=f"Assign {suffix}",
        slug=f"assign-{suffix}",
        plan=OrgPlan.free,
        owner_user_id=owner.id,
    )
    session.add(org)
    await session.flush()
    session.add_all(
        [
            OrganizationMember(
                organization_id=org.id,
                user_id=owner.id,
                role=MemberRole.owner,
                status=MemberStatus.active,
            ),
            OrganizationMember(
                organization_id=org.id,
                user_id=teammate.id,
                role=MemberRole.member,
                status=MemberStatus.active,
            ),
            OrganizationMember(
                organization_id=org.id,
                user_id=inactive.id,
                role=MemberRole.member,
                status=MemberStatus.removed,
            ),
        ]
    )
    agent = Agent(
        organization_id=org.id,
        name="Support",
        type=AgentType.chat,
        status=AgentStatus.active,
        model="test/model",
    )
    session.add(agent)
    await session.flush()
    conversation = Conversation(
        organization_id=org.id,
        agent_id=agent.id,
        user_id=owner.id,
        channel=ConversationChannel.chat,
        status=ConversationStatus.active,
        title="Delivery question",
        started_at=datetime.now(timezone.utc),
    )
    session.add(conversation)
    await session.commit()
    ctx = SimpleNamespace(user_id=owner.id, organization_id=org.id)
    return conversation, owner, teammate, inactive, outsider, ctx


async def _assign(session, conversation, ctx, user_id):
    from app.api.chat import routes as chat
    from app.schemas.chat import ConversationAssign

    return await chat.assign_conversation(
        conversation_id=conversation.id,
        payload=ConversationAssign(user_id=user_id),
        ctx=ctx,
        session=session,
    )


@db_only
@pytest.mark.asyncio
async def test_owner_assigns_to_active_member_and_unassigns(db_session):
    conversation, _owner, teammate, _inactive, _outsider, ctx = await _seed(db_session)
    assert conversation.assigned_to is None

    updated = await _assign(db_session, conversation, ctx, teammate.id)
    assert updated.assigned_to == teammate.id

    # List and detail serializers carry the assignee.
    from app.api.chat import routes as chat
    from app.schemas.chat import ChatConversationOut

    detail = await chat.get_conversation(
        conversation_id=conversation.id, ctx=ctx, session=db_session
    )
    assert ChatConversationOut.model_validate(detail).assigned_to == teammate.id
    rows = await chat.list_conversations(
        agent_id=None,
        folder_id=None,
        q=None,
        archived=None,
        favorite=None,
        pinned=None,
        sort="recent",
        limit=50,
        offset=0,
        ctx=ctx,
        session=db_session,
    )
    assert [r.assigned_to for r in rows if r.id == conversation.id] == [teammate.id]

    updated = await _assign(db_session, conversation, ctx, None)
    assert updated.assigned_to is None


@db_only
@pytest.mark.asyncio
async def test_non_member_and_inactive_member_cannot_be_assigned(db_session):
    conversation, _owner, _teammate, inactive, outsider, ctx = await _seed(db_session)
    for user_id in (outsider.id, inactive.id, uuid.uuid4()):
        with pytest.raises(HTTPException) as exc:
            await _assign(db_session, conversation, ctx, user_id)
        assert exc.value.status_code == 422
    await db_session.refresh(conversation)
    assert conversation.assigned_to is None


@db_only
@pytest.mark.asyncio
async def test_non_owner_cannot_assign_someone_elses_thread(db_session):
    conversation, _owner, teammate, _inactive, _outsider, ctx = await _seed(db_session)
    other_ctx = SimpleNamespace(
        user_id=teammate.id, organization_id=ctx.organization_id
    )
    with pytest.raises(HTTPException) as exc:
        await _assign(db_session, conversation, other_ctx, teammate.id)
    assert exc.value.status_code == 404
    await db_session.refresh(conversation)
    assert conversation.assigned_to is None
