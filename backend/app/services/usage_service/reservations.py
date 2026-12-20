"""Usage service: metered and AI-token reservations."""

from __future__ import annotations

import uuid
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.usage import UsageCounter

from app.services.usage_service.common import (
    UNLIMITED,
    METERED_METRICS,
    _now,
    period_key,
    _metered_limit,
)
from app.services.usage_service.metering import (
    _plan_for,
    record_usage,
)


async def reserve_metered(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    amount: int,
) -> bool:
    """Atomically reserve ``amount`` of a metered quota before the work is done.

    Returns False, without changing the counter, when the reservation would take
    the organization past its plan limit. The check and the increment happen in
    one conditional statement, so two concurrent requests cannot both pass a
    limit that only one of them fits under. Unlimited plans always succeed.
    """
    spec = METERED_METRICS.get(metric)
    if spec is None or amount <= 0:
        return True
    plan = await _plan_for(session, organization_id)
    limit = _metered_limit(plan.limits or {}, spec)
    if limit == UNLIMITED:
        await record_usage(session, organization_id, metric, amount)
        return True
    if amount > limit:
        return False

    period = period_key(spec["granularity"])
    stmt = (
        pg_insert(UsageCounter)
        .values(
            id=uuid.uuid4(),
            organization_id=organization_id,
            metric=metric,
            period=period,
            value=amount,
        )
        .on_conflict_do_update(
            constraint="uq_usage_counters_org_metric_period",
            set_={"value": UsageCounter.value + amount, "updated_at": _now()},
            where=UsageCounter.value + amount <= limit,
        )
        .returning(UsageCounter.value)
    )
    result = await session.execute(stmt)
    row = result.first()
    await session.commit()
    return row is not None


async def settle_metered(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    reserved: int,
    actual: int,
) -> None:
    """Replace a reservation with the real usage. Overestimates are refunded."""
    difference = int(actual) - int(reserved)
    if difference != 0:
        await record_usage(session, organization_id, metric, difference)


# ── daily AI token cap ─────────────────────────────────────────────────────
# A per-organization daily ceiling on AI tokens. A plan can set its own value
# with "ai_tokens_per_day"; -1 removes the cap. Operators may tune the
# default with AI_DAILY_TOKEN_CAP. The default is also capped at the plan's
# monthly allowance (see _metered_limit), so the free plan's 250k/month is
# the effective daily ceiling there.
DEFAULT_DAILY_AI_TOKENS = 500_000

METERED_METRICS["ai_tokens_daily"] = {
    "label": "AI Tokens / day",
    "limit_key": "ai_tokens_per_day",
    "granularity": "day",
    "default_limit": DEFAULT_DAILY_AI_TOKENS,
    "default_env": "AI_DAILY_TOKEN_CAP",
    "cap_default_at_monthly": True,
}


async def reserve_ai_tokens(
    session: AsyncSession, organization_id: uuid.UUID, amount: int
) -> bool:
    """Reserve AI tokens against the daily cap, then the monthly allowance.

    If the monthly reservation fails, the daily reservation is returned, so a
    refused call leaves both counters unchanged.
    """
    if not await reserve_metered(session, organization_id, "ai_tokens_daily", amount):
        return False
    if await reserve_metered(session, organization_id, "ai_tokens", amount):
        return True
    await settle_metered(session, organization_id, "ai_tokens_daily", amount, 0)
    return False


async def settle_ai_tokens(
    session: AsyncSession, organization_id: uuid.UUID, reserved: int, actual: int
) -> None:
    """Replace an AI token reservation with actual usage on both counters."""
    await settle_metered(session, organization_id, "ai_tokens_daily", reserved, actual)
    await settle_metered(session, organization_id, "ai_tokens", reserved, actual)
