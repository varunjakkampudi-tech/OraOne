"""Super Admin customers, platform users and support inbox endpoints (split from routes.py)."""

from __future__ import annotations

from typing import (
    Any,
    Optional,
)
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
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
from app.database.models.contact import ContactSubmission
from app.database.models.user import User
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
    if q and q.strip():
        escaped = (
            q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                User.email.ilike(pattern, escape="\\"),
                User.full_name.ilike(pattern, escape="\\"),
            )
        )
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


@router.get("/contact-submissions")
async def get_contact_submissions(
    q: Optional[str] = Query(None, max_length=200),
    type: Optional[str] = Query(None, max_length=20),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Paginated public-form submissions (``super_admin``/``admin`` only).

    These are the rows ``POST /api/contact`` stores (contact, demo and sales
    requests). Until now they were only visible in the database or in the
    optional notification email; this is the read path behind the admin
    Support page. The audit record carries the filter shape only, never
    submission content.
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
        limit=limit,
        offset=offset,
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "name": row.name,
                "email": row.email,
                "company": row.company,
                "message": row.message,
                "type": row.type,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
