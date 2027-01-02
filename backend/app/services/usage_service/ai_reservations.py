"""Usage service: whole-call AI reservations."""

from __future__ import annotations

import logging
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

log = logging.getLogger("app.usage")


# ── whole-call AI reservation (message + tokens + dollars) ─────────────────
@dataclass
class AIReservation:
    """What was reserved for one model call, so it can be settled/refunded."""

    organization_id: uuid.UUID
    model: str
    token_estimate: int
    cost_micro_reserved: int
    counted_message: bool = True
    #: Caller label for a call that produces no reply message (title,
    #: embeddings, workflow, …). When set, settlement records one
    #: ``ai_auxiliary_calls`` row so the spend is attributable in the
    #: Super Admin console; reply paths leave it ``None`` because
    #: their cost is stored on the message row.
    purpose: Optional[str] = None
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
    purpose: Optional[str] = None,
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
        purpose=_clean_purpose(purpose),
        periods=periods,
    )


def _clean_purpose(purpose: Optional[str]) -> Optional[str]:
    """Normalise a caller purpose label, or ``None`` for reply paths.

    Labels are fixed caller strings, never user content; anything
    outside ``[a-z0-9_]`` is dropped to ``auxiliary`` rather than
    stored, so a stray label cannot smuggle text into the record.
    """
    if not purpose:
        return None
    cleaned = "".join(
        ch if ch.islower() or ch.isdigit() or ch == "_" else "_"
        for ch in str(purpose).strip().lower()
    ).strip("_")[:40]
    return cleaned or "auxiliary"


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

    A reservation with a purpose (no reply message to carry the cost)
    also records one ``ai_auxiliary_calls`` row in the caller's
    transaction, at the same settled micro-USD the counters keep:
    ``recorded`` with a provider token split, ``estimated`` when the
    reserved estimate stands. A refund records nothing.
    """
    await settle_ai_tokens(
        session,
        reservation.organization_id,
        reservation.token_estimate,
        actual_tokens,
        periods=reservation.periods,
    )
    actual_micro = reservation.cost_micro_reserved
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
    if reservation.purpose:
        from app.database.models.ai_auxiliary_call import AiAuxiliaryCall

        has_split = (
            actual_prompt_tokens is not None and actual_completion_tokens is not None
        )
        # Best-effort observability in a savepoint: the provider call
        # already happened and the counters are settled, so a failed
        # record (for example before migration 0102 is applied) must
        # not break the caller's flow or poison its transaction. The
        # failure is logged with the purpose only.
        try:
            async with session.begin_nested():
                session.add(
                    AiAuxiliaryCall(
                        organization_id=reservation.organization_id,
                        purpose=reservation.purpose,
                        model=(reservation.model or "")[:160],
                        prompt_tokens=(
                            int(actual_prompt_tokens)
                            if actual_prompt_tokens is not None
                            and actual_completion_tokens is not None
                            else None
                        ),
                        completion_tokens=(
                            int(actual_completion_tokens)
                            if actual_prompt_tokens is not None
                            and actual_completion_tokens is not None
                            else None
                        ),
                        total_tokens=max(0, int(actual_tokens)),
                        cost_micro_usd=actual_micro,
                        cost_status="recorded" if has_split else "estimated",
                    )
                )
                await session.flush()
        except Exception as exc:  # noqa: BLE001 - see comment above
            log.warning(
                "auxiliary ai cost record failed purpose=%s error=%s",
                reservation.purpose,
                type(exc).__name__,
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
