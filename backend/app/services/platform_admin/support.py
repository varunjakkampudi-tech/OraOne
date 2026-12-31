"""Support-ticket status, assignment and SLA tracking (Super Admin section 4).

Contact/demo/sales submissions are the support inbox. This module holds
the ticket workflow over those rows: a status state machine
(new → in_progress → resolved, reopen back to in_progress), assignment
to a platform administrator, and SLA state derived from the stored
timestamps. Replies can be composed and recorded as drafts in the
console, but nothing is sent from here: the only configured Resend
sender is the sign-in code identity, and sending customer replies
from it (with answers landing in that mailbox) needs an owner
decision on the support sender identity first. Drafts are labelled
not sent everywhere they appear; sending still happens from the
team mailbox.

SLA targets (clock starts when the submission was received):
work should start within 24 hours, and the ticket should be resolved
within 72 hours. Only the clock for the current state is reported: a
``new`` ticket is measured against the start target, an
``in_progress`` ticket against the resolution target, and a
``resolved`` ticket reports whether its last status change landed
within the resolution target. Earlier clocks are not reconstructed —
``status_changed_at`` holds only the latest change, so a ticket that
started late and resolved in time reports ``met``, and a reopened
ticket is measured to its latest resolution. That limit is stated in
the console copy rather than hidden.

Reached only through the platform-admin dependency, which verifies the
role server-side and stamps the RLS service context before any of this
runs. Every accepted call is audit-logged by the route.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.contact import (
    ContactSubmission,
    SupportTicketReply,
    SupportTicketReplyStatus,
    SupportTicketStatus,
)
from app.database.models.user import User, UserRole, UserStatus

_PLATFORM_ROLES = (UserRole.super_admin.value, UserRole.admin.value)

# SLA targets in hours from receipt, and the window before a deadline
# at which an open ticket counts as due soon.
SLA_START_TARGET_HOURS = 24
SLA_RESOLUTION_TARGET_HOURS = 72
SLA_DUE_SOON_HOURS = 4

# Every SLA state, in display order. ``unknown`` means the stored
# timestamps cannot decide (no receipt time, or a resolved ticket with
# no recorded status change); it is reported, never guessed.
SLA_STATES = (
    "breached",
    "due_soon",
    "within_target",
    "met",
    "missed",
    "unknown",
)

# action -> (allowed-from status, resulting status). Repeating the move
# that produced the current status is handled as idempotent before this
# table is consulted, except ``reopen``: reopening a ticket that is
# already in progress is the same idempotent repeat.
_TRANSITIONS = {
    "start": (SupportTicketStatus.NEW, SupportTicketStatus.IN_PROGRESS),
    "resolve": (SupportTicketStatus.IN_PROGRESS, SupportTicketStatus.RESOLVED),
    "reopen": (SupportTicketStatus.RESOLVED, SupportTicketStatus.IN_PROGRESS),
}


class SupportTicketNotFound(LookupError):
    """No support submission with that id (HTTP 404 at the route)."""


class SupportTicketTransitionError(ValueError):
    """The requested status move is not allowed from the current state.

    Carries the current status so the route can answer 409 with the
    honest state instead of pretending the move happened.
    """

    def __init__(self, current_status: str, action: str) -> None:
        self.current_status = current_status
        self.action = action
        super().__init__(f"Cannot {action} a support ticket that is {current_status}.")


class SupportTicketAssigneeError(ValueError):
    """The proposed assignee is not an assignable platform administrator.

    Assignment fails closed: the account must exist, hold a platform
    role (``super_admin``/``admin`` — organization roles never qualify),
    be active and not soft-deleted.
    """


def _aware(moment: Optional[datetime]) -> Optional[datetime]:
    """Stored timestamps are UTC; a naive value is read as UTC, not local."""
    if moment is None:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def support_ticket_sla(
    row: ContactSubmission, *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """SLA state for one ticket, derived only from its stored timestamps.

    ``target`` names the clock being measured (``start`` while the
    ticket is new, ``resolution`` afterwards), ``due_at`` is that
    clock's deadline, and ``age_hours`` is the time from receipt to
    now for an open ticket or to the last status change for a
    resolved one. Missing timestamps answer ``unknown`` with null
    fields instead of an invented verdict.
    """
    created = _aware(row.created_at)
    if created is None:
        return {
            "state": "unknown",
            "target": None,
            "target_hours": None,
            "due_at": None,
            "age_hours": None,
        }
    if row.ticket_status == SupportTicketStatus.NEW:
        target, target_hours = "start", SLA_START_TARGET_HOURS
    else:
        target, target_hours = "resolution", SLA_RESOLUTION_TARGET_HOURS
    due_at = created + timedelta(hours=target_hours)
    if row.ticket_status == SupportTicketStatus.RESOLVED:
        changed = _aware(row.status_changed_at)
        if changed is None:
            return {
                "state": "unknown",
                "target": target,
                "target_hours": target_hours,
                "due_at": due_at.isoformat(),
                "age_hours": None,
            }
        age_hours = max(0.0, (changed - created).total_seconds() / 3600)
        state = "met" if changed <= due_at else "missed"
    else:
        moment = _aware(now) or datetime.now(timezone.utc)
        age_hours = max(0.0, (moment - created).total_seconds() / 3600)
        if moment > due_at:
            state = "breached"
        elif due_at - moment <= timedelta(hours=SLA_DUE_SOON_HOURS):
            state = "due_soon"
        else:
            state = "within_target"
    return {
        "state": state,
        "target": target,
        "target_hours": target_hours,
        "due_at": due_at.isoformat(),
        "age_hours": round(age_hours, 1),
    }


def support_ticket_sla_condition(
    state: str, *, now: Optional[datetime] = None
) -> ColumnElement[bool]:
    """SQL form of :func:`support_ticket_sla` for filtering and counting.

    The boundaries match the Python derivation exactly, including the
    deadline instant itself: at ``due_at`` an open ticket is due soon,
    not breached, and a resolution exactly at the deadline is met.
    """
    moment = _aware(now) or datetime.now(timezone.utc)
    created = ContactSubmission.created_at
    changed = ContactSubmission.status_changed_at
    status = ContactSubmission.ticket_status
    start = timedelta(hours=SLA_START_TARGET_HOURS)
    resolution = timedelta(hours=SLA_RESOLUTION_TARGET_HOURS)
    soon = timedelta(hours=SLA_DUE_SOON_HOURS)
    if state == "breached":
        return or_(
            and_(status == SupportTicketStatus.NEW, created < moment - start),
            and_(
                status == SupportTicketStatus.IN_PROGRESS,
                created < moment - resolution,
            ),
        )
    if state == "due_soon":
        return or_(
            and_(
                status == SupportTicketStatus.NEW,
                created >= moment - start,
                created <= moment - start + soon,
            ),
            and_(
                status == SupportTicketStatus.IN_PROGRESS,
                created >= moment - resolution,
                created <= moment - resolution + soon,
            ),
        )
    if state == "within_target":
        return or_(
            and_(
                status == SupportTicketStatus.NEW,
                created > moment - start + soon,
            ),
            and_(
                status == SupportTicketStatus.IN_PROGRESS,
                created > moment - resolution + soon,
            ),
        )
    if state == "met":
        return and_(
            status == SupportTicketStatus.RESOLVED,
            changed.is_not(None),
            changed - created <= resolution,
        )
    if state == "missed":
        return and_(
            status == SupportTicketStatus.RESOLVED,
            changed.is_not(None),
            changed - created > resolution,
        )
    if state == "unknown":
        return and_(status == SupportTicketStatus.RESOLVED, changed.is_(None))
    raise ValueError(f"Unknown SLA state: {state}")


def support_ticket_dict(
    row: ContactSubmission, *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Console view of one submission, including workflow and SLA state."""
    return {
        "id": str(row.id),
        "name": row.name,
        "email": row.email,
        "company": row.company,
        "message": row.message,
        "type": row.type,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "ticket_status": row.ticket_status,
        "assigned_to_user_id": (
            str(row.assigned_to_user_id) if row.assigned_to_user_id else None
        ),
        "assigned_at": row.assigned_at.isoformat() if row.assigned_at else None,
        "status_changed_at": (
            row.status_changed_at.isoformat() if row.status_changed_at else None
        ),
        "status_changed_by_user_id": (
            str(row.status_changed_by_user_id)
            if row.status_changed_by_user_id
            else None
        ),
        "resolution_note": row.resolution_note,
        "sla": support_ticket_sla(row, now=now),
    }


async def _locked_ticket(
    session: AsyncSession, ticket_id: uuid.UUID
) -> ContactSubmission:
    """Load one ticket row locked for update (no two admins race a move)."""
    row = await session.scalar(
        select(ContactSubmission)
        .where(ContactSubmission.id == ticket_id)
        .with_for_update()
    )
    if row is None:
        raise SupportTicketNotFound(str(ticket_id))
    return row


async def transition_support_ticket(
    session: AsyncSession,
    ticket_id: uuid.UUID,
    *,
    action: str,
    actor_user_id: uuid.UUID,
    note: Optional[str] = None,
    now: Optional[datetime] = None,
) -> tuple[ContactSubmission, bool, str]:
    """Move one ticket: ``start``, ``resolve`` or ``reopen``.

    Returns ``(ticket, changed, previous_status)``. Repeating the move
    that produced the current status is idempotent: the original actor,
    timestamp and note stand and ``changed`` is False, so a retried
    request never rewrites history. Skipping a state (resolving a
    ``new`` ticket, starting a ``resolved`` one instead of reopening
    it) raises :class:`SupportTicketTransitionError`.

    ``start`` auto-assigns the acting administrator when nobody is
    assigned yet; an existing assignee is never overwritten by a status
    move. ``reopen`` clears the resolution note so a reopened ticket
    never displays a stale resolution.
    """
    if action not in _TRANSITIONS:
        raise SupportTicketTransitionError("unknown", action)
    row = await _locked_ticket(session, ticket_id)
    previous = row.ticket_status
    allowed_from, target = _TRANSITIONS[action]
    if previous == target:
        return row, False, previous
    if previous != allowed_from:
        raise SupportTicketTransitionError(previous, action)
    moment = now or datetime.now(timezone.utc)
    row.ticket_status = target
    row.status_changed_at = moment
    row.status_changed_by_user_id = actor_user_id
    if action == "start" and row.assigned_to_user_id is None:
        row.assigned_to_user_id = actor_user_id
        row.assigned_at = moment
    elif action == "resolve":
        cleaned = (note or "").strip()
        row.resolution_note = cleaned or None
    elif action == "reopen":
        row.resolution_note = None
    await session.commit()
    await session.refresh(row)
    return row, True, previous


async def assign_support_ticket(
    session: AsyncSession,
    ticket_id: uuid.UUID,
    *,
    assignee_user_id: Optional[uuid.UUID],
    now: Optional[datetime] = None,
) -> tuple[ContactSubmission, bool, Optional[str]]:
    """Assign one ticket to a platform administrator, or unassign it.

    Returns ``(ticket, changed, previous_assignee_id)``. Assigning the
    current assignee (or unassigning an unassigned ticket) is an
    idempotent no-op. A ``resolved`` ticket cannot be (re)assigned —
    reopen it first — and the assignee must be an existing, active,
    non-deleted platform administrator, verified from the database row
    on every call; anything else raises
    :class:`SupportTicketAssigneeError` and writes nothing.
    """
    row = await _locked_ticket(session, ticket_id)
    previous = str(row.assigned_to_user_id) if row.assigned_to_user_id else None
    if row.ticket_status == SupportTicketStatus.RESOLVED:
        raise SupportTicketTransitionError(row.ticket_status, "assign")
    if assignee_user_id is not None and assignee_user_id != row.assigned_to_user_id:
        assignee = await session.scalar(select(User).where(User.id == assignee_user_id))
        role = getattr(assignee, "role", None)
        role_value = getattr(role, "value", role)
        status = getattr(assignee, "status", None)
        status_value = getattr(status, "value", status)
        if (
            assignee is None
            or role_value not in _PLATFORM_ROLES
            or status_value != UserStatus.active.value
            or getattr(assignee, "deleted_at", None) is not None
        ):
            raise SupportTicketAssigneeError(
                "Assignee must be an active platform administrator."
            )
    if assignee_user_id == row.assigned_to_user_id:
        return row, False, previous
    moment = now or datetime.now(timezone.utc)
    row.assigned_to_user_id = assignee_user_id
    row.assigned_at = moment if assignee_user_id is not None else None
    await session.commit()
    await session.refresh(row)
    return row, True, previous


# Reply-draft limits, mirrored by the request schema and the console.
REPLY_SUBJECT_MAX_LENGTH = 200
REPLY_BODY_MAX_LENGTH = 5000


class SupportTicketReplyError(ValueError):
    """The reply draft is empty or over the length limits (HTTP 422)."""


def support_ticket_reply_dict(row: SupportTicketReply) -> dict[str, Any]:
    """Console view of one recorded reply draft.

    ``delivery`` is always ``not_sent`` today: drafts are recorded
    for the team mailbox and the platform sends nothing. The field
    exists so the console states that plainly instead of implying
    delivery from the mere existence of a record.
    """
    return {
        "id": str(row.id),
        "ticket_id": str(row.ticket_id),
        "subject": row.subject,
        "body": row.body,
        "status": row.status,
        "delivery": "not_sent",
        "author_user_id": str(row.author_user_id) if row.author_user_id else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def create_support_ticket_reply(
    session: AsyncSession,
    ticket_id: uuid.UUID,
    *,
    author_user_id: uuid.UUID,
    subject: str,
    body: str,
) -> SupportTicketReply:
    """Record one reply draft against a ticket. Sends nothing.

    The ticket row is locked first, so a draft can never be recorded
    against a ticket that does not exist (404 at the route). Subject
    and body are stored trimmed; empty or overlong text raises
    :class:`SupportTicketReplyError` and writes nothing. Each save
    is its own record — the draft history is the audit trail of what
    was composed, by whom, and when.
    """
    await _locked_ticket(session, ticket_id)
    cleaned_subject = (subject or "").strip()
    cleaned_body = (body or "").strip()
    if not cleaned_subject:
        raise SupportTicketReplyError("A reply subject is required.")
    if len(cleaned_subject) > REPLY_SUBJECT_MAX_LENGTH:
        raise SupportTicketReplyError(
            f"A reply subject is at most {REPLY_SUBJECT_MAX_LENGTH} characters."
        )
    if not cleaned_body:
        raise SupportTicketReplyError("A reply message is required.")
    if len(cleaned_body) > REPLY_BODY_MAX_LENGTH:
        raise SupportTicketReplyError(
            f"A reply message is at most {REPLY_BODY_MAX_LENGTH} characters."
        )
    row = SupportTicketReply(
        ticket_id=ticket_id,
        subject=cleaned_subject,
        body=cleaned_body,
        status=SupportTicketReplyStatus.DRAFT,
        author_user_id=author_user_id,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def list_support_ticket_replies(
    session: AsyncSession,
    ticket_id: uuid.UUID,
    *,
    limit: int = 50,
) -> list[SupportTicketReply]:
    """Recorded reply drafts for one ticket, newest first.

    An unknown ticket raises :class:`SupportTicketNotFound` rather
    than answering an empty list, so a mistyped id never looks like
    a ticket with no drafts.
    """
    ticket = await session.scalar(
        select(ContactSubmission).where(ContactSubmission.id == ticket_id)
    )
    if ticket is None:
        raise SupportTicketNotFound(str(ticket_id))
    rows = await session.scalars(
        select(SupportTicketReply)
        .where(SupportTicketReply.ticket_id == ticket_id)
        .order_by(SupportTicketReply.created_at.desc(), SupportTicketReply.id.desc())
        .limit(limit)
    )
    return list(rows.all())
