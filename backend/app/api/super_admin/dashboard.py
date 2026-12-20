"""Super Admin identity and dashboard endpoints (split from routes.py)."""

from __future__ import annotations

from typing import Any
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
from app.database.session import get_db
from app.services import platform_admin as svc

router = APIRouter(prefix="/api/super-admin", tags=["super-admin"])


@router.get("/me")
async def whoami(
    admin: PlatformAdminContext = Depends(get_platform_admin),
) -> dict[str, Any]:
    return {
        "user_id": str(admin.user_id),
        "email": admin.email,
        "full_name": admin.full_name,
        "is_platform_admin": True,
    }


@router.get("/overview")
async def get_overview(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.overview(db)


@router.get("/activity")
async def get_activity(
    limit: int = Query(40, ge=1, le=200),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await svc.activity(db, limit=limit)
