"""Owner notifications for captured leads, booking requests and enquiries.

Best-effort and honest: a notification is reported as sent only when a mail
provider accepted it. When no provider is configured, or no recipient is
known, the call logs a no-op and returns a count dict saying so; the lead /
submission row itself is already stored by the caller, so nothing is lost
and nothing is claimed to have been delivered.

Callers invoke these helpers *after* committing the row they describe, so a
rolled-back transaction never produces an email about data that does not
exist.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.log_redaction import redact_email, scrub_text
from app.database.models.booking_request import BookingRequest
from app.database.models.collaboration import Notification
from app.database.models.lead import Lead
from app.database.models.organization_member import (
    MemberRole,
    MemberStatus,
    OrganizationMember,
)
from app.database.models.user import User, UserStatus
from app.services import email_service
from app.database.rls import service_session, stamp_org_context

log = logging.getLogger("app.notifications")

#: Where website contact-form enquiries are emailed. Unset = stored only.
SUPPORT_NOTIFICATION_ENV = "SUPPORT_NOTIFICATION_EMAIL"

_MESSAGE_CHARS = 1000


async def org_admin_recipients(
    session: AsyncSession, organization_id: uuid.UUID
) -> list[str]:
    """Active owner/admin email addresses for an organization, sorted.

    The user row itself must also be active and not soft-deleted: a
    suspended or deleted account keeps its membership row, and must not
    keep receiving lead contact details or daily reports. Addresses are
    de-duplicated case-insensitively so one mailbox never gets two copies.
    """
    rows = await session.execute(
        select(User.email)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(OrganizationMember.organization_id == organization_id)
        .where(OrganizationMember.status == MemberStatus.active)
        .where(
            or_(
                OrganizationMember.role == MemberRole.owner,
                OrganizationMember.role == MemberRole.admin,
            )
        )
        .where(OrganizationMember.deleted_at.is_(None))
        .where(User.status == UserStatus.active)
        .where(User.deleted_at.is_(None))
    )
    by_lower: dict[str, str] = {}
    for (email,) in rows.all():
        if email and email.strip():
            by_lower.setdefault(email.strip().lower(), email.strip())
    return sorted(by_lower.values(), key=str.lower)


async def org_admin_user_ids(
    session: AsyncSession, organization_id: uuid.UUID
) -> list[uuid.UUID]:
    """Active owner/admin user ids for an organization (in-app recipients).

    Same eligibility rules as :func:`org_admin_recipients`: active
    membership, owner/admin role, active non-deleted user.
    """
    rows = await session.execute(
        select(User.id)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(OrganizationMember.organization_id == organization_id)
        .where(OrganizationMember.status == MemberStatus.active)
        .where(
            or_(
                OrganizationMember.role == MemberRole.owner,
                OrganizationMember.role == MemberRole.admin,
            )
        )
        .where(OrganizationMember.deleted_at.is_(None))
        .where(User.status == UserStatus.active)
        .where(User.deleted_at.is_(None))
    )
    return sorted({row[0] for row in rows.all()}, key=str)


def _record_notification(channel: str, outcome: str) -> None:
    """Measurable notification outcomes; never breaks the alert itself."""
    try:
        from app.services import metrics

        metrics.inc("owner_notifications_total", channel=channel, outcome=outcome)
    except Exception:  # noqa: BLE001 — metrics are best-effort
        pass


async def notify_org_admins_in_app(
    session: AsyncSession,
    organization_id: uuid.UUID,
    *,
    type: str,
    title: str,
    body: Optional[str] = None,
    link: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    exclude_user_id: Optional[uuid.UUID] = None,
) -> int:
    """Create one in-app notification per owner/admin, deduped per resource.

    A repeat call for the same ``(type, resource_type, resource_id)`` —
    a retried background task, an enriched lead re-submit, the escalation
    worker's next pass — creates nothing for admins already notified, so
    in-app alerts are not duplicated per admin per event in normal
    operation (callers are single background tasks / the row-locked
    escalation worker; there is no unique index, so two truly concurrent
    duplicate calls could both insert). Bodies must not carry visitor contact
    details; the linked Studio page shows those under normal permissions.

    Flushes but does not commit: the caller owns the transaction. Returns
    how many notifications were created.
    """
    user_ids = await org_admin_user_ids(session, organization_id)
    if exclude_user_id is not None:
        user_ids = [uid for uid in user_ids if uid != exclude_user_id]
    if not user_ids:
        return 0
    already: set[uuid.UUID] = set()
    if resource_type and resource_id:
        rows = await session.execute(
            select(Notification.user_id)
            .where(Notification.organization_id == organization_id)
            .where(Notification.type == type)
            .where(Notification.resource_type == resource_type)
            .where(Notification.resource_id == resource_id)
            .where(Notification.user_id.in_(user_ids))
        )
        already = {row[0] for row in rows.all()}
    created = 0
    for user_id in user_ids:
        if user_id in already:
            continue
        session.add(
            Notification(
                organization_id=organization_id,
                user_id=user_id,
                type=type,
                title=title[:255],
                body=body,
                link=link,
                resource_type=resource_type,
                resource_id=resource_id,
            )
        )
        created += 1
    if created:
        await session.flush()
        _record_notification("in_app", "created")
    return created


async def in_app_best_effort(session: AsyncSession, organization_id, **kwargs) -> int:
    """In-app alert that must never break the email alert or the caller.

    Runs in a savepoint so a failure rolls back only the notification
    insert — never the caller's transaction, row locks, or the lead /
    booking / escalation row the alert describes.
    """
    try:
        begin_nested = getattr(session, "begin_nested", None)
        if begin_nested is None:
            return await notify_org_admins_in_app(session, organization_id, **kwargs)
        async with begin_nested():
            return await notify_org_admins_in_app(session, organization_id, **kwargs)
    except Exception:  # noqa: BLE001 — email path remains the primary alert
        log.exception("in_app_notify_failed org=%s", organization_id)
        _record_notification("in_app", "failed")
        return 0


#: Owner-alert emails (lead + booking) allowed per organization per hour.
#: A lead flood — spam form submits, a viral post — must not turn into an
#: unbounded email flood to every admin; the leads themselves are stored
#: and in-app notifications are not throttled, so nothing is lost when the
#: email cap bites. Escalation (unanswered-question) email is exempt: it
#: is already deduped per conversation and retried with backoff, and
#: delaying it would hide a waiting visitor. ``0`` disables the cap.
OWNER_ALERT_EMAIL_LIMIT_ENV = "OWNER_ALERT_EMAIL_LIMIT_PER_HOUR"
_DEFAULT_OWNER_ALERT_EMAIL_LIMIT = 60


def _owner_email_throttle_allows(organization_id: uuid.UUID, count: int) -> bool:
    """Reserve ``count`` owner-alert email slots for this org/hour.

    All-or-nothing: either every pending admin is emailed or none is, so
    coverage never depends on recipient ordering. Fails OPEN when the
    shared cache is unreachable — losing an alert is worse than sending
    one extra — and counts the bypass so the outage stays measurable.
    """
    raw = os.environ.get(OWNER_ALERT_EMAIL_LIMIT_ENV, "")
    try:
        limit = int(raw) if str(raw).strip() != "" else _DEFAULT_OWNER_ALERT_EMAIL_LIMIT
    except (TypeError, ValueError):
        limit = _DEFAULT_OWNER_ALERT_EMAIL_LIMIT
    if limit <= 0 or count <= 0:
        return True
    try:
        from app.services.cache import get_shared_cache

        cache = get_shared_cache("notify-throttle")
        hour_bucket = int(time.time() // 3600)
        key = f"owner-email:{organization_id}:{hour_bucket}"
        used = cache.increment_by(key, count, ttl_seconds=3660)
        if used > limit:
            cache.increment_by(key, -count, ttl_seconds=3660)
            _record_notification("email", "throttled")
            log.warning(
                "owner_alert_email_throttled org=%s limit_per_hour=%s",
                organization_id,
                limit,
            )
            return False
        return True
    except Exception:  # noqa: BLE001 — fail open, alert beats throttle
        _record_notification("email", "throttle_bypass_cache_error")
        log.warning("owner_alert_throttle_unavailable org=%s", organization_id)
        return True


def _contact_line(*parts: Optional[str]) -> str:
    return " / ".join(part.strip() for part in parts if part and part.strip())


async def notify_lead_captured(session: AsyncSession, lead: Lead) -> dict:
    """Email the org's owners/admins about a captured lead, once per address.

    Only leads carrying a way to reply (email or phone) are announced; an
    anonymous chat lead would be noise. Addresses already notified for this
    lead (recorded in ``lead.extra``) are skipped, so a lead-form submit
    that enriches an earlier chat lead announces once, and a repeat submit
    does not re-email the team. Returns counts; ``sent`` is the number of
    providers acceptances, never an assumption.
    """
    counts = {"sent": 0, "failed": 0, "skipped": 0, "no_recipients": 0}
    if not (lead.email or lead.phone):
        counts["skipped"] = 1
        log.info("lead_notify_skipped lead=%s reason=no_contact", lead.id)
        return counts
    # In-app first: it works with no mail provider configured, and is
    # deduped per lead, so the team sees the lead in Studio either way.
    in_app_created = await in_app_best_effort(
        session,
        lead.organization_id,
        type="lead_captured",
        title="New lead captured",
        body="A visitor shared their contact details. Open Leads to follow up.",
        link="/studio/leads",
        resource_type="lead",
        resource_id=str(lead.id),
    )
    if not email_service.delivery_configured():
        counts["skipped"] = 1
        log.info("lead_notify_skipped lead=%s reason=mail_not_configured", lead.id)
        if in_app_created:
            await session.commit()
        return counts

    recipients = await org_admin_recipients(session, lead.organization_id)
    if not recipients:
        counts["no_recipients"] = 1
        log.warning("lead_notify_no_recipients lead=%s", lead.id)
        if in_app_created:
            await session.commit()
        return counts

    extra = dict(lead.extra or {})
    already = set(extra.get("owner_notified_addresses") or [])
    pending = [address for address in recipients if address not in already]
    if not pending:
        counts["skipped"] = 1
        if in_app_created:
            await session.commit()
        return counts
    if not _owner_email_throttle_allows(lead.organization_id, len(pending)):
        # Lead + in-app alert are stored; only the email is held back.
        counts["skipped"] = 1
        log.info("lead_notify_skipped lead=%s reason=email_throttled", lead.id)
        if in_app_created:
            await session.commit()
        return counts

    context = {
        "source": lead.source or "chat",
        "contact": _contact_line(lead.name, lead.email, lead.phone, lead.company)
        or "Contact details in the leads list.",
        "message": scrub_text(lead.message or lead.intent or "", limit=_MESSAGE_CHARS)
        or "No message was included.",
    }
    for address in pending:
        ok = await asyncio.to_thread(
            email_service.send_email,
            to=address,
            subject="New lead captured in OraOne",
            template="lead_alert.html",
            preheader="A visitor shared their contact details.",
            context=context,
            idempotency_key=f"lead:{lead.id}:{address}",
        )
        if ok:
            already.add(address)
            counts["sent"] += 1
        else:
            counts["failed"] += 1
            log.warning(
                "lead_notify_failed lead=%s to=%s", lead.id, redact_email(address)
            )

    if counts["sent"]:
        extra["owner_notified_addresses"] = sorted(already)
        extra["owner_notified_at"] = datetime.now(timezone.utc).isoformat()
        lead.extra = extra
    if counts["sent"] or in_app_created:
        await session.commit()
    return counts


async def notify_contact_submission(
    *,
    submission_id: uuid.UUID,
    name: str,
    email: str,
    company: Optional[str],
    message: str,
    type_: str,
) -> dict:
    """Email the configured support inbox about a website enquiry.

    The recipient comes from ``SUPPORT_NOTIFICATION_EMAIL``; without it (or
    without a mail provider) this is an honest no-op — the submission stays
    stored and the log says it was not emailed.
    """
    counts = {"sent": 0, "failed": 0, "skipped": 0, "no_recipients": 0}
    recipient = os.environ.get(SUPPORT_NOTIFICATION_ENV, "").strip()
    if not recipient:
        counts["no_recipients"] = 1
        log.info(
            "contact_notify_skipped submission=%s reason=%s_unset",
            submission_id,
            SUPPORT_NOTIFICATION_ENV,
        )
        return counts
    if not email_service.delivery_configured():
        counts["skipped"] = 1
        log.info(
            "contact_notify_skipped submission=%s reason=mail_not_configured",
            submission_id,
        )
        return counts

    ok = await asyncio.to_thread(
        email_service.send_email,
        to=recipient,
        subject=f"Website {type_ or 'contact'} enquiry",
        template="contact_alert.html",
        preheader="A new enquiry arrived from the website contact form.",
        context={
            "type": type_ or "contact",
            "contact": _contact_line(name, email, company),
            "message": scrub_text(message or "", limit=_MESSAGE_CHARS),
        },
        idempotency_key=f"contact:{submission_id}:{recipient}",
    )
    counts["sent" if ok else "failed"] = 1
    if not ok:
        log.warning(
            "contact_notify_failed submission=%s to=%s",
            submission_id,
            redact_email(recipient),
        )
    return counts


# ── booking requests ─────────────────────────────────────────────────────
#
# Like lead and escalation alerts (and unlike the opt-in daily report
# digest), booking alerts are operational and on by default: a visitor is
# waiting for the team to confirm or decline, so owners/admins are emailed
# as soon as the request is stored. There is no separate opt-in setting;
# when no mail provider is configured the alert is an honest logged no-op
# and the request itself is already saved for the team to work.

#: Cap on recorded notification events per booking request. Transitions
#: are few; the cap only bounds a reopen/confirm loop's bookkeeping.
_MAX_BOOKING_NOTIFICATION_EVENTS = 50

_STATUS_HEADING = {
    "confirmed": "Booking confirmed",
    "declined": "Booking request declined",
    "cancelled": "Booking request cancelled",
    "requested": "Booking request reopened",
}
_STATUS_SUBJECT_LABEL = {
    "confirmed": "confirmed",
    "declined": "declined",
    "cancelled": "cancelled",
    "requested": "reopened",
}


def _format_moment(value: Optional[datetime]) -> Optional[str]:
    """Stored instants are UTC; label them so nobody reads them as local."""
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    return value.strftime("%d %b %Y, %H:%M")


def _booking_context(
    row: BookingRequest,
    *,
    eyebrow: str,
    heading: str,
    intro: str,
    status_line: str,
) -> dict:
    moment = _format_moment(row.preferred_at)
    preferred_text = scrub_text(row.preferred_text or "", limit=200)
    if preferred_text and moment:
        preferred = f"{preferred_text} ({moment})"
    else:
        preferred = preferred_text or moment or "Not specified"
    return {
        "eyebrow": eyebrow,
        "heading": heading,
        "intro": intro,
        "service": scrub_text(row.service_name or "", limit=200) or "Not specified",
        "preferred": preferred,
        "status_line": status_line,
        "contact": _contact_line(row.contact_name, row.contact_email, row.contact_phone)
        or "Contact details in the booking requests list.",
        "notes": scrub_text(row.notes or "", limit=_MESSAGE_CHARS)
        or "No note was included.",
    }


async def _notify_booking(
    session: AsyncSession,
    row: BookingRequest,
    *,
    event_key: str,
    subject: str,
    preheader: str,
    context: dict,
    exclude_user_id: Optional[uuid.UUID] = None,
) -> dict:
    """Email owners/admins about one booking event, once per address.

    Addresses already recorded for ``event_key`` in
    ``row.notification_log`` are skipped, and each send carries a stable
    provider idempotency key, so a repeat submission, a same-status
    retry, or a re-run of the background task never duplicates an alert.
    Only provider acceptances are recorded and counted as ``sent``;
    failures stay unrecorded so a later call can retry just those.
    """
    counts = {"sent": 0, "failed": 0, "skipped": 0, "no_recipients": 0}
    in_app_created = await in_app_best_effort(
        session,
        row.organization_id,
        type="booking_request",
        title=subject,
        body="Open Booking requests to review it.",
        link="/studio/booking-requests",
        resource_type="booking_request",
        resource_id=f"{row.id}:{event_key}"[:80],
        exclude_user_id=exclude_user_id,
    )
    if not email_service.delivery_configured():
        counts["skipped"] = 1
        log.info(
            "booking_notify_skipped booking=%s event=%s reason=mail_not_configured",
            row.id,
            event_key,
        )
        if in_app_created:
            await session.commit()
        return counts

    recipients = await org_admin_recipients(session, row.organization_id)
    if not recipients:
        counts["no_recipients"] = 1
        log.warning(
            "booking_notify_no_recipients booking=%s event=%s", row.id, event_key
        )
        if in_app_created:
            await session.commit()
        return counts

    if exclude_user_id is not None:
        # The team member who just made the change does not need an email
        # telling them what they did; the other owners/admins do.
        actor_email = await session.scalar(
            select(User.email).where(User.id == exclude_user_id)
        )
        if actor_email:
            recipients = [
                address
                for address in recipients
                if address.lower() != actor_email.strip().lower()
            ]
        if not recipients:
            counts["skipped"] = 1
            log.info(
                "booking_notify_skipped booking=%s event=%s reason=only_actor",
                row.id,
                event_key,
            )
            if in_app_created:
                await session.commit()
            return counts

    notification_log = dict(row.notification_log or {})
    recorded = notification_log.get(event_key)
    already = {
        str(address).lower()
        for address in (recorded.get("addresses") if isinstance(recorded, dict) else [])
        or []
    }
    pending = [a for a in recipients if a.lower() not in already]
    if not pending:
        counts["skipped"] = 1
        if in_app_created:
            await session.commit()
        return counts
    if not _owner_email_throttle_allows(row.organization_id, len(pending)):
        counts["skipped"] = 1
        log.info(
            "booking_notify_skipped booking=%s event=%s reason=email_throttled",
            row.id,
            event_key,
        )
        if in_app_created:
            await session.commit()
        return counts

    sent_addresses = set(already)
    for address in pending:
        ok = await asyncio.to_thread(
            email_service.send_email,
            to=address,
            subject=subject,
            template="booking_alert.html",
            preheader=preheader,
            context=context,
            idempotency_key=f"booking-request:{row.id}:{event_key}:{address}",
        )
        if ok:
            sent_addresses.add(address.lower())
            counts["sent"] += 1
        else:
            counts["failed"] += 1
            log.warning(
                "booking_notify_failed booking=%s event=%s to=%s",
                row.id,
                event_key,
                redact_email(address),
            )

    if counts["sent"]:
        notification_log[event_key] = {
            "addresses": sorted(sent_addresses),
            "at": datetime.now(timezone.utc).isoformat(),
        }
        while len(notification_log) > _MAX_BOOKING_NOTIFICATION_EVENTS:
            oldest = next(iter(notification_log))
            if oldest == event_key:
                break
            del notification_log[oldest]
        row.notification_log = notification_log
        await session.commit()
    elif in_app_created:
        await session.commit()
    return counts


async def notify_booking_request_created(
    session: AsyncSession, row: BookingRequest
) -> dict:
    """Email owners/admins that a visitor requested a booking.

    Call only for a newly created row (never for a deduped repeat), after
    the row is committed. The wording is honest: a request, not a
    confirmed booking.
    """
    context = _booking_context(
        row,
        eyebrow="Booking request",
        heading="New booking request",
        intro=(
            "A visitor asked to book through your website. This is a "
            "request only; it is not confirmed until your team confirms "
            "it in OraOne."
        ),
        status_line="Requested - not confirmed yet",
    )
    return await _notify_booking(
        session,
        row,
        event_key="created",
        subject="New booking request in OraOne",
        preheader="A visitor requested a booking. It is not confirmed yet.",
        context=context,
    )


async def notify_booking_request_status_changed(
    session: AsyncSession,
    row: BookingRequest,
    *,
    previous_status: str,
    new_status: str,
    changed_at: Optional[datetime] = None,
    scheduled_at: Optional[datetime] = None,
    actor_user_id: Optional[uuid.UUID] = None,
    changed_by_visitor: bool = False,
) -> dict:
    """Email the other owners/admins about a booking status change.

    ``changed_at`` identifies this one transition, so confirming again
    after a reopen is a new alert while retrying the same change is not.
    The actor is excluded. A no-change call is a skipped no-op. When
    ``changed_by_visitor`` is set (a visitor cancelled their own
    request) nobody is excluded and the wording says who cancelled.
    """
    if previous_status == new_status:
        return {"sent": 0, "failed": 0, "skipped": 1, "no_recipients": 0}
    heading = _STATUS_HEADING.get(new_status, "Booking request updated")
    label = _STATUS_SUBJECT_LABEL.get(new_status, new_status)
    agreed = _format_moment(
        scheduled_at if scheduled_at is not None else row.scheduled_at
    )
    if new_status == "confirmed" and agreed:
        status_line = f"Confirmed for {agreed}"
    elif new_status == "requested":
        status_line = "Requested again - not confirmed yet"
    else:
        status_line = new_status.capitalize()
    if changed_by_visitor and new_status == "cancelled":
        intro = (
            "The visitor cancelled their booking request through your "
            "website. No action is needed unless you want to offer "
            "another time."
        )
    else:
        intro = (
            f"A booking request moved from {previous_status} to {new_status} in OraOne."
        )
    context = _booking_context(
        row,
        eyebrow="Booking update",
        heading=heading,
        intro=intro,
        status_line=status_line,
    )
    event_key = (
        f"status:{new_status}:"
        f"{changed_at.isoformat() if changed_at is not None else 'unknown'}"
    )
    return await _notify_booking(
        session,
        row,
        event_key=event_key,
        subject=f"Booking request {label} in OraOne",
        preheader=f"A booking request was {label}.",
        context=context,
        exclude_user_id=actor_user_id,
    )


async def _booking_by_id(booking_request_id: uuid.UUID, notify) -> dict:
    """Shared background-task shell: own session, never raises."""
    from app.database import session as db_session

    if db_session.AsyncSessionLocal is None:
        log.warning(
            "booking_notify_skipped booking=%s reason=db_not_initialised",
            booking_request_id,
        )
        return {"sent": 0, "failed": 0, "skipped": 1, "no_recipients": 0}
    try:
        async with service_session(
            db_session.AsyncSessionLocal, reason="booking_notify_resolution"
        ) as session:
            row = await session.get(BookingRequest, booking_request_id)
            if row is None:
                log.info(
                    "booking_notify_skipped booking=%s reason=missing",
                    booking_request_id,
                )
                return {"sent": 0, "failed": 0, "skipped": 1, "no_recipients": 0}
            await stamp_org_context(session, organization_id=row.organization_id)
            return await notify(session, row)
    except Exception:  # noqa: BLE001 - notification must not break booking
        log.exception("booking_notify_error booking=%s", booking_request_id)
        return {"sent": 0, "failed": 1, "skipped": 0, "no_recipients": 0}


async def notify_booking_request_created_by_id(
    booking_request_id: uuid.UUID,
) -> dict:
    """Background-task entry point for a newly created booking request."""
    return await _booking_by_id(booking_request_id, notify_booking_request_created)


async def notify_booking_request_status_changed_by_id(
    booking_request_id: uuid.UUID,
    *,
    previous_status: str,
    new_status: str,
    changed_at: Optional[datetime] = None,
    scheduled_at: Optional[datetime] = None,
    actor_user_id: Optional[uuid.UUID] = None,
    changed_by_visitor: bool = False,
) -> dict:
    """Background-task entry point for a booking status change."""
    return await _booking_by_id(
        booking_request_id,
        lambda session, row: notify_booking_request_status_changed(
            session,
            row,
            previous_status=previous_status,
            new_status=new_status,
            changed_at=changed_at,
            scheduled_at=scheduled_at,
            actor_user_id=actor_user_id,
            changed_by_visitor=changed_by_visitor,
        ),
    )


async def notify_lead_captured_by_id(lead_id: uuid.UUID) -> dict:
    """Background-task entry point: own session, never raises to the caller."""
    from app.database import session as db_session

    if db_session.AsyncSessionLocal is None:
        log.warning("lead_notify_skipped lead=%s reason=db_not_initialised", lead_id)
        return {"sent": 0, "failed": 0, "skipped": 1, "no_recipients": 0}
    try:
        async with service_session(
            db_session.AsyncSessionLocal, reason="lead_notify_resolution"
        ) as session:
            lead = await session.get(Lead, lead_id)
            if lead is not None:
                await stamp_org_context(session, organization_id=lead.organization_id)
            if lead is None or lead.deleted_at is not None:
                log.info("lead_notify_skipped lead=%s reason=missing", lead_id)
                return {"sent": 0, "failed": 0, "skipped": 1, "no_recipients": 0}
            return await notify_lead_captured(session, lead)
    except Exception:  # noqa: BLE001 - notification must not break capture
        log.exception("lead_notify_error lead=%s", lead_id)
        return {"sent": 0, "failed": 1, "skipped": 0, "no_recipients": 0}
