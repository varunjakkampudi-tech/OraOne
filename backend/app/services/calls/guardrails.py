"""Fail-closed guardrails for AI voice calling: enable switch, kill switch, caps.

Calling is OFF by default. A call may be placed or continued only when every
guardrail below is explicitly configured and satisfied:

- ``VOICE_CALLING_ENABLED`` is exactly ``true`` (anything else means off);
- ``VOICE_CALLING_KILL_SWITCH`` is not ``true`` (the kill switch overrides the
  enable switch and stops new calls and in-progress conversations at the next
  speech turn);
- a hard per-organization minute cap
  (``VOICE_CALLING_ORG_MINUTE_CAP``) and a hard per-organization spend cap in
  rupees (``VOICE_CALLING_ORG_SPEND_CAP_INR``) are set to positive values,
  together with the estimated all-in cost per billed minute
  (``VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR``) used to price usage
  against the spend cap. Set the estimate at or above the provider's real
  per-minute cost so the spend cap binds before real spend can pass it;
- usage already recorded for the organization inside the cap window, plus a
  reservation for the longest call that may still start
  (``VOICE_CALLING_MAX_CALL_SECONDS``, enforced at the provider as the call
  time limit), stays within both caps.

Usage is counted from outbound call attempts and inbound metering records:
a finished attempt counts its billed minutes (duration rounded up to whole
minutes), an attempt still in progress counts a full maximum-length
reservation, and a completed attempt with no recorded duration also counts a
full reservation, because its real length is unknown. An answered inbound
call is metered the same way: admission writes a durable record reserving
the maximum call length (see :func:`admit_inbound_call`), and that
reservation counts against both caps until the call-end callback settles
the record to its actual billed minutes (see
``app.services.calls.settling.settle_inbound_call``); a settled record
counts its actual minutes, including any overage past the reservation.
Counting unknown usage at the maximum keeps the caps hard rather than
optimistic.

Settings are read from the process environment on every check, never cached,
so a recreated process with the kill switch set stops calling immediately.
Invalid values (non-numeric, zero, negative, out of range) are treated as
"not configured" and block calling; they never fall back to a permissive
default. The only defaults are the maximum call length (300 seconds) and the
cap window (30 days), both of which only make the caps stricter or bounded.

Logs carry reason codes and organization ids only, never phone numbers.
"""

from __future__ import annotations

import logging
import math
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Mapping, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.call_campaign import (
    AttemptStatus,
    CallAttempt,
    InboundCallUsage,
)
from app.database.models.organization import Organization

log = logging.getLogger("app.calls.guardrails")

DEFAULT_MAX_CALL_SECONDS = 300
MIN_MAX_CALL_SECONDS = 30
MAX_MAX_CALL_SECONDS = 3600
DEFAULT_CAP_WINDOW_DAYS = 30
MAX_CAP_WINDOW_DAYS = 366


@dataclass(frozen=True)
class GuardrailConfig:
    """Parsed guardrail settings. ``problems`` non-empty means calling is blocked."""

    enabled: bool
    kill_switch: bool
    org_minute_cap: Optional[int]
    org_spend_cap_inr: Optional[Decimal]
    estimated_cost_per_minute_inr: Optional[Decimal]
    max_call_seconds: int
    cap_window_days: int
    problems: tuple[str, ...]

    @property
    def reservation_minutes(self) -> int:
        """Minutes reserved for one maximum-length call, rounded up."""
        return math.ceil(self.max_call_seconds / 60)


def _is_true(value: Optional[str]) -> bool:
    return (value or "").strip().lower() == "true"


def _positive_int(raw: Optional[str]) -> Optional[int]:
    try:
        value = int((raw or "").strip())
    except ValueError:
        return None
    return value if value > 0 else None


def _positive_decimal(raw: Optional[str]) -> Optional[Decimal]:
    try:
        value = Decimal((raw or "").strip())
    except InvalidOperation:
        return None
    return value if value.is_finite() and value > 0 else None


def load_guardrails(env: Optional[Mapping[str, str]] = None) -> GuardrailConfig:
    """Parse guardrail settings from ``env`` (the process environment by default).

    Every problem found is listed by setting name so an operator can fix the
    configuration in one pass. The kill switch is reported first because it is
    the deliberate stop.
    """
    source: Mapping[str, str] = os.environ if env is None else env
    problems: list[str] = []

    kill_switch = _is_true(source.get("VOICE_CALLING_KILL_SWITCH"))
    if kill_switch:
        problems.append("VOICE_CALLING_KILL_SWITCH is on")

    enabled = _is_true(source.get("VOICE_CALLING_ENABLED"))
    if not enabled:
        problems.append("VOICE_CALLING_ENABLED is not set to true")

    org_minute_cap = _positive_int(source.get("VOICE_CALLING_ORG_MINUTE_CAP"))
    if org_minute_cap is None:
        problems.append("VOICE_CALLING_ORG_MINUTE_CAP is not set to a positive number")

    org_spend_cap_inr = _positive_decimal(source.get("VOICE_CALLING_ORG_SPEND_CAP_INR"))
    if org_spend_cap_inr is None:
        problems.append(
            "VOICE_CALLING_ORG_SPEND_CAP_INR is not set to a positive amount"
        )

    estimated_cost = _positive_decimal(
        source.get("VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR")
    )
    if estimated_cost is None:
        problems.append(
            "VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR is not set to a positive amount"
        )

    raw_max_call = (source.get("VOICE_CALLING_MAX_CALL_SECONDS") or "").strip()
    if raw_max_call:
        parsed_max_call = _positive_int(raw_max_call)
        if (
            parsed_max_call is None
            or not MIN_MAX_CALL_SECONDS <= parsed_max_call <= MAX_MAX_CALL_SECONDS
        ):
            problems.append(
                "VOICE_CALLING_MAX_CALL_SECONDS must be between "
                f"{MIN_MAX_CALL_SECONDS} and {MAX_MAX_CALL_SECONDS}"
            )
            max_call_seconds = DEFAULT_MAX_CALL_SECONDS
        else:
            max_call_seconds = parsed_max_call
    else:
        max_call_seconds = DEFAULT_MAX_CALL_SECONDS

    raw_window = (source.get("VOICE_CALLING_CAP_WINDOW_DAYS") or "").strip()
    if raw_window:
        parsed_window = _positive_int(raw_window)
        if parsed_window is None or parsed_window > MAX_CAP_WINDOW_DAYS:
            problems.append(
                f"VOICE_CALLING_CAP_WINDOW_DAYS must be between 1 and {MAX_CAP_WINDOW_DAYS}"
            )
            cap_window_days = DEFAULT_CAP_WINDOW_DAYS
        else:
            cap_window_days = parsed_window
    else:
        cap_window_days = DEFAULT_CAP_WINDOW_DAYS

    return GuardrailConfig(
        enabled=enabled,
        kill_switch=kill_switch,
        org_minute_cap=org_minute_cap,
        org_spend_cap_inr=org_spend_cap_inr,
        estimated_cost_per_minute_inr=estimated_cost,
        max_call_seconds=max_call_seconds,
        cap_window_days=cap_window_days,
        problems=tuple(problems),
    )


def config_block_reason(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """Operator-facing reason calling is blocked by configuration, or None."""
    config = load_guardrails(env)
    if not config.problems:
        return None
    return "Calling is off: " + "; ".join(config.problems) + "."


def billed_minutes(
    *, status: str, duration_seconds: Optional[int], reservation_minutes: int
) -> int:
    """Minutes one attempt counts against the caps.

    In-progress and unknown-duration completed attempts count a full
    maximum-length reservation; finished attempts with a recorded duration
    count that duration rounded up to whole billed minutes.
    """
    if status == AttemptStatus.calling:
        return reservation_minutes
    if duration_seconds is None:
        return reservation_minutes if status == AttemptStatus.completed else 0
    if duration_seconds <= 0:
        return 0
    return math.ceil(duration_seconds / 60)


def cap_block_reason(
    config: GuardrailConfig, *, used_minutes: int, reserve_minutes: int
) -> Optional[str]:
    """Reason the caps block one more call, or None when it may proceed.

    ``used_minutes`` is usage already counted in the window;
    ``reserve_minutes`` is the longest call that may still start. Both caps
    must hold for the sum, so a call is never started when it could carry the
    organization past either cap.
    """
    if config.problems:
        return "Calling is off: " + "; ".join(config.problems) + "."
    total = used_minutes + reserve_minutes
    # problems is empty here, so every cap value is set.
    assert config.org_minute_cap is not None
    assert config.org_spend_cap_inr is not None
    assert config.estimated_cost_per_minute_inr is not None
    if total > config.org_minute_cap:
        return (
            "The calling minute cap for this organization would be exceeded "
            f"({total} of {config.org_minute_cap} minutes in the cap window)."
        )
    estimated_spend = Decimal(total) * config.estimated_cost_per_minute_inr
    if estimated_spend > config.org_spend_cap_inr:
        return (
            "The calling spend cap for this organization would be exceeded "
            f"(estimated Rs {estimated_spend} of Rs {config.org_spend_cap_inr} "
            "in the cap window)."
        )
    return None


async def org_used_minutes(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    config: GuardrailConfig,
    now: Optional[datetime] = None,
) -> int:
    """Billed/reserved minutes for one organization in the cap window.

    Counts outbound attempts (see :func:`billed_minutes`) plus every inbound
    call admitted in the window: its actual billed minutes once settled,
    otherwise the full maximum-length reservation from admission.
    """
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=config.cap_window_days)
    rows = (
        await session.execute(
            select(CallAttempt.status, CallAttempt.duration_seconds)
            .where(CallAttempt.organization_id == organization_id)
            .where(CallAttempt.attempted_at.is_not(None))
            .where(CallAttempt.attempted_at >= since)
            .where(
                CallAttempt.status.in_(
                    (
                        AttemptStatus.calling,
                        AttemptStatus.completed,
                        AttemptStatus.failed,
                    )
                )
            )
        )
    ).all()
    outbound = sum(
        billed_minutes(
            status=status,
            duration_seconds=duration,
            reservation_minutes=config.reservation_minutes,
        )
        for status, duration in rows
    )
    inbound_rows = (
        await session.execute(
            select(
                func.coalesce(
                    InboundCallUsage.actual_minutes,
                    InboundCallUsage.reserved_minutes,
                )
            )
            .where(InboundCallUsage.organization_id == organization_id)
            .where(InboundCallUsage.started_at >= since)
        )
    ).all()
    return outbound + sum(int(minutes) for (minutes,) in inbound_rows)


async def check_org_caps(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    reserve: bool,
    now: Optional[datetime] = None,
) -> Optional[str]:
    """Full guardrail check for one organization. Returns a block reason or None.

    ``reserve=True`` before placing or answering a call (the new call may run
    to the maximum length); ``reserve=False`` while continuing a call that is
    already counted, so the conversation stops when the caps are reached or
    the kill switch is turned on.
    """
    config = load_guardrails()
    if config.problems:
        log.info(
            "calling_blocked org=%s reason=config problems=%s",
            organization_id,
            len(config.problems),
        )
        return "Calling is off: " + "; ".join(config.problems) + "."
    used = await org_used_minutes(
        session, organization_id=organization_id, config=config, now=now
    )
    reason = cap_block_reason(
        config,
        used_minutes=used,
        reserve_minutes=config.reservation_minutes if reserve else 0,
    )
    if reason is not None:
        log.info(
            "calling_blocked org=%s reason=cap used_minutes=%s",
            organization_id,
            used,
        )
    return reason


async def _inbound_usage_row(
    session: AsyncSession, call_sid: str
) -> Optional[InboundCallUsage]:
    return await session.scalar(
        select(InboundCallUsage).where(InboundCallUsage.twilio_call_sid == call_sid)
    )


async def admit_inbound_call(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    call_sid: str,
    now: Optional[datetime] = None,
) -> Optional[str]:
    """Meter and admit one inbound call, or return the reason it is refused.

    The organization row is locked for the rest of the transaction — the same
    lock outbound dialing takes — so concurrent inbound admissions and
    outbound dials for one organization cannot both pass the cap check
    against the same remaining minutes. A new call is admitted only when
    recorded usage plus a maximum-length reservation fits both caps, and its
    metering record is written in the same transaction. The caller must
    commit before serving the greeting and must refuse the call if the
    commit fails, so an unmetered call is never answered.

    A retried webhook for an already-metered call (same provider call id)
    finds the existing record and is admitted without reserving again,
    provided the caps still hold for recorded usage. A call id metered to a
    different organization is refused outright.
    """
    config = load_guardrails()
    if config.problems:
        log.info(
            "calling_blocked org=%s reason=config problems=%s",
            organization_id,
            len(config.problems),
        )
        return "Calling is off: " + "; ".join(config.problems) + "."
    sid = (call_sid or "").strip()
    if not sid or len(sid) > 64:
        # Without a provider call id the call cannot be metered idempotently.
        log.info("calling_blocked org=%s reason=no_call_sid", organization_id)
        return "Calling is off: the call could not be identified for metering."
    org_locked = await session.scalar(
        select(Organization.id)
        .where(Organization.id == organization_id)
        .with_for_update()
    )
    if org_locked is None:
        log.info("calling_blocked org=%s reason=org_unverified", organization_id)
        return "Calling is off: the organization could not be verified."
    existing = await _inbound_usage_row(session, sid)
    if existing is not None and existing.organization_id != organization_id:
        log.info("calling_blocked org=%s reason=call_sid_org_mismatch", organization_id)
        return "Calling is off: the call could not be verified."
    now = now or datetime.now(timezone.utc)
    used = await org_used_minutes(
        session, organization_id=organization_id, config=config, now=now
    )
    reason = cap_block_reason(
        config,
        used_minutes=used,
        reserve_minutes=0 if existing is not None else config.reservation_minutes,
    )
    if reason is not None:
        log.info(
            "calling_blocked org=%s reason=cap used_minutes=%s inbound=true",
            organization_id,
            used,
        )
        return reason
    if existing is None:
        session.add(
            InboundCallUsage(
                id=uuid.uuid4(),
                organization_id=organization_id,
                twilio_call_sid=sid,
                reserved_minutes=config.reservation_minutes,
                started_at=now,
            )
        )
        await session.flush()
        log.info(
            "inbound_call_metered org=%s reserved_minutes=%s",
            organization_id,
            config.reservation_minutes,
        )
    return None


async def inbound_continuation_block_reason(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    call_sid: str,
    now: Optional[datetime] = None,
) -> Optional[str]:
    """Reason an in-progress inbound call must end at this turn, or None.

    The call must have a metering record from admission — a speech turn for
    a call that was never metered is refused rather than served uncounted —
    it must still be inside the maximum call length its reservation paid
    for, and recorded usage must still fit both caps (the kill switch and
    configuration are re-checked too, so turning either off ends the call).
    """
    config = load_guardrails()
    if config.problems:
        return "Calling is off: " + "; ".join(config.problems) + "."
    sid = (call_sid or "").strip()
    row = await _inbound_usage_row(session, sid) if sid else None
    if row is None or row.organization_id != organization_id:
        log.info("calling_blocked org=%s reason=inbound_unmetered", organization_id)
        return "Calling is off: this call was not metered."
    now = now or datetime.now(timezone.utc)
    started_at = row.started_at
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    if now > started_at + timedelta(seconds=config.max_call_seconds):
        log.info("calling_blocked org=%s reason=inbound_max_length", organization_id)
        return "The maximum call length has been reached."
    used = await org_used_minutes(
        session, organization_id=organization_id, config=config, now=now
    )
    reason = cap_block_reason(config, used_minutes=used, reserve_minutes=0)
    if reason is not None:
        log.info(
            "calling_blocked org=%s reason=cap used_minutes=%s inbound=true",
            organization_id,
            used,
        )
    return reason
