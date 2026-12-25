"""Customer (widget) conversations are readable in the inbox.

Widget and channel conversations have no staff owner (``user_id`` is NULL),
but the inbox list/detail/messages reads go through the chat surface, which
was owner-scoped — so every widget conversation 404'd when opened from the
inbox, and never appeared in its list. The fix widens visibility to the
caller's own threads plus ownerless customer threads, still inside the
organization. Another member's personal thread stays private, and another
organization's customer thread stays invisible.

Database-backed tests skip when Postgres is not reachable.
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


async def _seed(session):
    from app.database.models.agent import Agent, AgentStatus, AgentType
    from app.database.models.conversation import (
        Conversation,
        ConversationChannel,
        ConversationStatus,
    )
    from app.database.models.organization import Organization, OrgPlan
    from app.database.models.user import User

    suffix = uuid.uuid4().hex[:8]

    def make_user(label: str) -> User:
        return User(
            auth_subject=f"sub-inbox-{label}-{suffix}",
            email=f"inbox-{label}-{suffix}@example.com",
            full_name=f"Inbox {label}",
            is_email_verified=True,
        )

    staff, teammate = make_user("staff"), make_user("teammate")
    session.add_all([staff, teammate])
    await session.flush()

    def make_org(label: str, owner: User) -> Organization:
        return Organization(
            name=f"Inbox {label} {suffix}",
            slug=f"inbox-{label}-{suffix}",
            plan=OrgPlan.free,
            owner_user_id=owner.id,
        )

    org, other_org = make_org("org", staff), make_org("other", teammate)
    session.add_all([org, other_org])
    await session.flush()
    agent = Agent(
        organization_id=org.id,
        name="Support",
        type=AgentType.chat,
        status=AgentStatus.active,
        model="test/model",
    )
    session.add(agent)
    await session.flush()

    def make_conversation(organization_id, user_id, title: str) -> Conversation:
        return Conversation(
            organization_id=organization_id,
            agent_id=agent.id,
            user_id=user_id,
            channel=ConversationChannel.chat,
            status=ConversationStatus.active,
            title=title,
            started_at=datetime.now(timezone.utc),
        )

    customer = make_conversation(org.id, None, "Widget visitor")
    personal = make_conversation(org.id, teammate.id, "Teammate playground")
    foreign_customer = make_conversation(other_org.id, None, "Other org visitor")
    session.add_all([customer, personal, foreign_customer])
    await session.commit()
    ctx = SimpleNamespace(user_id=staff.id, organization_id=org.id)
    return customer, personal, foreign_customer, ctx


@db_only
@pytest.mark.asyncio
async def test_customer_thread_opens_and_lists_for_staff(db_session):
    from app.api.chat import routes as chat

    customer, _personal, _foreign, ctx = await _seed(db_session)
    detail = await chat.get_conversation(
        conversation_id=customer.id, ctx=ctx, session=db_session
    )
    assert detail.id == customer.id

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
    assert customer.id in {row.id for row in rows}


@db_only
@pytest.mark.asyncio
async def test_teammate_personal_thread_and_foreign_customer_stay_hidden(db_session):
    from app.api.chat import routes as chat

    _customer, personal, foreign, ctx = await _seed(db_session)
    for conversation in (personal, foreign):
        with pytest.raises(HTTPException) as exc:
            await chat.get_conversation(
                conversation_id=conversation.id, ctx=ctx, session=db_session
            )
        assert exc.value.status_code == 404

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
    visible = {row.id for row in rows}
    assert personal.id not in visible
    assert foreign.id not in visible
