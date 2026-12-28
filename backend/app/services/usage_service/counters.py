"""Usage service: arbitrary and platform-level counters."""

from __future__ import annotations

import os
import uuid
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.usage import UsageCounter

from app.services.usage_service.common import (
    log,
    _now,
    period_key,
)


# ── arbitrary daily counters (per-widget cap) ──────────────────────────────
async def reserve_counter(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    amount: int,
    *,
    limit: int,
    granularity: str = "day",
) -> bool:
    """Atomically reserve ``amount`` of an arbitrary counter up to ``limit``.

    Same conditional-upsert pattern as :func:`reserve_metered`, for counters
    that are not plan metrics (for example one widget's daily AI messages,
    ``widget_ai:<widget_id>``). ``limit < 0`` means unlimited.
    """
    if amount <= 0:
        return True
    if limit < 0:
        await record_counter(session, organization_id, metric, amount, granularity)
        return True
    if amount > limit:
        return False
    period = period_key(granularity)
    stmt = (
        pg_insert(UsageCounter)
        .values(
            id=uuid.uuid4(),
            organization_id=organization_id,
            metric=metric[:60],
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


async def record_counter(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    amount: int,
    granularity: str = "day",
) -> int:
    """Add ``amount`` to an arbitrary counter bucket, clamped at zero."""
    if amount == 0:
        return 0
    period = period_key(granularity)
    stmt = (
        pg_insert(UsageCounter)
        .values(
            id=uuid.uuid4(),
            organization_id=organization_id,
            metric=metric[:60],
            period=period,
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


# ── platform-level AI cap (cross-tenant operator tools) ────────────────────
def reserve_platform_ai_call(*, prompt_tokens: int, max_output_tokens: int) -> bool:
    """Daily cap for operator tools that belong to no organization.

    The platform copilot/report run cross-tenant, so there is no org counter
    to charge. A shared-cache daily counter bounds them instead:
    ``AI_PLATFORM_DAILY_CALLS`` (default 50) calls and
    ``AI_PLATFORM_DAILY_TOKENS`` (default 200000) estimated tokens per day.
    Fails closed when the shared cache is unavailable.
    """
    try:
        max_calls = int(os.environ.get("AI_PLATFORM_DAILY_CALLS", "50"))
    except ValueError:
        max_calls = 50
    try:
        max_tokens = int(os.environ.get("AI_PLATFORM_DAILY_TOKENS", "200000"))
    except ValueError:
        max_tokens = 200_000
    estimate = max(1, int(prompt_tokens) + int(max_output_tokens))
    if estimate > max_tokens:
        return False
    try:
        from app.services.cache import get_shared_cache

        cache = get_shared_cache("platform-ai-cap")
        day = period_key("day")
        ttl = 2 * 24 * 3600
        # Reserve both budgets with atomic increments (Redis INCRBY / locked
        # in-process), never a read-modify-write: concurrent operator calls
        # must not race past the token cap. Whichever reservation loses is
        # rolled back, so a refused call consumes neither budget.
        calls = cache.increment(f"calls:{day}", ttl_seconds=ttl)
        if calls > max_calls:
            cache.increment_by(f"calls:{day}", -1, ttl_seconds=ttl)
            return False
        used = cache.increment_by(f"tokens:{day}", estimate, ttl_seconds=ttl)
        if used > max_tokens:
            cache.increment_by(f"tokens:{day}", -estimate, ttl_seconds=ttl)
            cache.increment_by(f"calls:{day}", -1, ttl_seconds=ttl)
            return False
        return True
    except Exception as e:  # noqa: BLE001 — fail closed, never spend uncounted
        log.warning("platform AI cap unavailable (%s); refusing call", type(e).__name__)
        return False
