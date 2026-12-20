"""Cross-tenant conversation and audit-log listings."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import String, cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.audit_log import AuditLog
from app.database.models.conversation import Conversation
from app.database.models.organization import Organization
from app.database.models.user import User
from app.services.platform_admin.common import log


# --------------------------------------------------------------------------- #
# Conversations (cross-tenant)                                                 #
# --------------------------------------------------------------------------- #
async def conversations(
    session: AsyncSession,
    q: Optional[str] = None,
    channel: Optional[str] = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    stmt = (
        select(
            Conversation.id,
            cast(Conversation.channel, String),
            cast(Conversation.status, String),
            Conversation.customer_name,
            Conversation.customer_email,
            Conversation.customer_phone,
            Conversation.started_at,
            Conversation.duration_seconds,
            Organization.name,
            Agent.name,
        )
        .outerjoin(Organization, Organization.id == Conversation.organization_id)
        .outerjoin(Agent, Agent.id == Conversation.agent_id)
        .order_by(Conversation.started_at.desc())
        .limit(min(limit, 200))
    )
    if channel:
        stmt = stmt.where(cast(Conversation.channel, String) == channel)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Conversation.customer_name.ilike(like),
                Conversation.customer_email.ilike(like),
                Conversation.customer_phone.ilike(like),
            )
        )
    try:
        rows = (await session.execute(stmt)).all()
    except Exception as e:
        log.warning("conversations query failed: %s", e)
        return []
    return [
        {
            "id": str(r[0]),
            "channel": r[1],
            "status": r[2],
            "customer_name": r[3],
            "customer_email": r[4],
            "customer_phone": r[5],
            "started_at": r[6].isoformat() if r[6] else None,
            "duration_seconds": r[7],
            "organization_name": r[8],
            "agent_name": r[9],
        }
        for r in rows
    ]


# --------------------------------------------------------------------------- #
# Audit logs (cross-tenant)                                                    #
# --------------------------------------------------------------------------- #
async def audit_logs(
    session: AsyncSession,
    q: Optional[str] = None,
    action: Optional[str] = None,
    resource: Optional[str] = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    stmt = (
        select(
            AuditLog.id,
            AuditLog.action,
            AuditLog.resource,
            AuditLog.resource_id,
            AuditLog.created_at,
            Organization.name,
            User.email,
        )
        .outerjoin(Organization, Organization.id == AuditLog.organization_id)
        .outerjoin(User, User.id == AuditLog.user_id)
        .order_by(AuditLog.created_at.desc())
        .limit(min(limit, 500))
    )
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if resource:
        stmt = stmt.where(AuditLog.resource == resource)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(AuditLog.resource.ilike(like), AuditLog.action.ilike(like))
        )
    try:
        rows = (await session.execute(stmt)).all()
    except Exception as e:
        log.warning("audit_logs query failed: %s", e)
        return []
    return [
        {
            "id": str(r[0]),
            "action": r[1],
            "resource": r[2],
            "resource_id": r[3],
            "created_at": r[4].isoformat() if r[4] else None,
            "organization_name": r[5],
            "actor_email": r[6],
        }
        for r in rows
    ]
