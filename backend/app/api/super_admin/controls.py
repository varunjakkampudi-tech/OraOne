"""Super Admin feature flags, products, entitlements, secrets and cross-tenant resource endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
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
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.super_admin.deps import (
    PlatformAdminContext,
    get_platform_admin,
)
from app.database.session import get_db
from app.services import entitlements as ent
from app.services import platform_admin as svc
from app.api.super_admin.helpers import _audit

router = APIRouter(prefix="/api/super-admin", tags=["super-admin"])


class FeatureFlagPatch(BaseModel):
    enabled: Optional[bool] = None
    rollout_percentage: Optional[int] = None


@router.get("/feature-flags")
async def get_feature_flags(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await svc.list_feature_flags(db)


@router.patch("/feature-flags/{key}")
async def patch_feature_flag(
    key: str,
    payload: FeatureFlagPatch,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    result = await svc.set_feature_flag(
        db,
        key,
        enabled=payload.enabled,
        rollout_percentage=payload.rollout_percentage,
        admin_user_id=admin.user_id,
    )
    _audit(
        admin,
        "update",
        "feature_flag",
        resource_id=key,
        enabled=payload.enabled,
        rollout=payload.rollout_percentage,
    )
    return result


class ProductPatch(BaseModel):
    status: Optional[str] = None
    visibility: Optional[str] = None
    version: Optional[str] = None
    release_notes: Optional[str] = None
    default_enabled: Optional[bool] = None
    display_name: Optional[str] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    documentation_url: Optional[str] = None
    sort_order: Optional[int] = None
    reason: Optional[str] = None


class OrgEntitlementPatch(BaseModel):
    enabled: bool
    reason: Optional[str] = None


@router.get("/products")
async def get_products(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    products = await ent.list_products(db)
    return [ent.product_to_dict(p) for p in products]


@router.get("/entitlements/overview")
async def get_entitlements_overview(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Per-product adoption analytics across every organization."""
    return await ent.entitlement_overview(db)


@router.get("/authz-metrics")
async def get_authz_metrics(
    fmt: Optional[str] = None,
    admin: PlatformAdminContext = Depends(get_platform_admin),
) -> Any:
    """Authorization + entitlement-cache metrics (in-process registry).

    Returns JSON by default; pass ``?fmt=prometheus`` for text exposition.
    Surfaces cache hit/miss, authorization latency, denials, maintenance
    blocks and feature-flag evaluations.
    """
    from app.services import metrics as _metrics

    if (fmt or "").lower() in {"prom", "prometheus", "text"}:
        return PlainTextResponse(_metrics.prometheus_text())
    return _metrics.snapshot()


@router.patch("/products/{key}")
async def patch_product(
    key: str,
    payload: ProductPatch,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    result = await ent.set_product(
        db,
        key,
        status=payload.status,
        visibility=payload.visibility,
        version=payload.version,
        release_notes=payload.release_notes,
        default_enabled=payload.default_enabled,
        display_name=payload.display_name,
        description=payload.description,
        icon=payload.icon,
        documentation_url=payload.documentation_url,
        sort_order=payload.sort_order,
    )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown product '{key}'."
        )
    _audit(
        admin,
        "update",
        "product",
        resource_id=key,
        before=result["before"],
        after=result["after"],
        request=request,
        reason=payload.reason,
    )
    return result


@router.get("/customers/{organization_id}/entitlements")
async def get_customer_entitlements(
    organization_id: str,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    try:
        org_uuid = uuid.UUID(organization_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid organization id.",
        )
    return await ent.get_org_products(db, org_uuid)


@router.patch("/customers/{organization_id}/entitlements/{product_key}")
async def patch_customer_entitlement(
    organization_id: str,
    product_key: str,
    payload: OrgEntitlementPatch,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        org_uuid = uuid.UUID(organization_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid organization id.",
        )
    result = await ent.set_org_entitlement(
        db,
        org_uuid,
        product_key,
        enabled=payload.enabled,
        admin_user_id=admin.user_id,
    )
    _audit(
        admin,
        "update",
        "org_entitlement",
        resource_id=f"{organization_id}:{product_key}",
        before=result.get("before"),
        after=result.get("after"),
        request=request,
        reason=payload.reason,
    )
    return result


@router.get("/secrets")
async def get_secrets(
    admin: PlatformAdminContext = Depends(get_platform_admin),
) -> dict[str, Any]:
    _audit(admin, "read", "platform_secrets")
    return svc.secrets_inventory()


@router.get("/resources/{kind}")
async def get_resource(
    kind: str,
    q: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.list_resource(db, kind, q=q, limit=limit)
