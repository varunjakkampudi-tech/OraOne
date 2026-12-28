"""Super Admin conversations, audit logs, billing, usage, security, infrastructure and releases endpoints (split from routes.py)."""

from __future__ import annotations

from typing import (
    Any,
    Optional,
)
from fastapi import (
    APIRouter,
    Depends,
    Query,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.super_admin.deps import (
    PlatformAdminContext,
    get_platform_admin,
)
from app.api.super_admin.helpers import _audit
from app.database.session import get_db
from app.services import platform_admin as svc

router = APIRouter(prefix="/api/super-admin", tags=["super-admin"])


@router.get("/conversations")
async def get_conversations(
    q: Optional[str] = None,
    channel: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await svc.conversations(db, q=q, channel=channel, limit=limit)


@router.get("/audit-logs")
async def get_audit_logs(
    q: Optional[str] = None,
    action: Optional[str] = None,
    resource: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await svc.audit_logs(db, q=q, action=action, resource=resource, limit=limit)


@router.get("/billing")
async def get_billing(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.billing(db)


@router.get("/usage")
async def get_usage(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.usage(db)


@router.get("/security")
async def get_security(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.security(db)


@router.get("/infrastructure")
async def get_infrastructure(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.infrastructure(db)


@router.get("/releases")
async def get_releases(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await svc.releases(db)


@router.get("/console-health")
async def get_console_health(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Real-data operations snapshot for the 20-section console checklist.

    Health/error-rate (vs the <0.5% target), AI usage and stored cost,
    automation runs, security events, support submissions, invoice
    records and backup visibility. Unknown figures are null/not_configured
    with a note, never fabricated. The read is audit-logged.
    """
    _audit(admin, "read", "platform_console_health")
    return await svc.console_health(db)
