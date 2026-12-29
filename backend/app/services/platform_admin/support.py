"""Support-ticket status and assignment workflow (Super Admin section 4).

Contact/demo/sales submissions are the support inbox. This module is
the first ticket workflow slice over those rows: a status state
machine (new → in_progress → resolved, reopen back to in_progress)
plus assignment to a platform administrator. There is still no
in-console reply and no SLA tracking — replying happens from the team
mailbox, and nothing here pretends otherwise.

Reached only through the platform-admin dependency, which verifies the
role server-side and stamps the RLS service context before any of this
runs. Every accepted call is audit-logged by the route.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.contact import ContactSubmission, SupportTicketStatus
from app.database.models.user import User, UserRole, UserStatus

_PLATFORM_ROLES = (UserRole.super_admin.value, UserRole.admin.value)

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


def support_ticket_dict(row: ContactSubmission) -> dict[str, Any]:
    """Console view of one submission, including its ticket workflow state."""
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
