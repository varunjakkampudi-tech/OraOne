"""Booking requests for the active project (team side).

Visitors create requests through the public widget endpoint
(``POST /api/widget/booking-request``); the team works them here. Every
query is scoped to the caller's organization and active project, so a
request from another tenant or project is indistinguishable from a
missing one. Reads use the leads read permission and changes the leads
write permission, because booking requests are lead follow-ups — the
same rule the escalation inbox follows.

Confirming is a deliberate team action here; capture never confirms.
Confirming (or rescheduling a confirmed booking) into a time another
confirmed booking already covers is refused with 409 naming the
conflicting time, unless the update sets ``override_slot_conflict``.
"""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Permission
from app.database.models.booking_request import (
    BookingRequest,
    BookingRequestStatus,
)
from app.database.session import get_db
from app.middleware.org_context import OrgContext
from app.middleware.project_context import ProjectContext, get_current_project
from app.schemas.booking_requests import (
    BookingRequestRead,
    BookingRequestUpdate,
)
from app.services import booking_request_service, notifications
from app.services.audit import audit
from app.services.authorization import require_permission
from app.services.search_terms import ilike

router = APIRouter(prefix="/api/booking-requests", tags=["booking-requests"])


def _to_read(row: BookingRequest) -> BookingRequestRead:
    return BookingRequestRead(
        id=row.id,
        organization_id=row.organization_id,
        project_id=row.project_id,
        widget_id=row.widget_id,
        conversation_id=row.conversation_id,
        lead_id=row.lead_id,
        service_name=row.service_name,
        preferred_at=row.preferred_at,
        preferred_text=row.preferred_text,
        scheduled_at=row.scheduled_at,
        contact_name=row.contact_name,
        contact_email=row.contact_email,
        contact_phone=row.contact_phone,
        notes=row.notes,
        status=row.status,
        owner_note=row.owner_note,
        status_changed_at=row.status_changed_at,
        status_changed_by=row.status_changed_by,
        source=row.source,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _project_scope(query, pctx: ProjectContext):
    return query.where(BookingRequest.organization_id == pctx.organization_id).where(
        BookingRequest.project_id == pctx.project_id
    )


async def _load(
    session: AsyncSession, pctx: ProjectContext, booking_request_id: uuid.UUID
) -> BookingRequest:
    row = await session.scalar(
        _project_scope(
            select(BookingRequest).where(BookingRequest.id == booking_request_id),
            pctx,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking request not found.",
        )
    return row


@router.get(
    "", response_model=list[BookingRequestRead], summary="List booking requests"
)
async def list_booking_requests(
    q: Optional[str] = Query(default=None, max_length=200),
    status_: Optional[str] = Query(default=None, alias="status"),
    lead_id: Optional[uuid.UUID] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: OrgContext = Depends(require_permission(Permission.LEADS_READ)),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> list[BookingRequestRead]:
    query = _project_scope(select(BookingRequest), pctx)
    if status_:
        cleaned = status_.strip().lower()
        if cleaned not in BookingRequestStatus.ALL:
            valid = ", ".join(sorted(BookingRequestStatus.ALL))
            raise HTTPException(
                status_code=422,
                detail=f"Invalid status. Allowed: {valid}.",
            )
        query = query.where(BookingRequest.status == cleaned)
    if lead_id is not None:
        query = query.where(BookingRequest.lead_id == lead_id)
    if q and q.strip():
        query = query.where(
            or_(
                ilike(BookingRequest.service_name, q),
                ilike(BookingRequest.contact_name, q),
                ilike(BookingRequest.contact_email, q),
                ilike(BookingRequest.contact_phone, q),
                ilike(BookingRequest.preferred_text, q),
            )
        )
    rows = await session.scalars(
        query.order_by(BookingRequest.created_at.desc(), BookingRequest.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [_to_read(row) for row in rows.all()]


@router.get(
    "/{booking_request_id}",
    response_model=BookingRequestRead,
    summary="Get a booking request",
)
async def get_booking_request(
    booking_request_id: uuid.UUID,
    _: OrgContext = Depends(require_permission(Permission.LEADS_READ)),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> BookingRequestRead:
    return _to_read(await _load(session, pctx, booking_request_id))


@router.patch(
    "/{booking_request_id}",
    response_model=BookingRequestRead,
    summary="Confirm, decline, cancel or reopen a booking request",
)
async def update_booking_request(
    booking_request_id: uuid.UUID,
    payload: BookingRequestUpdate,
    background_tasks: BackgroundTasks,
    _: OrgContext = Depends(require_permission(Permission.LEADS_WRITE)),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> BookingRequestRead:
    if (
        payload.status == BookingRequestStatus.confirmed
        or "scheduled_at" in payload.model_fields_set
    ):
        # Serialise confirms/reschedules in this project so two team
        # members cannot both pass the slot-conflict check at once.
        await booking_request_service.lock_slot_scope(
            session,
            organization_id=pctx.organization_id,
            project_id=pctx.project_id,
        )
    row = await _load(session, pctx, booking_request_id)
    previous = row.status
    previous_scheduled_at = row.scheduled_at
    # Slot-conflict guard, checked before anything is mutated so a
    # refused confirm leaves the request exactly as it was. It applies
    # to a fresh confirm and to rescheduling an already-confirmed
    # booking; note-only edits and same-status retries are never
    # blocked, even if an earlier override created an overlap.
    resulting_status = payload.status or row.status
    scheduled_at_set = "scheduled_at" in payload.model_fields_set
    rescheduling = (
        resulting_status == BookingRequestStatus.confirmed
        and scheduled_at_set
        and payload.scheduled_at is not None
        and payload.scheduled_at != row.scheduled_at
    )
    confirming = (
        payload.status == BookingRequestStatus.confirmed
        and row.status != BookingRequestStatus.confirmed
        and payload.status
        in booking_request_service.ALLOWED_TRANSITIONS.get(row.status, set())
    )
    if (confirming or rescheduling) and not payload.override_slot_conflict:
        target_start = (
            payload.scheduled_at
            if scheduled_at_set and payload.scheduled_at is not None
            else row.scheduled_at or row.preferred_at
        )
        try:
            await booking_request_service.check_slot_conflict(
                session,
                row,
                start=target_start,
                display_tz=(
                    payload.scheduled_at.tzinfo
                    if scheduled_at_set and payload.scheduled_at is not None
                    else None
                ),
            )
        except booking_request_service.BookingSlotConflict as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=str(exc)
            ) from exc
    try:
        booking_request_service.apply_status_change(
            row,
            new_status=payload.status,
            scheduled_at=payload.scheduled_at,
            scheduled_at_set="scheduled_at" in payload.model_fields_set,
            owner_note=payload.owner_note,
            owner_note_set="owner_note" in payload.model_fields_set,
            actor_user_id=pctx.user_id,
        )
    except booking_request_service.BookingRequestConflict as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except booking_request_service.BookingRequestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        await session.commit()
    except IntegrityError as exc:
        # Reopening can collide with a newer live request for the same
        # contact, service and preferred time (partial unique index).
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "A newer open booking request for the same contact, "
                "service and preferred time already exists."
            ),
        ) from exc
    await session.refresh(row)
    if row.status != previous:
        # Tell the other owners/admins after the commit, off the response
        # path. A same-status retry reaches here with no change and sends
        # nothing; a mail failure can never undo or break the update.
        background_tasks.add_task(
            notifications.notify_booking_request_status_changed_by_id,
            row.id,
            previous_status=previous,
            new_status=row.status,
            changed_at=row.status_changed_at,
            scheduled_at=row.scheduled_at,
            actor_user_id=pctx.user_id,
        )
        audit(
            "update",
            resource="booking_request",
            organization_id=str(pctx.organization_id),
            user_id=str(pctx.user_id),
            meta={
                "booking_request_id": str(row.id),
                "from_status": previous,
                "to_status": row.status,
                "slot_conflict_override": bool(payload.override_slot_conflict),
            },
        )
    elif (
        payload.override_slot_conflict
        and row.status == BookingRequestStatus.confirmed
        and row.scheduled_at != previous_scheduled_at
    ):
        # An override reschedule changes no status, but deliberately
        # double-booking a time must still leave an audit record.
        audit(
            "update",
            resource="booking_request",
            organization_id=str(pctx.organization_id),
            user_id=str(pctx.user_id),
            meta={
                "booking_request_id": str(row.id),
                "from_status": previous,
                "to_status": row.status,
                "slot_conflict_override": True,
                "scheduled_at": (
                    row.scheduled_at.isoformat() if row.scheduled_at else None
                ),
            },
        )
    return _to_read(row)
