"""Usage service: whole-call AI reservations."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.usage_service.common import METERED_METRICS, _now, period_key
from app.services.usage_service.reservations import (
    reserve_metered,
    settle_metered,
    reserve_ai_tokens,
    settle_ai_tokens,
)


# ── whole-call AI reservation (message + tokens + dollars) ─────────────────
@dataclass
class AIReservation:
    """What was reserved for one model call, so it can be settled/refunded."""

    organization_id: uuid.UUID
    model: str
    token_estimate: int
    cost_micro_reserved: int
    counted_message: bool = True
    #: Bucket key per metric, captured at reserve time. Settlement and
    #: refunds land in these buckets even after a day/month rollover, so
    #: they never debit or credit the new period for the old period's call.
    periods: dict[str, str] = field(default_factory=dict)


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
    # Capture every bucket at one instant, before reserving, and pin each
    # reservation to it: a call starting just before midnight/month-end
    # must settle into the period it reserved from.
    reserved_at = _now()
    periods = {
        metric: period_key(METERED_METRICS[metric]["granularity"], at=reserved_at)
        for metric in (
            "ai_messages",
            "ai_tokens_daily",
            "ai_tokens",
            "ai_cost_micro_usd_daily",
            "ai_cost_micro_usd",
        )
    }

    if count_message and not await reserve_metered(
        session, organization_id, "ai_messages", 1, period=periods["ai_messages"]
    ):
        return None
    if not await reserve_ai_tokens(
        session, organization_id, token_estimate, periods=periods
    ):
        if count_message:
            await settle_metered(
                session,
                organization_id,
                "ai_messages",
                1,
                0,
                period=periods["ai_messages"],
            )
        return None
    for metric in ("ai_cost_micro_usd_daily", "ai_cost_micro_usd"):
        if not await reserve_metered(
            session, organization_id, metric, cost_micro, period=periods[metric]
        ):
            # Refund everything reserved so far; a refused call costs nothing.
            await settle_ai_tokens(
                session, organization_id, token_estimate, 0, periods=periods
            )
            if metric == "ai_cost_micro_usd":
                await settle_metered(
                    session,
                    organization_id,
                    "ai_cost_micro_usd_daily",
                    cost_micro,
                    0,
                    period=periods["ai_cost_micro_usd_daily"],
                )
            if count_message:
                await settle_metered(
                    session,
                    organization_id,
                    "ai_messages",
                    1,
                    0,
                    period=periods["ai_messages"],
                )
            return None
    return AIReservation(
        organization_id=organization_id,
        model=model,
        token_estimate=token_estimate,
        cost_micro_reserved=cost_micro,
        counted_message=count_message,
        periods=periods,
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
        session,
        reservation.organization_id,
        reservation.token_estimate,
        actual_tokens,
        periods=reservation.periods,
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
                period=reservation.periods.get(metric),
            )


async def refund_ai_call(session: AsyncSession, reservation: AIReservation) -> None:
    """Refund a reservation in full (the provider call never succeeded)."""
    await settle_ai_tokens(
        session,
        reservation.organization_id,
        reservation.token_estimate,
        0,
        periods=reservation.periods,
    )
    for metric in ("ai_cost_micro_usd_daily", "ai_cost_micro_usd"):
        await settle_metered(
            session,
            reservation.organization_id,
            metric,
            reservation.cost_micro_reserved,
            0,
            period=reservation.periods.get(metric),
        )
    if reservation.counted_message:
        await settle_metered(
            session,
            reservation.organization_id,
            "ai_messages",
            1,
            0,
            period=reservation.periods.get("ai_messages"),
        )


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
