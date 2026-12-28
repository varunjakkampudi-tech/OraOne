"""Super Admin conversations, audit logs, billing, usage, security, infrastructure and releases endpoints (split from routes.py)."""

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
    Request,
    status,
)
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.super_admin.deps import (
    PlatformAdminContext,
    get_platform_admin,
    require_backup_recording_token,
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


class BackupStatusRecordIn(BaseModel):
    """One backup / restore-drill outcome reported by the host or an admin.

    ``location_label`` is a plain label (for example "host backup
    directory"), never a path or URL; failures carry a short
    ``error_code``, never a raw message. Validation lives in
    ``app.services.platform_admin.backup_records``.
    """

    kind: str
    status: str
    mode: Optional[str] = None
    occurred_at: Optional[str] = None
    size_bytes: Optional[int] = None
    location_label: Optional[str] = None
    alembic_revision: Optional[str] = None
    error_code: Optional[str] = None
    idempotency_key: Optional[str] = None


async def _record_backup_status(
    payload: BackupStatusRecordIn, db: AsyncSession, *, source: str
) -> JSONResponse:
    from app.services.platform_admin.backup_records import (
        BackupRecordError,
        record_dict,
    )

    try:
        row, created = await svc.record_backup_status(
            db, payload.model_dump(), source=source
        )
    except BackupRecordError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        ) from None
    return JSONResponse(
        status_code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        content={"record": record_dict(row), "created": created},
    )


@router.get("/backup-status")
async def get_backup_status(
    limit: int = Query(20, ge=1, le=100),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Recorded backup/restore-drill state plus recent records.

    No record means never recorded (unknown), never a fabricated
    success; staleness and failure warnings are explicit. Audit-logged.
    """
    _audit(admin, "read", "platform_backup_status")
    summary = await svc.backup_record_summary(db)
    return {**summary, "recent": await svc.recent_backup_records(db, limit)}


@router.post("/backup-status")
async def post_backup_status_admin(
    payload: BackupStatusRecordIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Record a manual backup/restore-drill outcome (audit-logged)."""
    response = await _record_backup_status(payload, db, source="admin")
    _audit(
        admin,
        "create",
        "platform_backup_status",
        request=request,
        after={"kind": payload.kind, "status": payload.status},
    )
    return response


# Host scripts have no user session: they authenticate with the shared
# recording token instead of a platform-admin login. Fail-closed when
# the token is not configured (see require_backup_recording_token).
internal_router = APIRouter(prefix="/api/internal", tags=["internal"])


@internal_router.post("/backup-status")
async def post_backup_status_host(
    payload: BackupStatusRecordIn,
    _auth: None = Depends(require_backup_recording_token),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Record one host backup/restore-drill run (token-authenticated)."""
    from app.services.audit import audit

    response = await _record_backup_status(payload, db, source="host")
    audit(
        "create",
        resource="platform_backup_status",
        organization_id="platform",
        user_id=None,
        meta={
            "actor": "host_backup_script",
            "kind": payload.kind,
            "status": payload.status,
        },
    )
    return response
