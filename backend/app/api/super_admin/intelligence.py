"""Super Admin platform-intelligence endpoints (split from routes.py)."""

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
from app.services import platform_intelligence as intel
from app.api.super_admin.helpers import _audit

router = APIRouter(prefix="/api/super-admin", tags=["super-admin"])


@router.get("/cost-optimization")
async def get_cost_optimization(
    days: int = Query(30, ge=1, le=90),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _audit(admin, "read", "platform_cost")
    return await intel.cost_optimization(db, days=days)


@router.get("/quality")
async def get_quality(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await intel.quality_monitoring(db)


@router.get("/self-improvement")
async def get_self_improvement(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await intel.self_improvement(db)


@router.get("/benchmarking")
async def get_benchmarking(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await intel.benchmarking(db)


@router.get("/health-monitor")
async def get_health_monitor(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await intel.health_monitor(db)


@router.get("/fraud")
async def get_fraud(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _audit(admin, "read", "platform_fraud")
    return await intel.fraud_detection(db)


@router.get("/compliance")
async def get_compliance(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await intel.compliance(db)


@router.get("/tenant-isolation")
async def get_tenant_isolation(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await intel.tenant_isolation(db)
