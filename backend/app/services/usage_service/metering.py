"""Usage service: recording, snapshots and quota checks."""

from __future__ import annotations

import re
import uuid
from typing import Optional
from fastapi import (
    HTTPException,
    status,
)
from sqlalchemy import (
    exists,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.organization import Organization
from app.database.models.organization_invitation import (
    InvitationStatus,
    OrganizationInvitation,
)
from app.database.models.organization_member import (
    MemberStatus,
    OrganizationMember,
)
from app.database.models.usage import UsageCounter
from app.database.models.user import User
from app.services import billing_service

from app.services.usage_service.common import (
    UNLIMITED,
    RESOURCE_METRICS,
    METERED_METRICS,
    _now,
    period_key,
    _limit_for,
    _metered_limit,
)


# ── plan limits ──────────────────────────────────────────────────────────
async def _plan_for(session: AsyncSession, organization_id: uuid.UUID):
    sub = await billing_service.get_or_create_subscription(session, organization_id)
    return sub.plan


def _require_known_metric(metric: str) -> None:
    """Fail loudly on a typo'd metric in reserve/enforce paths.

    Silently treating an unknown metric as unlimited would let a renamed
    or misspelled cap disable quota enforcement without any signal.
    """
    if metric not in RESOURCE_METRICS and metric not in METERED_METRICS:
        raise ValueError(f"Unknown quota metric: {metric!r}")


def _validate_period(metric: str, period: Optional[str]) -> str:
    """Resolve/validate the bucket a metered write lands in.

    Reservations capture their period at reserve time and settle into that
    same bucket, even if settlement happens after a day/month rollover.
    An explicitly supplied period must match the metric's granularity.
    """
    spec = METERED_METRICS[metric]
    if period is None:
        return period_key(spec["granularity"])
    pattern = r"\d{4}-\d{2}" if spec["granularity"] == "month" else r"\d{4}-\d{2}-\d{2}"
    if not re.fullmatch(pattern, period):
        raise ValueError(
            f"Period {period!r} does not match {spec['granularity']} "
            f"granularity for metric {metric!r}"
        )
    return period


# ── recording metered events ──────────────────────────────────────────────
async def record_usage(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    amount: int = 1,
    *,
    period: Optional[str] = None,
) -> int:
    """Atomically increment a metered counter; returns the new period total.

    Unknown metrics are ignored (returns 0) so fire-and-forget recording
    callers stay decoupled from the registry; reserve/enforce paths raise
    instead (see :func:`_require_known_metric`). The counter is clamped at
    zero: a refund settling into a bucket that no longer holds the
    reservation must never drive usage negative and mint free quota.
    """
    spec = METERED_METRICS.get(metric)
    if spec is None or amount == 0:
        return 0

    bucket = _validate_period(metric, period)
    stmt = (
        pg_insert(UsageCounter)
        .values(
            id=uuid.uuid4(),
            organization_id=organization_id,
            metric=metric,
            period=bucket,
            value=max(0, amount),
        )
        .on_conflict_do_update(
            constraint="uq_usage_counters_org_metric_period",
            set_={
                "value": func.greatest(UsageCounter.value + amount, 0),
                "updated_at": _now(),
            },
        )
        .returning(UsageCounter.value)
    )
    result = await session.execute(stmt)
    await session.commit()
    return int(result.scalar_one())


async def _metered_value(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    *,
    period: Optional[str] = None,
) -> int:
    bucket = _validate_period(metric, period)
    val = await session.scalar(
        select(UsageCounter.value).where(
            UsageCounter.organization_id == organization_id,
            UsageCounter.metric == metric,
            UsageCounter.period == bucket,
        )
    )
    return max(0, int(val or 0))


async def seat_usage(
    session: AsyncSession,
    organization_id: uuid.UUID,
    *,
    exclude_invitation_id: Optional[uuid.UUID] = None,
) -> int:
    """Seats in use: active members plus pending, unexpired invitations.

    Counting only active members let an org mint unlimited invitations
    under its seat limit and blow past it on acceptance. Pending invites
    are de-duplicated by email and invites addressed to someone who is
    already an active member do not consume a second seat.
    ``exclude_invitation_id`` omits the invite being accepted/refreshed,
    which already holds its seat.
    """
    active = await session.scalar(
        select(func.count())
        .select_from(OrganizationMember)
        .where(OrganizationMember.organization_id == organization_id)
        .where(OrganizationMember.deleted_at.is_(None))
        .where(OrganizationMember.status == MemberStatus.active)
    )
    active_member_email = exists(
        select(OrganizationMember.id)
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.organization_id == organization_id)
        .where(OrganizationMember.deleted_at.is_(None))
        .where(OrganizationMember.status == MemberStatus.active)
        .where(func.lower(User.email) == func.lower(OrganizationInvitation.email))
    )
    pending_stmt = (
        select(func.count(func.distinct(func.lower(OrganizationInvitation.email))))
        .select_from(OrganizationInvitation)
        .where(OrganizationInvitation.organization_id == organization_id)
        .where(OrganizationInvitation.status == InvitationStatus.pending)
        .where(OrganizationInvitation.expires_at > _now())
        .where(~active_member_email)
    )
    if exclude_invitation_id is not None:
        pending_stmt = pending_stmt.where(
            OrganizationInvitation.id != exclude_invitation_id
        )
    pending = await session.scalar(pending_stmt)
    return int(active or 0) + int(pending or 0)


async def _resource_count(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    *,
    exclude_invitation_id: Optional[uuid.UUID] = None,
) -> int:
    if metric == "users":
        return await seat_usage(
            session,
            organization_id,
            exclude_invitation_id=exclude_invitation_id,
        )
    spec = RESOURCE_METRICS[metric]
    model = spec["model"]
    stmt = (
        select(func.count())
        .select_from(model)
        .where(model.organization_id == organization_id)
    )
    # Exclude soft-deleted rows where the column exists.
    if hasattr(model, "deleted_at"):
        stmt = stmt.where(model.deleted_at.is_(None))
    val = await session.scalar(stmt)
    return int(val or 0)


# ── snapshot ──────────────────────────────────────────────────────────────
def _entry(
    metric: str, label: str, category: str, used: int, limit: int, period: Optional[str]
) -> dict:
    unlimited = limit == UNLIMITED
    percent = 0
    if not unlimited and limit > 0:
        percent = min(100, round((used / limit) * 100))
    return {
        "metric": metric,
        "label": label,
        "category": category,
        "used": used,
        "limit": limit,
        "unlimited": unlimited,
        "percent": percent,
        "period": period,
    }


async def usage_snapshot(session: AsyncSession, organization_id: uuid.UUID) -> dict:
    """Build the full usage-vs-limits view for an organization."""
    plan = await _plan_for(session, organization_id)
    limits = plan.limits or {}

    metrics: list[dict] = []
    for key, spec in RESOURCE_METRICS.items():
        used = await _resource_count(session, organization_id, key)
        limit = _limit_for(limits, spec["limit_key"])
        metrics.append(_entry(key, spec["label"], "resource", used, limit, None))

    for key, spec in METERED_METRICS.items():
        used = await _metered_value(session, organization_id, key)
        limit = _metered_limit(limits, spec)
        period = period_key(spec["granularity"])
        metrics.append(_entry(key, spec["label"], "metered", used, limit, period))

    return {
        "plan_code": plan.code.value,
        "plan_name": plan.name,
        "metrics": metrics,
        "generated_at": _now(),
    }


# ── quota checks / enforcement ────────────────────────────────────────────
async def check_quota(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    amount: int = 1,
    *,
    exclude_invitation_id: Optional[uuid.UUID] = None,
) -> dict:
    """Return whether ``amount`` more of ``metric`` is within the plan quota.

    Unknown metrics are treated as unlimited (allowed) here so the
    read-only check endpoint stays decoupled; the enforcement paths
    (:func:`enforce_quota`, ``reserve_metered``) raise on them instead.
    ``remaining`` is ``None`` for unlimited metrics.
    ``exclude_invitation_id`` only applies to the ``users`` seat metric.
    """
    if exclude_invitation_id is not None and metric != "users":
        raise ValueError("exclude_invitation_id only applies to the users metric")
    plan = await _plan_for(session, organization_id)
    limits = plan.limits or {}

    if metric in RESOURCE_METRICS:
        limit = _limit_for(limits, RESOURCE_METRICS[metric]["limit_key"])
        used = await _resource_count(
            session,
            organization_id,
            metric,
            exclude_invitation_id=exclude_invitation_id,
        )
    elif metric in METERED_METRICS:
        limit = _metered_limit(limits, METERED_METRICS[metric])
        used = await _metered_value(session, organization_id, metric)
    else:
        return {
            "metric": metric,
            "allowed": True,
            "used": 0,
            "limit": UNLIMITED,
            "remaining": None,
            "unlimited": True,
        }

    if limit == UNLIMITED:
        return {
            "metric": metric,
            "allowed": True,
            "used": used,
            "limit": UNLIMITED,
            "remaining": None,
            "unlimited": True,
        }

    remaining = max(0, limit - used)
    return {
        "metric": metric,
        "allowed": used + amount <= limit,
        "used": used,
        "limit": limit,
        "remaining": remaining,
        "unlimited": False,
    }


def _quota_exceeded(metric: str, used: int, limit: int) -> HTTPException:
    label = (RESOURCE_METRICS.get(metric) or METERED_METRICS.get(metric) or {}).get(
        "label", metric
    )
    return HTTPException(
        status_code=status.HTTP_402_PAYMENT_REQUIRED,
        detail=(
            f"Plan limit reached for '{label}' "
            f"({used}/{limit}). Upgrade your plan to continue."
        ),
    )


async def enforce_quota(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    amount: int = 1,
    *,
    exclude_invitation_id: Optional[uuid.UUID] = None,
) -> None:
    """Raise HTTP 402 if granting ``amount`` more of ``metric`` exceeds quota.

    Unknown metrics raise ``ValueError``: enforcement must never silently
    allow because a metric name was typo'd or renamed.
    """
    _require_known_metric(metric)
    if metric == "users":
        await enforce_seat_quota(
            session,
            organization_id,
            amount=amount,
            exclude_invitation_id=exclude_invitation_id,
        )
        return
    check = await check_quota(
        session,
        organization_id,
        metric,
        amount,
        exclude_invitation_id=exclude_invitation_id,
    )
    if not check["allowed"]:
        raise _quota_exceeded(metric, check["used"], check["limit"])


async def enforce_seat_quota(
    session: AsyncSession,
    organization_id: uuid.UUID,
    *,
    amount: int = 1,
    exclude_invitation_id: Optional[uuid.UUID] = None,
) -> None:
    """Raise HTTP 402 if ``amount`` more seats exceed the plan's user limit.

    Seats are active members plus pending unexpired invitations (see
    :func:`seat_usage`). The organization row is locked ``FOR UPDATE``
    after the plan lookup (which may commit while creating a
    subscription) and before counting, so concurrent invite creation /
    acceptance serialises on it; the lock is held until the caller
    commits, which callers must do promptly after allocating the seat.
    """
    plan = await _plan_for(session, organization_id)
    limit = _limit_for(plan.limits or {}, RESOURCE_METRICS["users"]["limit_key"])
    if limit == UNLIMITED:
        return
    await session.scalar(
        select(Organization.id)
        .where(Organization.id == organization_id)
        .with_for_update()
    )
    used = await seat_usage(
        session,
        organization_id,
        exclude_invitation_id=exclude_invitation_id,
    )
    if used + amount > limit:
        raise _quota_exceeded("users", used, limit)
