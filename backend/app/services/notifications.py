"""Owner notifications for captured leads and website enquiries.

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
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.log_redaction import redact_email, scrub_text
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
    if not email_service.delivery_configured():
        counts["skipped"] = 1
        log.info("lead_notify_skipped lead=%s reason=mail_not_configured", lead.id)
        return counts

    recipients = await org_admin_recipients(session, lead.organization_id)
    if not recipients:
        counts["no_recipients"] = 1
        log.warning("lead_notify_no_recipients lead=%s", lead.id)
        return counts

    extra = dict(lead.extra or {})
    already = set(extra.get("owner_notified_addresses") or [])
    pending = [address for address in recipients if address not in already]
    if not pending:
        counts["skipped"] = 1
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
