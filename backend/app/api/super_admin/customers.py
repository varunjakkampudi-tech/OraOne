"""Super Admin customers, platform users and support inbox endpoints (split from routes.py)."""

from __future__ import annotations

from typing import (
    Any,
    Optional,
)
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy import (
    ColumnElement,
    func,
    or_,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.super_admin.deps import (
    PlatformAdminContext,
    get_platform_admin,
)
from app.database.models.contact import ContactSubmission, SupportTicketStatus
from app.database.models.user import User, UserRole
from app.database.session import get_db
from app.services import platform_admin as svc
from app.api.super_admin.helpers import _audit

router = APIRouter(prefix="/api/super-admin", tags=["super-admin"])


@router.get("/customers")
async def get_customers(
    q: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _audit(admin, "read", "platform_customers", q=q)
    return await svc.customers(db, q=q, limit=limit, offset=offset)


@router.get("/customers/{org_id}")
async def get_customer_detail(
    org_id: str,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    data = await svc.customer_detail(db, org_id)
    if data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found."
        )
    _audit(admin, "read", "platform_customer", resource_id=org_id)
    return data


def _name_email_search(q: Optional[str]) -> Optional[ColumnElement[bool]]:
    """Case-insensitive name/email match for a directory search term.

    LIKE wildcards in the term are escaped so a search for ``%`` or ``_``
    matches those characters literally, never every row.
    """
    if not q or not q.strip():
        return None
    escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    return or_(
        User.email.ilike(pattern, escape="\\"),
        User.full_name.ilike(pattern, escape="\\"),
    )


@router.get("/users")
async def get_users(
    q: Optional[str] = Query(None, max_length=200),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Paginated platform user directory (``super_admin``/``admin`` only).

    Returns identity and account-state fields only — never credential or
    token material (``password_hash``, ``auth_subject``). Soft-deleted
    accounts are excluded. Newest first.
    """
    conditions: list[ColumnElement[bool]] = [User.deleted_at.is_(None)]
    search = _name_email_search(q)
    if search is not None:
        conditions.append(search)
    total = int(
        await db.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
    )
    rows = (
        await db.scalars(
            select(User)
            .where(*conditions)
            .order_by(User.created_at.desc(), User.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    _audit(admin, "read", "platform_users", q=q, limit=limit, offset=offset)
    return {
        "items": [
            {
                "id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role.value,
                "status": user.status.value,
                "is_email_verified": bool(user.is_email_verified),
                "last_login_at": (
                    user.last_login_at.isoformat() if user.last_login_at else None
                ),
                "created_at": (
                    user.created_at.isoformat() if user.created_at else None
                ),
            }
            for user in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/administrators")
async def get_administrators(
    q: Optional[str] = Query(None, max_length=200),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Paginated platform administrator directory (``super_admin``/``admin`` only).

    The server-side counterpart of the support-ticket assignee picker:
    only non-deleted accounts whose platform role is ``super_admin`` or
    ``admin`` are listed, so every administrator is reachable however
    many ordinary user accounts exist. Suspended administrators stay
    listed (with their status) so existing assignees still resolve to a
    name; assignment itself remains restricted to active administrators
    by the assign endpoint. Identity fields only — never credential or
    token material. Ordered by email for a stable picker.
    """
    conditions: list[ColumnElement[bool]] = [
        User.deleted_at.is_(None),
        User.role.in_([UserRole.super_admin, UserRole.admin]),
    ]
    search = _name_email_search(q)
    if search is not None:
        conditions.append(search)
    total = int(
        await db.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
    )
    rows = (
        await db.scalars(
            select(User)
            .where(*conditions)
            .order_by(func.lower(User.email).asc(), User.id.asc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    _audit(admin, "read", "platform_administrators", q=q, limit=limit, offset=offset)
    return {
        "items": [
            {
                "id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role.value,
                "status": user.status.value,
            }
            for user in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/contact-submissions")
async def get_contact_submissions(
    q: Optional[str] = Query(None, max_length=200),
    type: Optional[str] = Query(None, max_length=20),
    ticket_status: Optional[str] = Query(
        None,
        alias="status",
        pattern="^(new|in_progress|resolved)$",
        description="Narrow the list to one ticket workflow state.",
    ),
    assigned_to: Optional[UUID] = Query(
        None, description="Narrow the list to one assignee (platform admin id)."
    ),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Paginated public-form submissions (``super_admin``/``admin`` only).

    These are the rows ``POST /api/contact`` stores (contact, demo and sales
    requests). This is the read path behind the admin Support page; each
    row carries its ticket workflow state (``new`` / ``in_progress`` /
    ``resolved``) and assignee, and ``by_status`` counts every state
    under the search/type filters (zero included) so the console filter
    never hides an empty state. The audit record carries the filter
    shape only, never submission content.
    """
    conditions = []
    if type and type.strip():
        conditions.append(ContactSubmission.type == type.strip())
    if q and q.strip():
        escaped = (
            q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                ContactSubmission.name.ilike(pattern, escape="\\"),
                ContactSubmission.email.ilike(pattern, escape="\\"),
                ContactSubmission.company.ilike(pattern, escape="\\"),
                ContactSubmission.message.ilike(pattern, escape="\\"),
            )
        )
    by_status_rows = (
        await db.execute(
            select(ContactSubmission.ticket_status, func.count(ContactSubmission.id))
            .where(*conditions)
            .group_by(ContactSubmission.ticket_status)
        )
    ).all()
    status_counts = {row[0]: int(row[1]) for row in by_status_rows}
    if ticket_status is not None:
        conditions.append(ContactSubmission.ticket_status == ticket_status)
    if assigned_to is not None:
        conditions.append(ContactSubmission.assigned_to_user_id == assigned_to)
    total = int(
        await db.scalar(
            select(func.count()).select_from(ContactSubmission).where(*conditions)
        )
        or 0
    )
    rows = (
        await db.scalars(
            select(ContactSubmission)
            .where(*conditions)
            .order_by(ContactSubmission.created_at.desc(), ContactSubmission.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    _audit(
        admin,
        "read",
        "contact_submissions",
        q=q,
        type=type,
        status=ticket_status,
        assigned_to=str(assigned_to) if assigned_to else None,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [svc.support_ticket_dict(row) for row in rows],
        "by_status": [
            {"status": state, "count": status_counts.get(state, 0)}
            for state in SupportTicketStatus.ALL
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


class SupportTicketResolveIn(BaseModel):
    """Optional operator note stored with the resolution."""

    note: Optional[str] = Field(default=None, max_length=1000)


class SupportTicketAssignIn(BaseModel):
    """Assignee platform-admin id, or null to unassign."""

    assignee_user_id: Optional[UUID] = None


async def _transition_support_ticket(
    ticket_id: UUID,
    request: Request,
    admin: PlatformAdminContext,
    db: AsyncSession,
    *,
    action: str,
    note: Optional[str] = None,
) -> dict[str, Any]:
    """Shared start/resolve/reopen handler: state machine + audit.

    The platform-admin dependency has already verified the role and
    stamped the RLS service context. Invalid transitions answer 409
    with the current state; repeating the current state's move is an
    idempotent 200 with ``changed: false`` and the original actor and
    timestamp preserved. The audit record carries status/assignee ids
    only, never submission content or the resolution note text.
    """
    try:
        row, changed, previous = await svc.transition_support_ticket(
            db, ticket_id, action=action, actor_user_id=admin.user_id, note=note
        )
    except svc.SupportTicketNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support ticket not found.",
        ) from None
    except svc.SupportTicketTransitionError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        ) from None
    result = svc.support_ticket_dict(row)
    _audit(
        admin,
        "update",
        "support_ticket",
        resource_id=str(ticket_id),
        before={"ticket_status": previous},
        after={
            "ticket_status": result["ticket_status"],
            "assigned_to_user_id": result["assigned_to_user_id"],
        },
        request=request,
        ticket_action=action,
        changed=changed,
    )
    return {"ticket": result, "changed": changed}


@router.post("/contact-submissions/{ticket_id}/start")
async def post_support_ticket_start(
    ticket_id: UUID,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Start work on a new ticket; auto-assigns the actor if unassigned."""
    return await _transition_support_ticket(
        ticket_id, request, admin, db, action="start"
    )


@router.post("/contact-submissions/{ticket_id}/resolve")
async def post_support_ticket_resolve(
    ticket_id: UUID,
    payload: SupportTicketResolveIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Resolve an in-progress ticket (audit-logged, idempotent)."""
    return await _transition_support_ticket(
        ticket_id, request, admin, db, action="resolve", note=payload.note
    )


@router.post("/contact-submissions/{ticket_id}/reopen")
async def post_support_ticket_reopen(
    ticket_id: UUID,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Reopen a resolved ticket back to in progress (idempotent)."""
    return await _transition_support_ticket(
        ticket_id, request, admin, db, action="reopen"
    )


@router.post("/contact-submissions/{ticket_id}/assign")
async def post_support_ticket_assign(
    ticket_id: UUID,
    payload: SupportTicketAssignIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Assign a ticket to a platform administrator, or unassign (null).

    The assignee is verified from the database row on every call: an
    unknown, non-administrator, suspended or deleted account is refused
    with 422 and nothing is written. A resolved ticket answers 409 —
    reopen it before reassigning.
    """
    try:
        row, changed, previous_assignee = await svc.assign_support_ticket(
            db, ticket_id, assignee_user_id=payload.assignee_user_id
        )
    except svc.SupportTicketNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support ticket not found.",
        ) from None
    except svc.SupportTicketTransitionError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        ) from None
    except svc.SupportTicketAssigneeError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(e),
        ) from None
    result = svc.support_ticket_dict(row)
    _audit(
        admin,
        "update",
        "support_ticket",
        resource_id=str(ticket_id),
        before={"assigned_to_user_id": previous_assignee},
        after={"assigned_to_user_id": result["assigned_to_user_id"]},
        request=request,
        ticket_action="assign",
        changed=changed,
    )
    return {"ticket": result, "changed": changed}
