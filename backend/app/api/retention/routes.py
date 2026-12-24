"""Customer retention list for the active project (team side).

Folds the project's leads, conversations and booking requests into one
customer list — who is recent, who keeps coming back, who has gone
quiet — with a plain-language suggested next step per customer. Every
query is scoped to the caller's organization and active project, reads
use the leads read permission (the same rule booking requests follow),
and this endpoint never messages a customer.

Each source is read newest-first up to a cap; when a cap is hit the
response says ``truncated: true`` instead of presenting partial counts
as complete.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Permission
from app.database.models.booking_request import BookingRequest
from app.database.models.conversation import Conversation
from app.database.models.do_not_contact import DoNotContact
from app.database.models.lead import Lead
from app.database.session import get_db
from app.middleware.org_context import OrgContext
from app.middleware.project_context import ProjectContext, get_current_project
from app.schemas.retention import (
    RetentionCounts,
    RetentionCustomerRead,
    RetentionCustomersRead,
)
from app.services import retention
from app.services.authorization import require_permission
from app.services.contact_policy_service import normalise_value

router = APIRouter(prefix="/api/retention", tags=["retention"])

# Newest rows read per source. One extra row is fetched so truncation is
# detected exactly rather than guessed from a full page.
_SOURCE_CAP = 2000


async def _read_source(session: AsyncSession, query) -> tuple[list, bool]:
    rows = list((await session.scalars(query.limit(_SOURCE_CAP + 1))).all())
    return rows[:_SOURCE_CAP], len(rows) > _SOURCE_CAP


@router.get(
    "/customers",
    response_model=RetentionCustomersRead,
    summary="Customers by retention segment, with a suggested next step",
)
async def retention_customers(
    segment: Optional[str] = Query(
        default=None, description="inactive | repeat | recent; omit for everyone"
    ),
    limit: int = Query(default=100, ge=1, le=500),
    _: OrgContext = Depends(require_permission(Permission.LEADS_READ)),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> RetentionCustomersRead:
    """Identified customers from leads, conversations and booking requests.

    ``segment=inactive`` is longest-quiet first (no activity for at
    least 60 days), ``repeat`` is most visits first, ``recent`` and the
    unfiltered list are most recently active first. ``counts`` covers
    every identified customer before filtering, so segment tabs need no
    second request. Customers who asked not to be contacted are flagged
    and never given a reach-out suggestion.
    """
    cleaned_segment = segment.strip().lower() if segment else None
    if cleaned_segment is not None and cleaned_segment not in retention.SEGMENTS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid segment {segment!r}. Allowed: {', '.join(retention.SEGMENTS)}.",
        )

    leads, leads_truncated = await _read_source(
        session,
        select(Lead)
        .where(Lead.organization_id == pctx.organization_id)
        .where(Lead.project_id == pctx.project_id)
        .where(Lead.deleted_at.is_(None))
        .order_by(Lead.created_at.desc(), Lead.id.desc()),
    )
    conversations, conversations_truncated = await _read_source(
        session,
        select(Conversation)
        .where(Conversation.organization_id == pctx.organization_id)
        .where(Conversation.project_id == pctx.project_id)
        .where(Conversation.deleted_at.is_(None))
        # The team's own AI chat threads carry an owner; customer
        # conversations do not.
        .where(Conversation.user_id.is_(None))
        .order_by(Conversation.created_at.desc(), Conversation.id.desc()),
    )
    booking_requests, bookings_truncated = await _read_source(
        session,
        select(BookingRequest)
        .where(BookingRequest.organization_id == pctx.organization_id)
        .where(BookingRequest.project_id == pctx.project_id)
        .order_by(BookingRequest.created_at.desc(), BookingRequest.id.desc()),
    )

    # One do-not-contact lookup for every contact value in scope, in the
    # stored normalised form, so suggestions never tell the team to reach
    # out to someone who opted out.
    contact_values = {
        value
        for value in (
            [normalise_value(lead.email) for lead in leads]
            + [normalise_value(lead.phone) for lead in leads]
            + [normalise_value(c.customer_email) for c in conversations]
            + [normalise_value(c.customer_phone) for c in conversations]
            + [normalise_value(b.contact_email) for b in booking_requests]
            + [normalise_value(b.contact_phone) for b in booking_requests]
        )
        if value
    }
    do_not_contact: dict[str, set[str]] = {}
    if contact_values:
        rows = (
            await session.execute(
                select(DoNotContact.normalised_value, DoNotContact.channel_scope)
                .where(DoNotContact.organization_id == pctx.organization_id)
                .where(DoNotContact.normalised_value.in_(sorted(contact_values)))
            )
        ).all()
        for normalised_value, channel_scope in rows:
            do_not_contact.setdefault(normalised_value, set()).add(channel_scope)

    result = retention.retention_customers(
        leads,
        conversations,
        booking_requests,
        segment=cleaned_segment,
        limit=limit,
        do_not_contact=do_not_contact,
    )
    return RetentionCustomersRead(
        segment=cleaned_segment,
        total=result.total,
        counts=RetentionCounts(**result.counts),
        truncated=leads_truncated or conversations_truncated or bookings_truncated,
        customers=[
            RetentionCustomerRead(
                customer_key=customer.customer_key,
                name=customer.name,
                email=customer.email,
                phone=customer.phone,
                segments=list(customer.segments),
                first_seen_at=customer.first_seen_at,
                last_activity_at=customer.last_activity_at,
                days_since_last_activity=customer.days_since_last_activity,
                visit_count=customer.visit_count,
                lead_count=customer.lead_count,
                conversation_count=customer.conversation_count,
                booking_request_count=customer.booking_request_count,
                confirmed_booking_count=customer.confirmed_booking_count,
                open_booking_request_count=customer.open_booking_request_count,
                last_service_name=customer.last_service_name,
                next_action=customer.next_action,
                next_action_text=customer.next_action_text,
                do_not_contact=customer.do_not_contact,
                do_not_contact_channels=list(customer.do_not_contact_channels),
                lead_ids=list(customer.lead_ids),
                conversation_ids=list(customer.conversation_ids),
                booking_request_ids=list(customer.booking_request_ids),
            )
            for customer in result.customers
        ],
    )
