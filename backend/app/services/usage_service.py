"""Usage metering & quota enforcement (Phase 12, Module 2).

Two kinds of metrics:

* **Resource** metrics (``users``, ``agents``, ``knowledge_bases``,
  ``workflows``, ``integrations``) — counted live from their own tables.
  A quota is the maximum number that may exist at once.

* **Metered** metrics (``ai_messages``, ``workflow_runs``, ``api_calls``,
  ``documents_processed``) — cumulative event counters stored in
  ``usage_counters`` and bucketed by period (daily or monthly). The quota
  is the maximum events allowed within the current window.

Plan limits live on ``Plan.limits`` (a JSON dict; ``-1`` means unlimited).
AI spend metrics carry fail-closed defaults when a plan omits them, so a
missing limit can never mean unbounded model spend. The active plan is
resolved via the org's subscription.
"""

from __future__ import annotations

import logging
import math
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.integration import Integration
from app.database.models.knowledge_base import KnowledgeBase
from app.database.models.project import Project
from app.database.models.organization_member import MemberStatus, OrganizationMember
from app.database.models.usage import UsageCounter
from app.database.models.workflow import Workflow
from app.services import billing_service

UNLIMITED = -1

log = logging.getLogger("app.usage")

# ── metric registry ─────────────────────────────────────────────────────
# Resource metrics: live counts. ``limit_key`` maps onto Plan.limits.
RESOURCE_METRICS: dict[str, dict] = {
    "users": {
        "label": "Team Members",
        "limit_key": "users",
        "model": OrganizationMember,
    },
    "agents": {"label": "Agents", "limit_key": "agents", "model": Agent},
    "knowledge_bases": {
        "label": "Knowledge Bases",
        "limit_key": "knowledge_bases",
        "model": KnowledgeBase,
    },
    "workflows": {"label": "Workflows", "limit_key": "workflows", "model": Workflow},
    "integrations": {
        "label": "Integrations",
        "limit_key": "integrations",
        "model": Integration,
    },
    # Workspaces. The free plan advertises one; plans without an explicit
    # limit stay unlimited (see _limit_for).
    "projects": {"label": "Workspaces", "limit_key": "projects", "model": Project},
}

# Metered metrics: accumulating counters. ``granularity`` decides the bucket.
METERED_METRICS: dict[str, dict] = {
    "ai_messages": {
        "label": "AI Messages / day",
        "limit_key": "ai_messages_per_day",
        "granularity": "day",
        # Fail closed: a plan that omits the limit gets the free-tier cap,
        # never unlimited AI messages. Operators may tune the default with
        # AI_DAILY_MESSAGE_CAP; a plan's explicit limit still wins.
        "default_limit": 100,
        "default_env": "AI_DAILY_MESSAGE_CAP",
    },
    "ai_tokens": {
        "label": "AI Tokens / month",
        "limit_key": "ai_tokens_per_month",
        "granularity": "month",
        # Fail closed like ai_messages: a plan that omits the limit gets the
        # free-tier allowance, never unbounded model spend. Paid plans that
        # intend no token cap set ai_tokens_per_month=-1 explicitly.
        # Operators may tune the default with AI_MONTHLY_TOKEN_CAP.
        "default_limit": 250000,
        "default_env": "AI_MONTHLY_TOKEN_CAP",
    },
    "workflow_runs": {
        "label": "Workflow Runs / mo",
        "limit_key": None,
        "granularity": "month",
    },
    "api_calls": {"label": "API Calls / mo", "limit_key": None, "granularity": "month"},
    "documents_processed": {
        "label": "Documents Processed / mo",
        "limit_key": None,
        "granularity": "month",
    },
}


def _usd_cap_micro(env_key: str, default_usd: float) -> int:
    """Parse a USD cap env var into micro-USD.

    Invalid or negative values use the default: a mistyped cap must never
    silently become "unlimited" (or, for a negative, a confusing zero that
    looks like an outage). An explicit 0 is honoured and blocks all spend.
    """
    raw = os.environ.get(env_key, "").strip()
    try:
        usd = float(raw) if raw else default_usd
    except ValueError:
        usd = default_usd
    if usd < 0 or not math.isfinite(usd):
        usd = default_usd
    return max(0, int(round(usd * 1_000_000)))


def _env_default_limit(spec: dict) -> int:
    """A metric's default limit, tuned by its env var when one is set.

    Read live (not at import) so console-saved overrides apply on restart
    exactly like other settings, and tests can pin values. Invalid or
    negative values fall back to the code default — never to unlimited.
    An explicit 0 is honoured and blocks the metric entirely.
    """
    env_key = spec.get("default_env")
    default = int(spec.get("default_limit", UNLIMITED))
    if not env_key:
        return default
    raw = os.environ.get(env_key, "").strip()
    if not raw:
        return default
    if spec.get("default_env_usd"):
        return _usd_cap_micro(env_key, default / 1_000_000)
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


# Dollar caps (denial-of-wallet). Estimated spend is reserved before a call
# from catalogue pricing and settled to the actual estimate afterwards.
# Operators tune via AI_DAILY_USD_CAP / AI_MONTHLY_USD_CAP (USD, per org);
# a plan may override with ai_cost_micro_usd_per_day / _per_month limits
# (-1 removes the cap for that plan).
METERED_METRICS["ai_cost_micro_usd_daily"] = {
    "label": "AI Cost (micro-USD) / day",
    "limit_key": "ai_cost_micro_usd_per_day",
    "granularity": "day",
    # Code default $1/day; AI_DAILY_USD_CAP tunes it (read live).
    "default_limit": 1_000_000,
    "default_env": "AI_DAILY_USD_CAP",
    "default_env_usd": True,
}
METERED_METRICS["ai_cost_micro_usd"] = {
    "label": "AI Cost (micro-USD) / month",
    "limit_key": "ai_cost_micro_usd_per_month",
    "granularity": "month",
    # Code default $5/month; AI_MONTHLY_USD_CAP tunes it (read live).
    "default_limit": 5_000_000,
    "default_env": "AI_MONTHLY_USD_CAP",
    "default_env_usd": True,
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def period_key(granularity: str, *, at: Optional[datetime] = None) -> str:
    """Return the bucket key for a metered metric."""
    moment = at or _now()
    if granularity == "month":
        return moment.strftime("%Y-%m")
    return moment.strftime("%Y-%m-%d")  # default: daily


def _limit_for(limits: dict, key: Optional[str]) -> int:
    """Resolve a plan limit. Missing key or -1 => unlimited."""
    if not key:
        return UNLIMITED
    val = limits.get(key, UNLIMITED)
    try:
        return int(val)
    except (TypeError, ValueError):
        return UNLIMITED


# ── plan limits ──────────────────────────────────────────────────────────
async def _plan_for(session: AsyncSession, organization_id: uuid.UUID):
    sub = await billing_service.get_or_create_subscription(session, organization_id)
    return sub.plan


# ── recording metered events ──────────────────────────────────────────────
async def record_usage(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    amount: int = 1,
) -> int:
    """Atomically increment a metered counter; returns the new period total.

    Unknown metrics are ignored (returns 0) so callers can fire-and-forget
    without coupling to the registry. Uses an upsert so concurrent writers
    don't lose increments.
    """
    spec = METERED_METRICS.get(metric)
    if spec is None or amount == 0:
        return 0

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
        )
        .returning(UsageCounter.value)
    )
    result = await session.execute(stmt)
    await session.commit()
    return int(result.scalar_one())


async def _metered_value(
    session: AsyncSession, organization_id: uuid.UUID, metric: str
) -> int:
    spec = METERED_METRICS[metric]
    period = period_key(spec["granularity"])
    val = await session.scalar(
        select(UsageCounter.value).where(
            UsageCounter.organization_id == organization_id,
            UsageCounter.metric == metric,
            UsageCounter.period == period,
        )
    )
    return int(val or 0)


async def _resource_count(
    session: AsyncSession, organization_id: uuid.UUID, metric: str
) -> int:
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
    # For members, only count active seats.
    if model is OrganizationMember:
        stmt = stmt.where(OrganizationMember.status == MemberStatus.active)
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
) -> dict:
    """Return whether ``amount`` more of ``metric`` is within the plan quota.

    Unknown metrics are treated as unlimited (allowed) so callers stay
    decoupled. ``remaining`` is ``None`` for unlimited metrics.
    """
    plan = await _plan_for(session, organization_id)
    limits = plan.limits or {}

    if metric in RESOURCE_METRICS:
        limit = _limit_for(limits, RESOURCE_METRICS[metric]["limit_key"])
        used = await _resource_count(session, organization_id, metric)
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


async def enforce_quota(
    session: AsyncSession,
    organization_id: uuid.UUID,
    metric: str,
    amount: int = 1,
) -> None:
    """Raise HTTP 402 if granting ``amount`` more of ``metric`` exceeds quota."""
    check = await check_quota(session, organization_id, metric, amount)
    if not check["allowed"]:
        label = (RESOURCE_METRICS.get(metric) or METERED_METRICS.get(metric) or {}).get(
            "label", metric
        )
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Plan limit reached for '{label}' "
                f"({check['used']}/{check['limit']}). Upgrade your plan to continue."
            ),
        )


def _metered_limit(limits: dict, spec: dict) -> int:
    """A plan's explicit limit, else the metric's default, else unlimited.

    A default is never allowed to exceed the plan's monthly AI token allowance:
    a daily cap larger than the monthly allowance could never be the limit that
    applies first, so it would do nothing.
    """
    if spec["limit_key"] in limits:
        return _limit_for(limits, spec["limit_key"])
    default = _env_default_limit(spec)
    if spec.get("cap_default_at_monthly") and default != UNLIMITED:
        monthly = _limit_for(limits, METERED_METRICS["ai_tokens"]["limit_key"])
        if monthly != UNLIMITED:
            return min(default, monthly)
    return default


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


# ── whole-call AI reservation (message + tokens + dollars) ─────────────────
@dataclass
class AIReservation:
    """What was reserved for one model call, so it can be settled/refunded."""

    organization_id: uuid.UUID
    model: str
    token_estimate: int
    cost_micro_reserved: int
    counted_message: bool = True


def estimate_prompt_tokens(messages) -> int:
    """Rough prompt-token estimate: ~4 chars per token plus per-message slack."""
    total = 0
    for m in messages or []:
        content = getattr(m, "content", None)
        if content is None and isinstance(m, dict):
            content = m.get("content")
        total += len(str(content or "")) // 4 + 4
    return max(1, total)


def estimate_cost_micro(model: str, prompt_tokens: int, max_output_tokens: int) -> int:
    """Worst-case catalogue cost of a call, in micro-USD (rounded up)."""
    from app.core.model_catalogue import cost_for

    usd = cost_for(model, max(0, prompt_tokens), max(0, max_output_tokens))
    return max(1, math.ceil(usd * 1_000_000))


async def reserve_ai_call(
    session: AsyncSession,
    organization_id: uuid.UUID,
    *,
    model: str,
    prompt_tokens: int,
    max_output_tokens: int,
    count_message: bool = True,
) -> Optional[AIReservation]:
    """Reserve one AI call against every org cap before any paid request.

    Checks, in order: the daily ``ai_messages_per_day`` cap (unless
    ``count_message`` is False for auxiliary calls such as title generation),
    the daily + monthly token caps, and the daily + monthly USD caps.
    Returns ``None`` — having changed no counter — when any cap refuses.
    """
    token_estimate = max(1, int(prompt_tokens) + int(max_output_tokens))
    cost_micro = estimate_cost_micro(model, prompt_tokens, max_output_tokens)

    if count_message and not await reserve_metered(
        session, organization_id, "ai_messages", 1
    ):
        return None
    if not await reserve_ai_tokens(session, organization_id, token_estimate):
        if count_message:
            await settle_metered(session, organization_id, "ai_messages", 1, 0)
        return None
    for metric in ("ai_cost_micro_usd_daily", "ai_cost_micro_usd"):
        if not await reserve_metered(session, organization_id, metric, cost_micro):
            # Refund everything reserved so far; a refused call costs nothing.
            await settle_ai_tokens(session, organization_id, token_estimate, 0)
            if metric == "ai_cost_micro_usd":
                await settle_metered(
                    session, organization_id, "ai_cost_micro_usd_daily", cost_micro, 0
                )
            if count_message:
                await settle_metered(session, organization_id, "ai_messages", 1, 0)
            return None
    return AIReservation(
        organization_id=organization_id,
        model=model,
        token_estimate=token_estimate,
        cost_micro_reserved=cost_micro,
        counted_message=count_message,
    )


async def settle_ai_call(
    session: AsyncSession,
    reservation: AIReservation,
    *,
    actual_tokens: int,
    actual_prompt_tokens: Optional[int] = None,
    actual_completion_tokens: Optional[int] = None,
) -> None:
    """Settle a reservation to real usage after a successful call.

    Token counters settle to ``actual_tokens``. Dollar counters settle to the
    catalogue cost of the actual prompt/completion split when known, and
    otherwise keep the (conservative) reserved estimate.
    """
    await settle_ai_tokens(
        session, reservation.organization_id, reservation.token_estimate, actual_tokens
    )
    if actual_prompt_tokens is not None and actual_completion_tokens is not None:
        from app.core.model_catalogue import cost_for

        actual_micro = max(
            0,
            math.ceil(
                cost_for(
                    reservation.model,
                    int(actual_prompt_tokens),
                    int(actual_completion_tokens),
                )
                * 1_000_000
            ),
        )
        for metric in ("ai_cost_micro_usd_daily", "ai_cost_micro_usd"):
            await settle_metered(
                session,
                reservation.organization_id,
                metric,
                reservation.cost_micro_reserved,
                actual_micro,
            )


async def refund_ai_call(session: AsyncSession, reservation: AIReservation) -> None:
    """Refund a reservation in full (the provider call never succeeded)."""
    await settle_ai_tokens(
        session, reservation.organization_id, reservation.token_estimate, 0
    )
    for metric in ("ai_cost_micro_usd_daily", "ai_cost_micro_usd"):
        await settle_metered(
            session,
            reservation.organization_id,
            metric,
            reservation.cost_micro_reserved,
            0,
        )
    if reservation.counted_message:
        await settle_metered(session, reservation.organization_id, "ai_messages", 1, 0)


def settle_from_response(reservation: AIReservation, resp) -> dict:
    """Settle kwargs extracted from a provider response's usage block."""
    usage = getattr(resp, "usage", None)
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion = int(getattr(usage, "completion_tokens", 0) or 0)
    total = int(getattr(usage, "total_tokens", 0) or 0) or (prompt + completion)
    return {
        "actual_tokens": total or reservation.token_estimate,
        "actual_prompt_tokens": prompt if (prompt or completion) else None,
        "actual_completion_tokens": completion if (prompt or completion) else None,
    }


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
    """Unconditionally add ``amount`` to an arbitrary counter bucket."""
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
            value=amount,
        )
        .on_conflict_do_update(
            constraint="uq_usage_counters_org_metric_period",
            set_={"value": UsageCounter.value + amount, "updated_at": _now()},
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
        calls = cache.increment(f"calls:{day}", ttl_seconds=2 * 24 * 3600)
        if calls > max_calls:
            return False
        used = int(cache.get(f"tokens:{day}") or 0)
        if used + estimate > max_tokens:
            return False
        cache.set(f"tokens:{day}", used + estimate, ttl_seconds=2 * 24 * 3600)
        return True
    except Exception as e:  # noqa: BLE001 — fail closed, never spend uncounted
        log.warning("platform AI cap unavailable (%s); refusing call", type(e).__name__)
        return False
