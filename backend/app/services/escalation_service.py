"""Human handoff: persistent escalations for questions the assistant cannot answer.

Flow:
1. A chat or channel reply is a handoff (no supporting passage). The channel
   handler calls :func:`create_escalation`, which stores one row.
2. The reply the visitor sees depends on contact details. With a name, email
   or phone the team may follow up. Without any, the reply asks for a contact
   and never promises follow-up (:func:`handoff_reply`).
3. The worker calls :func:`deliver_due` on a fixed interval. It emails the
   organization's owners and admins. A failed send is retried with exponential
   backoff. After ``MAX_NOTIFY_ATTEMPTS`` the row moves to ``dead_letter``, and
   it stays visible in the dashboard.
4. When SMTP is not configured, rows stay ``pending`` without consuming an
   attempt, so nothing is lost and nothing is marked as sent.

Only scrubbed text is stored or sent. Addresses and tokens are removed from the
question before it is saved.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.log_redaction import redact_email, scrub_text
from app.database.models.escalation import Escalation, EscalationStatus, NotifyStatus
from app.database.models.webhook import WebhookEventType
from app.services import email_service, notifications, webhook_outbox
from app.services.visitor_service import normalize_email, normalize_phone

log = logging.getLogger("app.escalations")

MAX_NOTIFY_ATTEMPTS = 5
NOTIFY_BACKOFF_SECONDS = 60
QUESTION_CHARS = 1000
# Placeholder response target. The owner decides the real value (blocker item 32).
RESPONSE_TARGET = timedelta(hours=24)
NOTE_CHARS = 1000

HANDOFF_NO_CONTACT_TEXT = (
    "I don't have that information yet, so I won't guess. I've noted your question "
    "for the business team, but I don't have a way to reach you. If you share an "
    "email address or phone number, they can follow up."
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def has_contact(email: Optional[str], phone: Optional[str]) -> bool:
    """True when the visitor gave a usable way to be reached."""
    return bool(normalize_email(email) or normalize_phone(phone))


def handoff_reply(answer: str, *, contact_known: bool) -> str:
    """The reply shown for a handoff. Promises follow-up only with a contact."""
    return answer if contact_known else HANDOFF_NO_CONTACT_TEXT


async def create_escalation(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    channel: str,
    question: str,
    conversation_id: Optional[uuid.UUID] = None,
    widget_session_id: Optional[uuid.UUID] = None,
    name: Optional[str] = None,
    email: Optional[str] = None,
    phone: Optional[str] = None,
) -> Escalation:
    """Store one open handoff. The team is notified by the worker, not here."""
    row, _created = await create_escalation_outcome(
        session,
        organization_id=organization_id,
        project_id=project_id,
        channel=channel,
        question=question,
        conversation_id=conversation_id,
        widget_session_id=widget_session_id,
        name=name,
        email=email,
        phone=phone,
    )
    return row


async def create_escalation_outcome(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    channel: str,
    question: str,
    conversation_id: Optional[uuid.UUID] = None,
    widget_session_id: Optional[uuid.UUID] = None,
    name: Optional[str] = None,
    email: Optional[str] = None,
    phone: Optional[str] = None,
) -> tuple[Escalation, bool]:
    """Store one open handoff; returns ``(row, created)``.

    One conversation has at most one unresolved escalation, and one
    widget visitor session without a conversation has at most one open
    escalation. A repeat handoff, or a manual request from the same
    chat or session, refreshes that item instead of adding a second
    one, so the team sees one queue entry per visitor. Both rules are
    enforced by partial unique indexes, so simultaneous repeats that
    both miss the look-up still produce exactly one row: the loser
    refreshes the winner and reports ``created=False``.
    """
    # The session stamp is only the dedupe key while there is no
    # conversation; a conversation item dedupes on the conversation.
    session_key = widget_session_id if conversation_id is None else None
    if conversation_id is not None:
        existing = await _open_for_conversation(session, conversation_id)
        if existing is not None:
            return (
                _refresh(
                    existing, question=question, name=name, email=email, phone=phone
                ),
                False,
            )
    elif session_key is not None:
        existing = await _open_for_widget_session(session, session_key)
        if existing is not None:
            return (
                _refresh(
                    existing, question=question, name=name, email=email, phone=phone
                ),
                False,
            )
    row = Escalation(
        organization_id=organization_id,
        project_id=project_id,
        conversation_id=conversation_id,
        widget_session_id=session_key,
        channel=(channel or "chat")[:40],
        question=scrub_text(question or "", limit=QUESTION_CHARS),
        contact_name=(name or "").strip()[:160] or None,
        contact_email=normalize_email(email),
        contact_phone=normalize_phone(phone),
        has_contact=has_contact(email, phone),
        status=EscalationStatus.open,
        notify_status=NotifyStatus.pending,
        notify_attempts=0,
        next_attempt_at=_now(),
        due_at=_now() + RESPONSE_TARGET,
    )
    if conversation_id is None and session_key is None:
        session.add(row)
        await session.flush()
        _enqueue_escalation(session, row)
        log.info("escalation_created id=%s channel=%s", row.id, row.channel)
        return row, True
    try:
        # The savepoint keeps a lost race from aborting the caller's transaction.
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError:
        # A concurrent request created the open item first. The database
        # rule guarantees exactly one, so reuse it.
        if conversation_id is not None:
            winner = await _open_for_conversation(session, conversation_id)
        else:
            assert session_key is not None  # only deduped paths reach here
            winner = await _open_for_widget_session(session, session_key)
        if winner is None:
            raise
        return (
            _refresh(winner, question=question, name=name, email=email, phone=phone),
            False,
        )
    # Outside the savepoint: only the request that actually created the
    # row emits, in the caller's transaction. Refreshes of an existing
    # open escalation (above) never emit.
    _enqueue_escalation(session, row)
    log.info("escalation_created id=%s channel=%s", row.id, row.channel)
    return row, True


def _enqueue_escalation(session: AsyncSession, row: Escalation) -> None:
    """Queue ``widget.escalation`` for a newly created escalation.

    Ids, channel and status only — never the question or the visitor's
    contact details. ``channel`` lets receivers filter widget handoffs
    from other channels.
    """
    webhook_outbox.enqueue(
        session,
        organization_id=row.organization_id,
        event=WebhookEventType.WIDGET_ESCALATION,
        data={
            "escalation_id": str(row.id),
            "project_id": str(row.project_id),
            "conversation_id": (
                str(row.conversation_id) if row.conversation_id else None
            ),
            "widget_session_id": (
                str(row.widget_session_id) if row.widget_session_id else None
            ),
            "channel": row.channel,
            "status": row.status,
            "has_contact": bool(row.has_contact),
        },
    )


async def _open_for_widget_session(
    session: AsyncSession, widget_session_id: uuid.UUID
) -> Optional[Escalation]:
    return await session.scalar(
        select(Escalation)
        .where(Escalation.widget_session_id == widget_session_id)
        .where(Escalation.conversation_id.is_(None))
        .where(Escalation.status != EscalationStatus.resolved)
        .order_by(Escalation.created_at.desc())
        .limit(1)
    )


async def _open_for_conversation(
    session: AsyncSession, conversation_id: uuid.UUID
) -> Optional[Escalation]:
    return await session.scalar(
        select(Escalation)
        .where(Escalation.conversation_id == conversation_id)
        .where(Escalation.status != EscalationStatus.resolved)
        .order_by(Escalation.created_at.desc())
        .limit(1)
    )


def _refresh(
    existing: Escalation,
    *,
    question: Optional[str],
    name: Optional[str],
    email: Optional[str],
    phone: Optional[str],
) -> Escalation:
    """Update the open item with the latest question and any newly given contact."""
    existing.question = scrub_text(question or "", limit=QUESTION_CHARS)
    existing.contact_name = (name or "").strip()[:160] or existing.contact_name
    existing.contact_email = normalize_email(email) or existing.contact_email
    existing.contact_phone = normalize_phone(phone) or existing.contact_phone
    existing.has_contact = existing.has_contact or has_contact(email, phone)
    return existing


async def _recipients(session: AsyncSession, organization_id: uuid.UUID) -> list[str]:
    return await notifications.org_admin_recipients(session, organization_id)


def _alert_body(row: Escalation) -> dict:
    if row.has_contact:
        contact = " / ".join(
            part
            for part in (row.contact_name, row.contact_email, row.contact_phone)
            if part
        )
    else:
        contact = "No contact details given. The visitor was asked for one."
    return {
        "channel": row.channel,
        "question": row.question,
        "contact": contact,
    }


LEASE = timedelta(minutes=5)


def due_query(now: datetime, limit: int):
    """Escalations ready for a send attempt. Rows are locked so that concurrent
    workers each take a disjoint batch (SKIP LOCKED)."""
    return (
        select(Escalation)
        .where(
            Escalation.notify_status.in_([NotifyStatus.pending, NotifyStatus.failed])
        )
        .where(Escalation.next_attempt_at <= now)
        .where(Escalation.notify_attempts < MAX_NOTIFY_ATTEMPTS)
        .order_by(Escalation.next_attempt_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True, of=Escalation)
    )


async def deliver_due(
    session: AsyncSession, *, now: Optional[datetime] = None, limit: int = 50
) -> dict:
    """Send alerts for escalations that are due. Returns counts for logging."""
    counts = {
        "sent": 0,
        "failed": 0,
        "dead_letter": 0,
        "no_recipients": 0,
        "skipped": 0,
    }
    now = now or _now()
    due = (await session.execute(due_query(now, limit))).scalars().all()

    # In-app alerts first, deduped per escalation: the team sees the
    # unanswered question in Studio even when no mail provider is
    # configured, and repeat worker passes never duplicate it. The
    # question text stored on the row is already scrubbed; contact
    # details stay out of the notification body.
    for row in due:
        await notifications.in_app_best_effort(
            session,
            row.organization_id,
            type="escalation_created",
            title="A visitor question needs your team",
            body=scrub_text(row.question or "", limit=300)
            or "The assistant could not answer a visitor question.",
            link="/studio/escalations",
            resource_type="escalation",
            resource_id=str(row.id),
        )

    if not email_service.delivery_configured():
        # Leave rows pending and do not spend attempts while mail is unconfigured.
        counts["skipped"] = (
            await session.scalar(
                select(func.count(Escalation.id)).where(
                    Escalation.notify_status == NotifyStatus.pending
                )
            )
        ) or 0
        await session.flush()
        return counts

    for row in due:
        # Lease the row before any external call. The row lock held by this
        # transaction stops other workers claiming it, and the lease keeps it out
        # of the due set if this worker commits late.
        row.next_attempt_at = now + LEASE
        recipients = await _recipients(session, row.organization_id)
        if not recipients:
            row.notify_status = NotifyStatus.no_recipients
            row.last_error = "no_recipients"
            counts["no_recipients"] += 1
            continue

        # Send only to team members who have not received this alert yet, so a
        # retry never duplicates an earlier successful send.
        already = set(row.notified_addresses or [])
        remaining = [address for address in recipients if address not in already]
        body = _alert_body(row)
        for address in remaining:
            # send_email blocks on network I/O; keep it off the event loop.
            ok = await asyncio.to_thread(
                email_service.send_email,
                to=address,
                subject="A visitor question needs your team",
                template="escalation_alert.html",
                preheader="The assistant could not answer a visitor question.",
                context=body,
                idempotency_key=f"escalation:{row.id}:{address}",
            )
            if ok:
                already.add(address)
        row.notified_addresses = sorted(already)
        if set(recipients) <= already:
            row.notify_status = NotifyStatus.sent
            row.last_error = None
            counts["sent"] += 1
            continue

        row.notify_attempts += 1
        row.last_error = "delivery_failed"
        if row.notify_attempts >= MAX_NOTIFY_ATTEMPTS:
            row.notify_status = NotifyStatus.dead_letter
            counts["dead_letter"] += 1
            log.error("escalation_dead_letter id=%s", row.id)
        else:
            row.notify_status = NotifyStatus.failed
            delay = NOTIFY_BACKOFF_SECONDS * (2 ** (row.notify_attempts - 1))
            row.next_attempt_at = now + timedelta(seconds=delay)
            counts["failed"] += 1
            log.warning(
                "escalation_notify_failed id=%s attempts=%s recipients=%s",
                row.id,
                row.notify_attempts,
                ",".join(redact_email(a) for a in recipients),
            )
    await session.flush()
    return counts


async def assign(
    session: AsyncSession,
    row: Escalation,
    *,
    user_id: Optional[uuid.UUID],
) -> Escalation:
    """Give the item to a team member, or clear the owner with ``None``."""
    row.assigned_user_id = user_id
    row.status = EscalationStatus.assigned if user_id else EscalationStatus.open
    await session.flush()
    return row


async def resolve(session: AsyncSession, row: Escalation) -> Escalation:
    row.status = EscalationStatus.resolved
    row.resolved_at = _now()
    await session.flush()
    return row


async def reopen(session: AsyncSession, row: Escalation) -> Escalation:
    """Bring a resolved item back into the queue with a fresh response target."""
    row.status = EscalationStatus.open
    row.resolved_at = None
    row.due_at = _now() + RESPONSE_TARGET
    await session.flush()
    return row


def is_overdue(row: Escalation, now: Optional[datetime] = None) -> bool:
    if row.status == EscalationStatus.resolved or row.due_at is None:
        return False
    return row.due_at < (now or _now())


async def add_note(
    session: AsyncSession, row: Escalation, *, user_id: uuid.UUID, text: str
) -> Escalation:
    """Append an internal note. Notes are for the team and never reach the visitor."""
    clean = (text or "").strip()[:NOTE_CHARS]
    if not clean:
        raise ValueError("note text is required")
    notes = list(row.internal_notes or [])
    notes.append({"at": _now().isoformat(), "user_id": str(user_id), "text": clean})
    row.internal_notes = notes
    await session.flush()
    return row


async def record_human_reply(
    session: AsyncSession, conversation_id: uuid.UUID, *, at: Optional[datetime] = None
) -> Optional[Escalation]:
    """Note the first human reply on the conversation's unresolved escalation.

    Resolution stays a separate, explicit staff action; a reply alone does not close the item.
    Returns the escalation that was updated, or None when there is none.
    """
    row = await _open_for_conversation(session, conversation_id)
    if row is None:
        return None
    if row.first_reply_at is None:
        row.first_reply_at = at or _now()
        await session.flush()
    return row
