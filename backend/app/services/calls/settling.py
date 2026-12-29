"""Settling inbound calls: replace the admission reservation with actuals.

Admission (``app.services.calls.guardrails.admit_inbound_call``) reserves the
maximum call length against the organization's minute and spend caps before
the greeting is served, because the real length is unknown at that point.
When the provider's call-end status callback reports the actual duration,
:func:`settle_inbound_call` records it on the same metering row. From then
on the caps count the actual billed minutes (duration rounded up, the same
rounding outbound attempts get): a short call frees the unused headroom, and
a call that ran past its reservation counts the overage in full — it is
recorded honestly, never clipped to the reservation or to the cap.

Settling lives apart from ``guardrails`` because it is the other half of the
metering lifecycle: guardrails decide whether a call may start or continue,
settling only reconciles a call that has already ended. It therefore never
consults the enable switch, kill switch or caps — turning calling off must
not stop finished calls from being reconciled — and it can never admit,
extend or refuse a call.

Fail-closed rules, mirroring admission:

- an unknown provider call id, an organization mismatch, a non-final or
  unrecognised call status, a negative or absurd duration, or an invalid
  cost raise :class:`SettlementError` and write nothing, so the reservation
  keeps counting in full;
- settling is idempotent: repeating the same final status and duration (and
  the same cost, when one is supplied) returns the recorded settlement
  unchanged, so retried callbacks cannot double-count;
- a repeat that disagrees with the recorded settlement is refused rather
  than silently overwriting it — the first final report stands and the
  disagreement is logged for an operator.

Cost: a provider-reported cost is stored as reported. Without one, the cost
is the actual billed minutes priced at the configured estimated all-in rate
(``VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR``, the same rate the spend
cap is priced with) and marked ``estimated_rate`` so it is never mistaken
for a provider figure. When no rate is configured the cost stays null and
only duration and minutes settle; no rate is ever invented here.

The caller owns the transaction, like the outbound status recorder: this
function flushes but does not commit.
"""

from __future__ import annotations

import logging
import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional, Union

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.call_campaign import InboundCallUsage
from app.services.calls import guardrails

log = logging.getLogger("app.calls.settling")

#: Provider call statuses that mean the call has ended. Mirrors the outbound
#: campaign recorder so both directions agree on what "final" means.
FINAL_CALL_STATUSES = frozenset(
    {"completed", "busy", "no-answer", "failed", "canceled"}
)
#: Known provider statuses for a call that has not ended yet.
_NON_FINAL_CALL_STATUSES = frozenset({"queued", "initiated", "ringing", "in-progress"})
#: A reported duration past a day is a data error, not a call: refuse it and
#: keep the reservation counting rather than recording nonsense actuals.
MAX_SETTLE_DURATION_SECONDS = 24 * 60 * 60
_CENT = Decimal("0.01")


class SettlementError(Exception):
    """Settling was refused; nothing was written. ``reason`` is a stable code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class SettlementResult:
    """Outcome of one settle call, whether newly recorded or already present."""

    already_settled: bool
    organization_id: uuid.UUID
    call_status: str
    reserved_minutes: int
    actual_duration_seconds: int
    actual_minutes: int
    settled_cost_inr: Optional[Decimal]
    cost_source: Optional[str]
    settled_at: datetime

    @property
    def released_minutes(self) -> int:
        """Reserved minutes the actual call did not use, freed for the caps."""
        return max(0, self.reserved_minutes - self.actual_minutes)

    @property
    def overage_minutes(self) -> int:
        """Actual minutes past the reservation, counted against the caps."""
        return max(0, self.actual_minutes - self.reserved_minutes)


def _validate_duration(actual_duration_seconds: object) -> int:
    if isinstance(actual_duration_seconds, bool) or not isinstance(
        actual_duration_seconds, int
    ):
        raise SettlementError("invalid_duration")
    if not 0 <= actual_duration_seconds <= MAX_SETTLE_DURATION_SECONDS:
        raise SettlementError("invalid_duration")
    return actual_duration_seconds


def _validate_status(call_status: object) -> str:
    status = call_status.strip().lower() if isinstance(call_status, str) else ""
    if status in FINAL_CALL_STATUSES:
        return status
    if status in _NON_FINAL_CALL_STATUSES:
        raise SettlementError("call_not_ended")
    raise SettlementError("unknown_status")


def _validate_cost(
    actual_cost_inr: Optional[Union[Decimal, int, str]],
) -> Optional[Decimal]:
    if actual_cost_inr is None:
        return None
    if isinstance(actual_cost_inr, bool) or isinstance(actual_cost_inr, float):
        raise SettlementError("invalid_cost")
    try:
        cost = Decimal(actual_cost_inr)
    except (InvalidOperation, ValueError, TypeError):
        raise SettlementError("invalid_cost") from None
    if not cost.is_finite() or cost < 0:
        raise SettlementError("invalid_cost")
    return cost.quantize(_CENT)


def _result(row: InboundCallUsage, *, already_settled: bool) -> SettlementResult:
    # Settled rows always carry these (enforced by the table check constraint
    # and by the only writer, this module).
    assert row.call_status is not None
    assert row.actual_duration_seconds is not None
    assert row.actual_minutes is not None
    assert row.settled_at is not None
    return SettlementResult(
        already_settled=already_settled,
        organization_id=row.organization_id,
        call_status=row.call_status,
        reserved_minutes=row.reserved_minutes,
        actual_duration_seconds=row.actual_duration_seconds,
        actual_minutes=row.actual_minutes,
        settled_cost_inr=row.settled_cost_inr,
        cost_source=row.cost_source,
        settled_at=row.settled_at,
    )


async def settle_inbound_call(
    session: AsyncSession,
    *,
    call_sid: str,
    actual_duration_seconds: int,
    call_status: str = "completed",
    actual_cost_inr: Optional[Union[Decimal, int, str]] = None,
    organization_id: Optional[uuid.UUID] = None,
    now: Optional[datetime] = None,
) -> SettlementResult:
    """Record the actual duration/cost of one ended inbound call. No commit.

    Raises :class:`SettlementError` (writing nothing) for a missing metering
    row, an organization mismatch, a non-final or unknown status, an invalid
    duration or cost, or a repeat that conflicts with the recorded
    settlement. A repeat carrying the same final values returns the recorded
    settlement with ``already_settled=True``.
    """
    sid = call_sid.strip() if isinstance(call_sid, str) else ""
    if not sid or len(sid) > 64:
        raise SettlementError("invalid_call_sid")
    duration = _validate_duration(actual_duration_seconds)
    status = _validate_status(call_status)
    provider_cost = _validate_cost(actual_cost_inr)

    # Lock the metering row so concurrent retried callbacks serialise: the
    # second one observes the first settlement instead of racing it.
    row = await session.scalar(
        select(InboundCallUsage)
        .where(InboundCallUsage.twilio_call_sid == sid)
        .with_for_update()
    )
    if row is None:
        log.info("inbound_settle_refused reason=usage_not_found")
        raise SettlementError("usage_not_found")
    if organization_id is not None and row.organization_id != organization_id:
        log.info(
            "inbound_settle_refused org=%s reason=organization_mismatch",
            organization_id,
        )
        raise SettlementError("organization_mismatch")

    if row.settled_at is not None:
        same = (
            row.call_status == status
            and row.actual_duration_seconds == duration
            and (
                provider_cost is None
                or (
                    row.cost_source == "provider"
                    and row.settled_cost_inr == provider_cost
                )
            )
        )
        if not same:
            log.warning(
                "inbound_settle_refused org=%s reason=settlement_conflict",
                row.organization_id,
            )
            raise SettlementError("settlement_conflict")
        return _result(row, already_settled=True)

    actual_minutes = math.ceil(duration / 60) if duration > 0 else 0
    if provider_cost is not None:
        settled_cost: Optional[Decimal] = provider_cost
        cost_source: Optional[str] = "provider"
    else:
        rate = guardrails.load_guardrails().estimated_cost_per_minute_inr
        if rate is not None:
            settled_cost = (Decimal(actual_minutes) * rate).quantize(_CENT)
            cost_source = "estimated_rate"
        else:
            # No configured rate: settle duration and minutes only.
            settled_cost = None
            cost_source = None

    settled_at = now or datetime.now(timezone.utc)
    if settled_at.tzinfo is None:
        settled_at = settled_at.replace(tzinfo=timezone.utc)

    row.actual_duration_seconds = duration
    row.actual_minutes = actual_minutes
    row.settled_cost_inr = settled_cost
    row.cost_source = cost_source
    row.call_status = status
    row.settled_at = settled_at
    await session.flush()
    result = _result(row, already_settled=False)
    log.info(
        "inbound_call_settled org=%s reserved_minutes=%s actual_minutes=%s "
        "released_minutes=%s overage_minutes=%s cost_source=%s",
        row.organization_id,
        result.reserved_minutes,
        result.actual_minutes,
        result.released_minutes,
        result.overage_minutes,
        cost_source or "none",
    )
    return result
