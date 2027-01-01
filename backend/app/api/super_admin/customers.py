"""Super Admin customers, platform users and support inbox endpoints (split from routes.py)."""

from __future__ import annotations

from datetime import datetime, timezone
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
from app.services import token_service
from app.services.platform_rbac import change_platform_role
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
        "items": [svc.platform_user_dict(user) for user in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/users/{user_id}")
async def get_platform_user_detail(
    user_id: UUID,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """One account's detail (``super_admin``/``admin`` only).

    Identity and account-state fields, workspace memberships with
    their stored role/status, and usage totals for the workspaces the
    account is an active member of (usage is recorded per workspace,
    not per person). Unknown or soft-deleted accounts answer 404,
    matching the users list. Never credential or token material.
    """
    data = await svc.platform_user_detail(db, user_id)
    if data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
        )
    _audit(admin, "read", "platform_user", resource_id=str(user_id))
    return data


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


class PlatformUserRoleIn(BaseModel):
    """Requested platform role (``admin`` / ``manager`` / ``user``)."""

    role: str = Field(min_length=1, max_length=32)


def _revoke_all_sessions(user: User) -> bool:
    """Revoke every session for ``user``; True only when it succeeded.

    Best-effort by design and reported honestly to the caller: a
    suspended account is refused at token refresh and at the
    platform-admin gate even if this revocation could not run.
    """
    try:
        token_service.revoke_all_for_user(user.auth_subject)
    except Exception:  # noqa: BLE001 - reported via the return value
        return False
    return True


async def _set_platform_user_status(
    user_id: UUID,
    request: Request,
    admin: PlatformAdminContext,
    db: AsyncSession,
    *,
    action: str,
) -> dict[str, Any]:
    """Shared suspend/reactivate handler: guard rails + audit.

    Suspension also revokes every session once the status change is
    committed, so access ends at once instead of at token expiry; the
    response and audit record say whether that revocation succeeded.
    """
    try:
        user, changed, previous = await svc.set_platform_user_status(
            db,
            user_id,
            action=action,
            actor_user_id=admin.user_id,
            actor_role=admin.role,
        )
    except svc.PlatformUserNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
        ) from None
    except svc.PlatformUserControlError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from None
    sessions_revoked = _revoke_all_sessions(user) if action == "suspend" else None
    result = svc.platform_user_dict(user)
    _audit(
        admin,
        "update",
        "platform_user",
        resource_id=str(user_id),
        before={"status": previous},
        after={"status": result["status"]},
        request=request,
        user_action=action,
        changed=changed,
        sessions_revoked=sessions_revoked,
    )
    return {"user": result, "changed": changed, "sessions_revoked": sessions_revoked}


@router.post("/users/{user_id}/suspend")
async def post_platform_user_suspend(
    user_id: UUID,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Suspend an account and revoke its sessions (idempotent).

    Refused for the caller's own account, for ``super_admin`` accounts,
    and for peer administrators when the caller is an ``admin``.
    """
    return await _set_platform_user_status(
        user_id, request, admin, db, action="suspend"
    )


@router.post("/users/{user_id}/reactivate")
async def post_platform_user_reactivate(
    user_id: UUID,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return a suspended account to active (idempotent).

    The account signs in again from scratch — suspension revoked its
    sessions and reactivating does not restore them.
    """
    return await _set_platform_user_status(
        user_id, request, admin, db, action="reactivate"
    )


@router.post("/users/{user_id}/sign-out")
async def post_platform_user_sign_out(
    user_id: UUID,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Revoke every session for an account without changing its status.

    Answers 503 when the session store could not revoke, so the
    console never claims a sign-out that did not happen.
    """
    try:
        user = await svc.controllable_platform_user(
            db, user_id, actor_user_id=admin.user_id, actor_role=admin.role
        )
    except svc.PlatformUserNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
        ) from None
    except svc.PlatformUserControlError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from None
    sessions_revoked = _revoke_all_sessions(user)
    _audit(
        admin,
        "update",
        "platform_user",
        resource_id=str(user_id),
        request=request,
        user_action="sign_out",
        sessions_revoked=sessions_revoked,
    )
    if not sessions_revoked:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sessions could not be revoked. Please try again shortly.",
        )
    return {"user": svc.platform_user_dict(user), "sessions_revoked": True}


@router.post("/users/{user_id}/role")
async def post_platform_user_role(
    user_id: UUID,
    payload: PlatformUserRoleIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Change a platform role under the platform-RBAC policy.

    The policy itself lives in ``change_platform_role`` (shared with
    the RBAC API): nobody grants or holds ``super_admin`` through this
    surface, an ``admin`` cannot touch a peer administrator, and
    nobody changes their own role. The response carries the same
    identity fields as the users list — never token material.
    """
    actor = await db.get(User, admin.user_id)
    if actor is None:  # pragma: no cover - the gate just verified the row
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator access required.",
        )
    target_before = await db.get(User, user_id)
    previous_role = target_before.role.value if target_before else None
    user = await change_platform_role(
        db, actor=actor, target_user_id=user_id, new_role=payload.role
    )
    await db.commit()
    result = svc.platform_user_dict(user)
    _audit(
        admin,
        "update",
        "platform_user",
        resource_id=str(user_id),
        before={"role": previous_role},
        after={"role": result["role"]},
        request=request,
        user_action="role_change",
        changed=previous_role != result["role"],
    )
    return {"user": result, "changed": previous_role != result["role"]}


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
    sla: Optional[str] = Query(
        None,
        pattern="^(breached|due_soon|within_target|met|missed|unknown)$",
        description="Narrow the list to one SLA state.",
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
    ``resolved``), assignee and SLA state (start within 24 hours,
    resolution within 72 hours of receipt, derived from the stored
    timestamps at one shared ``now``), and ``by_status`` / ``by_sla``
    count every state under the search/type filters (zero included) so
    the console filters never hide an empty state. The audit record
    carries the filter shape only, never submission content.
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
    # One shared moment for the summary, the filter and every row, so a
    # ticket cannot count as breached in the summary and due soon in
    # the list of the same response.
    now = datetime.now(timezone.utc)
    sla_counts_row = (
        await db.execute(
            select(
                *(
                    func.count(ContactSubmission.id).filter(
                        svc.support_ticket_sla_condition(state, now=now)
                    )
                    for state in svc.SLA_STATES
                )
            ).where(*conditions)
        )
    ).one()
    sla_counts = {
        state: int(sla_counts_row[index] or 0)
        for index, state in enumerate(svc.SLA_STATES)
    }
    if ticket_status is not None:
        conditions.append(ContactSubmission.ticket_status == ticket_status)
    if assigned_to is not None:
        conditions.append(ContactSubmission.assigned_to_user_id == assigned_to)
    if sla is not None:
        conditions.append(svc.support_ticket_sla_condition(sla, now=now))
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
        sla=sla,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [svc.support_ticket_dict(row, now=now) for row in rows],
        "by_status": [
            {"status": state, "count": status_counts.get(state, 0)}
            for state in SupportTicketStatus.ALL
        ],
        "by_sla": [
            {"state": state, "count": sla_counts.get(state, 0)}
            for state in svc.SLA_STATES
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


class SupportTicketReplyIn(BaseModel):
    """One reply draft composed in the console. Recorded, never sent."""

    subject: str = Field(max_length=200)
    body: str = Field(max_length=5000)


@router.get("/contact-submissions/{ticket_id}/replies")
async def get_support_ticket_replies(
    ticket_id: UUID,
    limit: int = Query(50, ge=1, le=100),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Recorded reply drafts for one ticket, newest first.

    Every draft is ``status: draft`` with ``delivery: not_sent`` —
    the platform sends nothing until a support sender identity is
    decided; sending happens from the team mailbox. An unknown
    ticket answers 404. The audit record carries the ticket id and
    count only, never draft text.
    """
    try:
        rows = await svc.list_support_ticket_replies(db, ticket_id, limit=limit)
    except svc.SupportTicketNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support ticket not found.",
        ) from None
    _audit(
        admin,
        "read",
        "support_ticket_replies",
        resource_id=str(ticket_id),
        count=len(rows),
        limit=limit,
    )
    return {
        "items": [svc.support_ticket_reply_dict(row) for row in rows],
        "total": len(rows),
        "limit": limit,
    }


@router.post(
    "/contact-submissions/{ticket_id}/replies",
    status_code=status.HTTP_201_CREATED,
)
async def post_support_ticket_reply(
    ticket_id: UUID,
    payload: SupportTicketReplyIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Record one reply draft against a ticket. Sends nothing.

    The draft is stored with its author and time so the console can
    show what was composed; it is labelled not sent because the
    only configured mail sender is the sign-in code identity and a
    support sender decision is still needed before the platform may
    send customer replies. Empty subject/body answers 422, an
    unknown ticket 404. The audit record carries ids and lengths
    only, never the draft text.
    """
    try:
        row = await svc.create_support_ticket_reply(
            db,
            ticket_id,
            author_user_id=admin.user_id,
            subject=payload.subject,
            body=payload.body,
        )
    except svc.SupportTicketNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support ticket not found.",
        ) from None
    except svc.SupportTicketReplyError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(e),
        ) from None
    result = svc.support_ticket_reply_dict(row)
    _audit(
        admin,
        "create",
        "support_ticket_reply",
        resource_id=result["id"],
        request=request,
        ticket_id=str(ticket_id),
        reply_status=result["status"],
        delivery=result["delivery"],
        subject_length=len(result["subject"]),
        body_length=len(result["body"]),
    )
    return {"reply": result}
