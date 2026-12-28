"""Platform billing summary and cross-tenant usage totals."""

from __future__ import annotations

from typing import Any

from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.billing import Invoice, Plan, Subscription
from app.database.models.organization import Organization
from app.database.models.usage import UsageCounter
from app.services.platform_admin.common import _count, _mrr_cents


# --------------------------------------------------------------------------- #
# Billing                                                                      #
# --------------------------------------------------------------------------- #
async def billing(session: AsyncSession) -> dict[str, Any]:
    mrr = round(await _mrr_cents(session) / 100, 2)
    statuses = (
        await session.execute(
            select(
                cast(Subscription.status, String), func.count(Subscription.id)
            ).group_by(cast(Subscription.status, String))
        )
    ).all()
    plan_dist = (
        await session.execute(
            select(Plan.name, func.count(Subscription.id))
            .join(Subscription, Subscription.plan_id == Plan.id)
            .group_by(Plan.name)
        )
    ).all()
    active = await _count(
        session,
        select(func.count(Subscription.id)).where(
            cast(Subscription.status, String) == "active"
        ),
    )
    canceled = await _count(
        session,
        select(func.count(Subscription.id)).where(
            cast(Subscription.status, String) == "canceled"
        ),
    )
    total_subs = await _count(session, select(func.count(Subscription.id)))
    churn = round((canceled / total_subs) * 100, 2) if total_subs else 0.0
    return {
        "mrr": mrr,
        "arr": round(mrr * 12, 2),
        "active_subscriptions": active,
        "total_subscriptions": total_subs,
        "churn_rate": churn,
        "by_status": [{"status": s[0], "count": int(s[1])} for s in statuses],
        "by_plan": [{"plan": p[0], "count": int(p[1])} for p in plan_dist],
        # Real invoice rows only. Free beta collects no payment, so an
        # empty list is the expected, honest state.
        "invoices_by_status": [
            {"status": s[0], "count": int(s[1])}
            for s in (
                await session.execute(
                    select(
                        cast(Invoice.status, String), func.count(Invoice.id)
                    ).group_by(cast(Invoice.status, String))
                )
            ).all()
        ],
        "billing_note": "Free beta: billing is off, no payment is "
        "collected and no invoice is issued to customers today.",
    }


# --------------------------------------------------------------------------- #
# Usage                                                                        #
# --------------------------------------------------------------------------- #
async def usage(session: AsyncSession, limit: int = 50) -> dict[str, Any]:
    totals = (
        await session.execute(
            select(UsageCounter.metric, func.sum(UsageCounter.value))
            .group_by(UsageCounter.metric)
            .order_by(func.sum(UsageCounter.value).desc())
        )
    ).all()
    top_orgs = (
        await session.execute(
            select(Organization.name, func.sum(UsageCounter.value))
            .join(Organization, Organization.id == UsageCounter.organization_id)
            .group_by(Organization.name)
            .order_by(func.sum(UsageCounter.value).desc())
            .limit(min(limit, 100))
        )
    ).all()
    return {
        "totals": [{"metric": t[0], "value": int(t[1] or 0)} for t in totals],
        "top_organizations": [
            {"name": o[0], "value": int(o[1] or 0)} for o in top_orgs
        ],
    }
