"""Opt-in daily results report email for business owners.

Off by default. An owner/admin turns it on through
``PUT /api/analytics/daily-report/settings``; the worker then emails
yesterday's counts-only report (see :mod:`daily_report`) to the
organization's active owners/admins once the local clock in the chosen
timezone reaches 08:00.

Delivery is honest and idempotent: a send counts only when a mail
provider accepted it, each (organization, report date, address) send
carries a stable idempotency key, and addresses already sent for a date
are recorded in the organization's settings so a worker restart or a
retry pass never re-emails them. Failed addresses stay pending and are
retried on the next pass that day. No visitor names, contact details or
message text are ever included.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.log_redaction import redact_email
from app.database.models.organization import Organization
from app.services import email_service
from app.services.analytics_service.daily_report import (
    DEFAULT_TIMEZONE,
    _resolve_timezone,
    daily_report,
)
from app.services.notifications import org_admin_recipients

log = logging.getLogger("app.daily_report_email")

SETTINGS_KEY = "daily_report_email"
SEND_HOUR_LOCAL = 8
_KEEP_SENT_DAYS = 7


def _settings(org: Organization) -> dict:
    raw = (org.settings or {}).get(SETTINGS_KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def public_settings(org: Organization) -> dict:
    """The owner-visible settings; internal send bookkeeping stays hidden."""
    current = _settings(org)
    return {
        "enabled": bool(current.get("enabled")),
        "timezone": current.get("timezone") or DEFAULT_TIMEZONE,
        "send_hour_local": SEND_HOUR_LOCAL,
        # Honest state: enabled with no mail provider configured sends
        # nothing, and the owner should be able to see that.
        "delivery_configured": email_service.delivery_configured(),
    }


def _store(org: Organization, values: dict) -> None:
    settings = dict(org.settings or {})
    settings[SETTINGS_KEY] = values
    org.settings = settings
    try:
        flag_modified(org, "settings")
    except AttributeError:  # plain test doubles have no ORM state
        pass


async def _get_org(session: AsyncSession, org_id: uuid.UUID) -> Organization | None:
    return await session.scalar(
        select(Organization)
        .where(Organization.id == org_id)
        .where(Organization.deleted_at.is_(None))
    )


async def get_daily_report_settings(
    session: AsyncSession, org_id: uuid.UUID
) -> dict | None:
    org = await _get_org(session, org_id)
    return public_settings(org) if org is not None else None


async def update_daily_report_settings(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    enabled: bool,
    timezone_name: str,
) -> dict | None:
    """Turn the daily email on/off. Raises ValueError for a bad timezone."""
    _resolve_timezone(timezone_name)
    org = await _get_org(session, org_id)
    if org is None:
        return None
    current = _settings(org)
    current["enabled"] = bool(enabled)
    current["timezone"] = timezone_name
    _store(org, current)
    await session.commit()
    return public_settings(org)


def due_report_date(now_utc: datetime, tz: ZoneInfo) -> date | None:
    """Yesterday's date once it is 08:00 local, else None (not due yet)."""
    local = now_utc.astimezone(tz)
    if local.hour < SEND_HOUR_LOCAL:
        return None
    return local.date() - timedelta(days=1)


def _prune_sent(sent: dict, today: date) -> dict:
    cutoff = (today - timedelta(days=_KEEP_SENT_DAYS)).isoformat()
    return {day: addrs for day, addrs in sent.items() if day >= cutoff}


async def _deliver_for_org(
    session: AsyncSession, org: Organization, moment: datetime, counts: dict
) -> None:
    """One organization's due report; raises on unexpected failure."""
    current = _settings(org)
    if not current.get("enabled"):
        return
    timezone_name = current.get("timezone") or DEFAULT_TIMEZONE
    try:
        tz = _resolve_timezone(timezone_name)
    except ValueError:
        counts["failed"] += 1
        log.warning("daily_report_email_bad_timezone org=%s", org.id)
        return
    report_day = due_report_date(moment, tz)
    if report_day is None:
        counts["skipped"] += 1
        return

    sent_map = dict(current.get("sent") or {})
    already = set(sent_map.get(report_day.isoformat()) or [])
    already_lower = {address.lower() for address in already}
    recipients = await org_admin_recipients(session, org.id)
    if not recipients:
        counts["no_recipients"] += 1
        return
    pending = [
        address for address in recipients if address.lower() not in already_lower
    ]
    if not pending:
        counts["skipped"] += 1
        return

    report = await daily_report(
        session, org.id, day=report_day, timezone_name=timezone_name
    )
    day_counts = report["counts"]
    context = {
        "business_name": org.name,
        "date": report["date"],
        "summary": report["summary"],
        "conversations": day_counts["conversations"],
        "answers_sent": day_counts["answers_sent"],
        "qualified_conversations": day_counts["qualified_conversations"],
        "leads_captured": day_counts["leads_captured"],
        "needs_person": day_counts["needs_person"],
        "open_needs_person": report["open_needs_person"],
    }
    for address in pending:
        ok = await asyncio.to_thread(
            email_service.send_email,
            to=address,
            subject=f"Your OraOne results for {report['date']}",
            template="daily_report.html",
            preheader=report["summary"],
            context=context,
            idempotency_key=(
                f"daily-report:{org.id}:{report_day.isoformat()}:{address}"
            ),
        )
        if ok:
            already.add(address)
            counts["sent"] += 1
        else:
            counts["failed"] += 1
            log.warning(
                "daily_report_email_failed org=%s to=%s",
                org.id,
                redact_email(address),
            )
    if already:
        sent_map[report_day.isoformat()] = sorted(already)
        current["sent"] = _prune_sent(sent_map, moment.astimezone(tz).date())
        _store(org, current)


async def deliver_due_daily_reports(
    session: AsyncSession, *, now: datetime | None = None
) -> dict:
    """One worker pass: email every opted-in org whose report is due.

    The caller commits. Counts say exactly what happened; ``sent`` is
    provider acceptances only. Each organization runs in its own
    savepoint: one organization's failure (bad data, a provider error
    raised instead of returned) is counted and logged, and never blocks
    the remaining organizations or rolls back their send bookkeeping.
    """
    counts = {"sent": 0, "failed": 0, "skipped": 0, "no_recipients": 0}
    if not email_service.delivery_configured():
        counts["skipped"] = 1
        log.info("daily_report_email_skipped reason=mail_not_configured")
        return counts

    moment = now or datetime.now(timezone.utc)
    orgs = (
        (
            await session.execute(
                select(Organization).where(Organization.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    )
    for org in orgs:
        try:
            async with session.begin_nested():
                await _deliver_for_org(session, org, moment, counts)
        except Exception:  # noqa: BLE001 - one org must not block the rest
            counts["failed"] += 1
            log.exception("daily_report_email_org_failed org=%s", org.id)
    return counts
