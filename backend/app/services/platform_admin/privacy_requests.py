"""Data-subject (privacy) request queue (Super Admin section 9).

Privacy requests still arrive through existing channels — the team
mailbox, the contact form, or a customer's own account settings.
This module is the operator's tracking queue for them: a platform
administrator records each request, verifies the requester's
identity (outside this system; no identity documents are stored),
does the work through the existing account controls, and closes the
request with a note. Recording or completing a row never exports,
corrects or deletes anything by itself, and there is no public
intake endpoint — both limits are stated in the console copy.

Safe defaults, chosen so no owner/legal decision is needed to track
work honestly:

- ``due_at`` is an internal operating target of 30 days from
  receipt, labelled as an internal target everywhere it is shown.
  It is not presented as a statutory deadline.
- Identity must be marked verified before a request can move to
  in progress, so work on a person's data cannot start in the queue
  without that step being recorded by a named administrator.
- Closing (completed or rejected) requires a note saying what was
  done or why the request was refused.
- Audit records carry ids, type and status only — never the
  requester's email, name, summary or notes.

Reached only through the platform-admin dependency, which verifies
the role server-side and stamps the RLS service context before any
of this runs. Every accepted call is audit-logged by the route.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.privacy_request import (
    DataSubjectRequest,
    PrivacyRequestSource,
    PrivacyRequestStatus,
    PrivacyRequestType,
)
from app.database.models.user import User, UserRole, UserStatus

_PLATFORM_ROLES = (UserRole.super_admin.value, UserRole.admin.value)

# Internal operating target from receipt, and the window before it
# at which an open request counts as due soon. Internal only — see
# the module docstring.
INTERNAL_TARGET_DAYS = 30
DUE_SOON_DAYS = 7

# Every due state, in display order.
DUE_STATES = ("overdue", "due_soon", "within_target", "closed_on_time", "closed_late")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# action -> (allowed-from statuses, resulting status). Repeating the
# move that produced the current status is idempotent, handled
# before this table is consulted. ``reopen`` is special: its target
# depends on whether identity was already verified.
_TRANSITIONS: dict[str, tuple[tuple[str, ...], str]] = {
    "start_verification": (
        (PrivacyRequestStatus.RECEIVED,),
        PrivacyRequestStatus.IDENTITY_VERIFICATION,
    ),
    "mark_verified": (
        (PrivacyRequestStatus.IDENTITY_VERIFICATION,),
        PrivacyRequestStatus.IN_PROGRESS,
    ),
    "complete": (
        (PrivacyRequestStatus.IN_PROGRESS,),
        PrivacyRequestStatus.COMPLETED,
    ),
    "reject": (
        PrivacyRequestStatus.OPEN,
        PrivacyRequestStatus.REJECTED,
    ),
}

# Actions that close a request and therefore require a note.
_NOTE_REQUIRED_ACTIONS = ("complete", "reject")


class PrivacyRequestNotFound(LookupError):
    """No privacy request with that id (HTTP 404 at the route)."""


class PrivacyRequestTransitionError(ValueError):
    """The requested status move is not allowed from the current state."""

    def __init__(self, current_status: str, action: str) -> None:
        self.current_status = current_status
        self.action = action
        super().__init__(
            f"Cannot {action.replace('_', ' ')} a privacy request "
            f"that is {current_status.replace('_', ' ')}."
        )


class PrivacyRequestValidationError(ValueError):
    """The recorded request failed validation (HTTP 422 at the route)."""


class PrivacyRequestAssigneeError(ValueError):
    """The proposed assignee is not an assignable platform administrator."""


def _aware(moment: Optional[datetime]) -> Optional[datetime]:
    """Stored timestamps are UTC; a naive value is read as UTC, not local."""
    if moment is None:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def _iso(value: Optional[datetime]) -> Optional[str]:
    aware = _aware(value)
    return aware.isoformat() if aware is not None else None


def privacy_request_due_state(
    row: DataSubjectRequest, *, now: Optional[datetime] = None
) -> str:
    """Due state against the internal target, from stored timestamps only."""
    due_at = _aware(row.due_at)
    if row.status in PrivacyRequestStatus.CLOSED:
        changed = _aware(row.status_changed_at)
        if changed is None or due_at is None:
            # A closed row without a recorded closing time cannot be
            # judged against the target; report unknown, never guess.
            return "unknown"
        return "closed_on_time" if changed <= due_at else "closed_late"
    moment = _aware(now) or datetime.now(timezone.utc)
    if due_at is None:
        return "unknown"
    if moment > due_at:
        return "overdue"
    if due_at - moment <= timedelta(days=DUE_SOON_DAYS):
        return "due_soon"
    return "within_target"


def privacy_request_dict(
    row: DataSubjectRequest, *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Console view of one privacy request."""
    return {
        "id": str(row.id),
        "request_type": row.request_type,
        "status": row.status,
        "source": row.source,
        "requester_email": row.requester_email,
        "requester_name": row.requester_name,
        "subject_user_id": str(row.subject_user_id) if row.subject_user_id else None,
        "summary": row.summary,
        "received_at": _iso(row.received_at),
        "due_at": _iso(row.due_at),
        "due_state": privacy_request_due_state(row, now=now),
        "assigned_to_user_id": (
            str(row.assigned_to_user_id) if row.assigned_to_user_id else None
        ),
        "assigned_at": _iso(row.assigned_at),
        "identity_verified_at": _iso(row.identity_verified_at),
        "identity_verified_by_user_id": (
            str(row.identity_verified_by_user_id)
            if row.identity_verified_by_user_id
            else None
        ),
        "status_changed_at": _iso(row.status_changed_at),
        "status_changed_by_user_id": (
            str(row.status_changed_by_user_id)
            if row.status_changed_by_user_id
            else None
        ),
        "completion_note": row.completion_note,
        "created_by_user_id": (
            str(row.created_by_user_id) if row.created_by_user_id else None
        ),
        "created_at": _iso(row.created_at),
    }


async def create_privacy_request(
    session: AsyncSession,
    *,
    request_type: str,
    source: str,
    requester_email: str,
    summary: str,
    requester_name: Optional[str] = None,
    subject_user_id: Optional[uuid.UUID] = None,
    received_at: Optional[datetime] = None,
    actor_user_id: uuid.UUID,
    now: Optional[datetime] = None,
) -> DataSubjectRequest:
    """Record one privacy request that arrived through an existing channel.

    Validation fails closed and writes nothing: known type/source, a
    plausible requester email, a non-empty summary, a receipt time
    that is not in the future, and — when a subject account is
    named — an account that exists. The internal due target is
    derived here (receipt + 30 days) so it cannot be set by hand.
    """
    moment = _aware(now) or datetime.now(timezone.utc)
    if request_type not in PrivacyRequestType.ALL:
        raise PrivacyRequestValidationError("Unknown privacy request type.")
    if source not in PrivacyRequestSource.ALL:
        raise PrivacyRequestValidationError("Unknown privacy request source.")
    email = (requester_email or "").strip().lower()
    if len(email) > 255 or not _EMAIL_RE.match(email):
        raise PrivacyRequestValidationError(
            "Requester email must be a valid email address."
        )
    cleaned_summary = (summary or "").strip()
    if not cleaned_summary:
        raise PrivacyRequestValidationError(
            "A short summary of what was asked for is required."
        )
    if len(cleaned_summary) > 2000:
        raise PrivacyRequestValidationError("Summary is too long (2000 characters).")
    name = (requester_name or "").strip() or None
    if name is not None and len(name) > 160:
        raise PrivacyRequestValidationError("Requester name is too long.")
    received = _aware(received_at) or moment
    if received > moment:
        raise PrivacyRequestValidationError("Received time cannot be in the future.")
    if subject_user_id is not None:
        subject = await session.scalar(select(User).where(User.id == subject_user_id))
        if subject is None:
            raise PrivacyRequestValidationError(
                "The named subject account does not exist."
            )
    row = DataSubjectRequest(
        request_type=request_type,
        status=PrivacyRequestStatus.RECEIVED,
        source=source,
        requester_email=email,
        requester_name=name,
        subject_user_id=subject_user_id,
        summary=cleaned_summary,
        received_at=received,
        due_at=received + timedelta(days=INTERNAL_TARGET_DAYS),
        created_by_user_id=actor_user_id,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def list_privacy_requests(
    session: AsyncSession,
    *,
    q: Optional[str] = None,
    status_filter: Optional[str] = None,
    request_type: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Queue page plus counts, oldest due first so overdue work surfaces.

    ``by_status`` and ``overdue_count`` cover the search/type
    filters (zero included) so the console never hides an empty
    state; the status filter itself narrows only the page.
    """
    moment = _aware(now) or datetime.now(timezone.utc)
    conditions = []
    if request_type:
        conditions.append(DataSubjectRequest.request_type == request_type)
    if q and q.strip():
        escaped = (
            q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                DataSubjectRequest.requester_email.ilike(pattern, escape="\\"),
                DataSubjectRequest.requester_name.ilike(pattern, escape="\\"),
                DataSubjectRequest.summary.ilike(pattern, escape="\\"),
            )
        )
    by_status_rows = (
        await session.execute(
            select(DataSubjectRequest.status, func.count(DataSubjectRequest.id))
            .where(*conditions)
            .group_by(DataSubjectRequest.status)
        )
    ).all()
    status_counts = {row[0]: int(row[1]) for row in by_status_rows}
    overdue_count = int(
        await session.scalar(
            select(func.count())
            .select_from(DataSubjectRequest)
            .where(
                *conditions,
                DataSubjectRequest.status.in_(PrivacyRequestStatus.OPEN),
                DataSubjectRequest.due_at < moment,
            )
        )
        or 0
    )
    if status_filter:
        conditions.append(DataSubjectRequest.status == status_filter)
    total = int(
        await session.scalar(
            select(func.count()).select_from(DataSubjectRequest).where(*conditions)
        )
        or 0
    )
    rows = (
        await session.scalars(
            select(DataSubjectRequest)
            .where(*conditions)
            .order_by(DataSubjectRequest.due_at.asc(), DataSubjectRequest.id.asc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {
        "items": [privacy_request_dict(row, now=moment) for row in rows],
        "by_status": [
            {"status": state, "count": status_counts.get(state, 0)}
            for state in PrivacyRequestStatus.ALL
        ],
        "overdue_count": overdue_count,
        "internal_target_days": INTERNAL_TARGET_DAYS,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


async def _locked_request(
    session: AsyncSession, request_id: uuid.UUID
) -> DataSubjectRequest:
    """Load one request row locked for update (no two admins race a move)."""
    row = await session.scalar(
        select(DataSubjectRequest)
        .where(DataSubjectRequest.id == request_id)
        .with_for_update()
    )
    if row is None:
        raise PrivacyRequestNotFound(str(request_id))
    return row


async def transition_privacy_request(
    session: AsyncSession,
    request_id: uuid.UUID,
    *,
    action: str,
    actor_user_id: uuid.UUID,
    note: Optional[str] = None,
    now: Optional[datetime] = None,
) -> tuple[DataSubjectRequest, bool, str]:
    """Move one request through the queue workflow.

    Returns ``(request, changed, previous_status)``. Repeating the
    move that produced the current status is idempotent: the
    original actor, timestamp and note stand. Skipping identity
    verification (completing before in progress), or any other
    out-of-order move, raises :class:`PrivacyRequestTransitionError`.
    Closing requires a note; a repeat close keeps the first note.
    ``mark_verified`` stamps who verified identity and when, and
    auto-assigns the acting administrator when nobody is assigned.
    ``reopen`` clears the closing note and returns to in progress
    only when identity was already verified, else to received.
    """
    row = await _locked_request(session, request_id)
    previous = row.status
    moment = _aware(now) or datetime.now(timezone.utc)
    cleaned_note = (note or "").strip()

    if action == "reopen":
        if previous in PrivacyRequestStatus.OPEN:
            # Already open: reopening again changes nothing.
            return row, False, previous
        target = (
            PrivacyRequestStatus.IN_PROGRESS
            if row.identity_verified_at is not None
            else PrivacyRequestStatus.RECEIVED
        )
        row.status = target
        row.completion_note = None
        row.status_changed_at = moment
        row.status_changed_by_user_id = actor_user_id
        await session.commit()
        await session.refresh(row)
        return row, True, previous

    if action not in _TRANSITIONS:
        raise PrivacyRequestTransitionError(previous, action)
    allowed_from, target = _TRANSITIONS[action]
    if previous == target:
        return row, False, previous
    if previous not in allowed_from:
        raise PrivacyRequestTransitionError(previous, action)
    if action in _NOTE_REQUIRED_ACTIONS and not cleaned_note:
        raise PrivacyRequestValidationError(
            "A note saying what was done, or why the request was "
            "refused, is required to close a privacy request."
        )
    if len(cleaned_note) > 1000:
        raise PrivacyRequestValidationError("Note is too long (1000 characters).")

    row.status = target
    row.status_changed_at = moment
    row.status_changed_by_user_id = actor_user_id
    if action == "mark_verified":
        row.identity_verified_at = moment
        row.identity_verified_by_user_id = actor_user_id
        if row.assigned_to_user_id is None:
            row.assigned_to_user_id = actor_user_id
            row.assigned_at = moment
    elif action in _NOTE_REQUIRED_ACTIONS:
        row.completion_note = cleaned_note
    await session.commit()
    await session.refresh(row)
    return row, True, previous


async def assign_privacy_request(
    session: AsyncSession,
    request_id: uuid.UUID,
    *,
    assignee_user_id: Optional[uuid.UUID],
    now: Optional[datetime] = None,
) -> tuple[DataSubjectRequest, bool, Optional[str]]:
    """Assign one open request to a platform administrator, or unassign.

    Same fail-closed rule as support tickets: the assignee must be
    an existing, active, non-deleted platform administrator. A
    closed request cannot be (re)assigned — reopen it first.
    """
    row = await _locked_request(session, request_id)
    previous = str(row.assigned_to_user_id) if row.assigned_to_user_id else None
    if row.status in PrivacyRequestStatus.CLOSED:
        raise PrivacyRequestTransitionError(row.status, "assign")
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
            raise PrivacyRequestAssigneeError(
                "Assignee must be an active platform administrator."
            )
    if assignee_user_id == row.assigned_to_user_id:
        return row, False, previous
    moment = _aware(now) or datetime.now(timezone.utc)
    row.assigned_to_user_id = assignee_user_id
    row.assigned_at = moment if assignee_user_id is not None else None
    await session.commit()
    await session.refresh(row)
    return row, True, previous
