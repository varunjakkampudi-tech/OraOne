"""Platform overview metrics and the cross-tenant activity feed."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.api_log import ApiRequestLog
from app.database.models.audit_log import AuditLog
from app.database.models.billing import Subscription
from app.database.models.conversation import Conversation
from app.database.models.document import Document
from app.database.models.integration import Integration
from app.database.models.knowledge_base import KnowledgeBase
from app.database.models.lead import Lead
from app.database.models.message import Message
from app.database.models.organization import Organization
from app.database.models.project import Project
from app.database.models.user import User
from app.database.models.widget import Widget
from app.database.models.workflow import Workflow
from app.services.platform_admin.common import (
    _count,
    _host_metrics,
    _mrr_cents,
    _now,
    _platform_health,
    log,
)


# --------------------------------------------------------------------------- #
# Overview                                                                     #
# --------------------------------------------------------------------------- #
async def overview(session: AsyncSession) -> dict[str, Any]:
    now = _now()
    d7 = now - timedelta(days=7)
    d30 = now - timedelta(days=30)
    m15 = now - timedelta(minutes=15)
    s60 = now - timedelta(seconds=60)
    h24 = now - timedelta(hours=24)

    total_customers = await _count(
        session,
        select(func.count(Organization.id)).where(Organization.deleted_at.is_(None)),
    )
    enterprise = await _count(
        session,
        select(func.count(Organization.id)).where(
            Organization.deleted_at.is_(None),
            cast(Organization.plan, String) == "enterprise",
        ),
    )
    new_signups = await _count(
        session,
        select(func.count(Organization.id)).where(
            Organization.deleted_at.is_(None), Organization.created_at >= d7
        ),
    )
    # Active = org with a conversation in the last 30 days.
    active_customers = await _count(
        session,
        select(func.count(func.distinct(Conversation.organization_id))).where(
            Conversation.started_at >= d30
        ),
    )
    trial_customers = await _count(
        session,
        select(func.count(Subscription.id)).where(
            cast(Subscription.status, String) == "trialing"
        ),
    )

    online_users = await _count(
        session, select(func.count(User.id)).where(User.last_login_at >= m15)
    )
    concurrent_chats = await _count(
        session,
        select(func.count(Conversation.id)).where(
            cast(Conversation.status, String) == "active",
            cast(Conversation.channel, String).in_(
                ["chat", "whatsapp", "sms", "messenger", "instagram", "telegram"]
            ),
        ),
    )

    # Real recent-window rates.
    api_last_min = await _count(
        session,
        select(func.count(ApiRequestLog.id)).where(ApiRequestLog.created_at >= s60),
    )
    api_24h = await _count(
        session,
        select(func.count(ApiRequestLog.id)).where(ApiRequestLog.created_at >= h24),
    )
    api_errors_24h = await _count(
        session,
        select(func.count(ApiRequestLog.id)).where(
            ApiRequestLog.created_at >= h24, ApiRequestLog.status_code >= 500
        ),
    )
    llm_tokens_24h = await _count(
        session,
        select(func.coalesce(func.sum(Message.token_count), 0)).where(
            Message.created_at >= h24
        ),
    )

    error_rate = round((api_errors_24h / api_24h) * 100, 2) if api_24h else 0.0
    success_rate = round(100 - error_rate, 2)

    # Revenue from active subscriptions.
    revenue = await _mrr_cents(session)
    mrr = round(revenue / 100, 2)
    arr = round(mrr * 12, 2)

    counts = {
        "agents": await _count(
            session, select(func.count(Agent.id)).where(Agent.deleted_at.is_(None))
        ),
        "conversations": await _count(session, select(func.count(Conversation.id))),
        "leads": await _count(
            session, select(func.count(Lead.id)).where(Lead.deleted_at.is_(None))
        ),
        "knowledge_bases": await _count(
            session,
            select(func.count(KnowledgeBase.id)).where(
                KnowledgeBase.deleted_at.is_(None)
            ),
        ),
        "documents": await _count(
            session,
            select(func.count(Document.id)).where(Document.deleted_at.is_(None)),
        ),
        "workflows": await _count(
            session,
            select(func.count(Workflow.id)).where(Workflow.deleted_at.is_(None)),
        ),
        "widgets": await _count(
            session, select(func.count(Widget.id)).where(Widget.deleted_at.is_(None))
        ),
        "integrations": await _count(session, select(func.count(Integration.id))),
        "users": await _count(session, select(func.count(User.id))),
        "projects": await _count(
            session, select(func.count(Project.id)).where(Project.deleted_at.is_(None))
        ),
    }

    storage_bytes = await _count(
        session,
        select(func.coalesce(func.sum(Document.file_size), 0)).where(
            Document.deleted_at.is_(None)
        ),
    )

    health = _platform_health(error_rate)

    return {
        "customers": {
            "total": total_customers,
            "active": active_customers,
            "enterprise": enterprise,
            "trial": trial_customers,
            "new_signups_7d": new_signups,
        },
        "revenue": {"mrr": mrr, "arr": arr, "monthly_revenue": mrr, "currency": "usd"},
        "live": {
            "online_users": online_users,
            "concurrent_chats": concurrent_chats,
            "api_requests_per_sec": round(api_last_min / 60, 2),
            "llm_tokens_24h": int(llm_tokens_24h),
        },
        "reliability": {
            "error_rate": error_rate,
            "success_rate": success_rate,
            # No webhook delivery store exists yet; null, not a proxy.
            "webhook_success": None,
            "api_requests_24h": api_24h,
            "api_errors_24h": api_errors_24h,
            "scope": "api_request_logs covers the external /api/v1 surface only",
        },
        "counts": counts,
        "storage": {
            "bytes": int(storage_bytes),
            "gb": round(int(storage_bytes) / 1_073_741_824, 3),
        },
        "system": _host_metrics(),
        "health": health,
        "generated_at": now.isoformat(),
    }


# --------------------------------------------------------------------------- #
# Activity feed                                                                #
# --------------------------------------------------------------------------- #
_ACTIVITY_LABELS = {
    ("create", "agent"): "Agent created",
    ("create", "knowledge_base"): "Knowledge base created",
    ("create", "document"): "Knowledge uploaded",
    ("create", "workflow"): "Workflow created",
    ("update", "workflow"): "Workflow published",
    ("create", "lead"): "Lead captured",
    ("create", "conversation"): "Conversation started",
    ("create", "subscription"): "Subscription started",
    ("update", "subscription"): "Subscription updated",
    ("install", "marketplace"): "Marketplace install",
    ("create", "api_key"): "API key created",
    ("create", "widget"): "Widget created",
}


def _label_for(action: str, resource: str) -> str:
    return (
        _ACTIVITY_LABELS.get((action, resource))
        or f"{action.title()} {resource.replace('_', ' ')}"
    )


async def activity(session: AsyncSession, limit: int = 40) -> list[dict[str, Any]]:
    try:
        rows = (
            await session.execute(
                select(
                    AuditLog.id,
                    AuditLog.action,
                    AuditLog.resource,
                    AuditLog.resource_id,
                    AuditLog.created_at,
                    AuditLog.organization_id,
                    Organization.name,
                    User.email,
                )
                .outerjoin(Organization, Organization.id == AuditLog.organization_id)
                .outerjoin(User, User.id == AuditLog.user_id)
                .order_by(AuditLog.created_at.desc())
                .limit(min(limit, 200))
            )
        ).all()
    except Exception as e:
        log.warning("activity query failed: %s", e)
        return []
    out = []
    for r in rows:
        out.append(
            {
                "id": str(r[0]),
                "action": r[1],
                "resource": r[2],
                "resource_id": r[3],
                "label": _label_for(r[1] or "", r[2] or ""),
                "created_at": r[4].isoformat() if r[4] else None,
                "organization_id": str(r[5]) if r[5] else None,
                "organization_name": r[6],
                "actor_email": r[7],
            }
        )
    return out
