"""Cross-tenant customer (organization) list and detail."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.api_key import ApiKey
from app.database.models.billing import Subscription
from app.database.models.conversation import Conversation
from app.database.models.document import Document
from app.database.models.integration import Integration
from app.database.models.lead import Lead
from app.database.models.organization import Organization
from app.database.models.organization_member import OrganizationMember
from app.database.models.usage import UsageCounter
from app.database.models.user import User
from app.services.platform_admin.common import _count, _enum_val


# --------------------------------------------------------------------------- #
# Customers                                                                    #
# --------------------------------------------------------------------------- #
async def customers(
    session: AsyncSession, q: Optional[str] = None, limit: int = 50, offset: int = 0
) -> dict[str, Any]:
    base = select(Organization).where(Organization.deleted_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        base = base.where(
            or_(Organization.name.ilike(like), Organization.slug.ilike(like))
        )
    total = await _count(session, select(func.count()).select_from(base.subquery()))
    orgs = (
        await session.scalars(
            base.order_by(Organization.created_at.desc())
            .limit(min(limit, 200))
            .offset(offset)
        )
    ).all()

    items = []
    for org in orgs:
        owner_email = await session.scalar(
            select(User.email).where(User.id == org.owner_user_id)
        )
        members = await _count(
            session,
            select(func.count(OrganizationMember.id)).where(
                OrganizationMember.organization_id == org.id
            ),
        )
        agents = await _count(
            session,
            select(func.count(Agent.id)).where(
                Agent.organization_id == org.id, Agent.deleted_at.is_(None)
            ),
        )
        convos = await _count(
            session,
            select(func.count(Conversation.id)).where(
                Conversation.organization_id == org.id
            ),
        )
        sub_status = await session.scalar(
            select(cast(Subscription.status, String)).where(
                Subscription.organization_id == org.id
            )
        )
        items.append(
            {
                "id": str(org.id),
                "name": org.name,
                "slug": org.slug,
                "plan": _enum_val(org.plan),
                "owner_email": owner_email,
                "members": members,
                "agents": agents,
                "conversations": convos,
                "subscription_status": sub_status,
                "logo_url": org.logo_url,
                "created_at": org.created_at.isoformat() if org.created_at else None,
            }
        )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


async def customer_detail(
    session: AsyncSession, org_id: str
) -> Optional[dict[str, Any]]:
    try:
        oid = uuid.UUID(str(org_id))
    except Exception:
        return None
    org = await session.scalar(select(Organization).where(Organization.id == oid))
    if org is None:
        return None

    owner = await session.scalar(select(User).where(User.id == org.owner_user_id))
    members_rows = (
        await session.execute(
            select(
                User.email,
                User.full_name,
                cast(OrganizationMember.role, String),
                cast(OrganizationMember.status, String),
            )
            .join(OrganizationMember, OrganizationMember.user_id == User.id)
            .where(OrganizationMember.organization_id == oid)
            .limit(100)
        )
    ).all()

    recent_convos = (
        await session.execute(
            select(
                Conversation.id,
                cast(Conversation.channel, String),
                cast(Conversation.status, String),
                Conversation.customer_name,
                Conversation.started_at,
            )
            .where(Conversation.organization_id == oid)
            .order_by(Conversation.started_at.desc())
            .limit(10)
        )
    ).all()

    usage_rows = (
        await session.execute(
            select(UsageCounter.metric, func.sum(UsageCounter.value))
            .where(UsageCounter.organization_id == oid)
            .group_by(UsageCounter.metric)
        )
    ).all()

    counts = {
        "agents": await _count(
            session,
            select(func.count(Agent.id)).where(
                Agent.organization_id == oid, Agent.deleted_at.is_(None)
            ),
        ),
        "conversations": await _count(
            session,
            select(func.count(Conversation.id)).where(
                Conversation.organization_id == oid
            ),
        ),
        "leads": await _count(
            session,
            select(func.count(Lead.id)).where(
                Lead.organization_id == oid, Lead.deleted_at.is_(None)
            ),
        ),
        "documents": await _count(
            session,
            select(func.count(Document.id)).where(
                Document.organization_id == oid, Document.deleted_at.is_(None)
            ),
        ),
        "api_keys": await _count(
            session,
            select(func.count(ApiKey.id)).where(
                ApiKey.organization_id == oid, ApiKey.deleted_at.is_(None)
            ),
        ),
        "integrations": await _count(
            session,
            select(func.count(Integration.id)).where(
                Integration.organization_id == oid
            ),
        ),
    }

    return {
        "id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "plan": _enum_val(org.plan),
        "created_at": org.created_at.isoformat() if org.created_at else None,
        "owner": {
            "email": owner.email,
            "full_name": owner.full_name,
            "last_login_at": owner.last_login_at.isoformat()
            if owner and owner.last_login_at
            else None,
        }
        if owner
        else None,
        "counts": counts,
        "members": [
            {"email": m[0], "full_name": m[1], "role": m[2], "status": m[3]}
            for m in members_rows
        ],
        "recent_conversations": [
            {
                "id": str(c[0]),
                "channel": c[1],
                "status": c[2],
                "customer_name": c[3],
                "started_at": c[4].isoformat() if c[4] else None,
            }
            for c in recent_convos
        ],
        "usage": [{"metric": u[0], "value": int(u[1] or 0)} for u in usage_rows],
    }
