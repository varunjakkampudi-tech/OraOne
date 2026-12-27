"""Phase 12 Module 15 — White-label branding API.

* ``GET  /api/branding``          — current org branding + plan gating.
* ``PUT  /api/branding``          — update branding (validated, plan-gated).
* ``GET  /api/public/branding``   — public-safe branding by org slug/id
  (no auth) for white-labelling customer-facing surfaces.

Reads require ``settings.read``; updates require ``settings.manage``.
"""

from __future__ import annotations

import io
import os
import re
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Permission
from app.database.session import get_db
from app.middleware.org_context import OrgContext, require_permission
from app.schemas.branding import BrandingUpdate, BrandingView, PublicBranding
from app.services import branding_service, storage
from app.services.upload_limits import read_capped
from app.services.audit import audit

router = APIRouter(tags=["branding"])

# Uploaded brand assets: small raster images only. SVG is refused: it is
# active markup (scripts, external references) and is served back from our
# origin, so it cannot be made safe by content checks alone.
_MAX_ASSET_BYTES = 2 * 1024 * 1024  # 2 MB
_ALLOWED_IMAGE_TYPES = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}
# Keys we are willing to serve back: org/<uuid>/branding/<uuid>__<safe-name>
_ASSET_KEY_RE = re.compile(r"^org/[0-9a-fA-F-]{36}/branding/[A-Za-z0-9._-]+$")


def _image_signature_matches(ext: str, body: bytes) -> bool:
    """True when the bytes carry the signature of the claimed image type.

    The declared content type is caller-controlled, and the asset is stored
    and served back from this origin under an image extension, so the bytes
    themselves must look like the raster image they claim to be.
    """
    if ext == "png":
        return body.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == "jpg":
        return body.startswith(b"\xff\xd8\xff")
    if ext == "gif":
        return body.startswith((b"GIF87a", b"GIF89a"))
    if ext == "webp":
        return len(body) >= 12 and body[:4] == b"RIFF" and body[8:12] == b"WEBP"
    return False


def _public_base() -> str:
    """Absolute, externally-reachable base URL for serving brand assets."""
    base = (
        os.environ.get("BACKEND_PUBLIC_URL")
        or os.environ.get("PUBLIC_BACKEND_URL")
        or os.environ.get("BACKEND_URL")
        or "http://localhost:8000"
    )
    return base.rstrip("/")


@router.get("/api/branding", response_model=BrandingView)
async def get_branding(
    ctx: OrgContext = Depends(require_permission(Permission.SETTINGS_READ)),
    session: AsyncSession = Depends(get_db),
) -> BrandingView:
    view = await branding_service.branding_view(session, ctx.organization_id)
    return BrandingView(**view)


@router.put("/api/branding", response_model=BrandingView)
async def update_branding(
    payload: BrandingUpdate,
    ctx: OrgContext = Depends(require_permission(Permission.SETTINGS_MANAGE)),
    session: AsyncSession = Depends(get_db),
) -> BrandingView:
    await branding_service.update_branding(
        session,
        ctx.organization_id,
        brand_name=payload.brand_name,
        logo_url=payload.logo_url,
        icon_url=payload.icon_url,
        primary_color=payload.primary_color,
        accent_color=payload.accent_color,
        support_email=payload.support_email,
        support_url=payload.support_url,
        custom_domain=payload.custom_domain,
        hide_powered_by=payload.hide_powered_by,
    )
    audit(
        "update",
        resource="org_branding",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after={
            "brand_name": payload.brand_name,
            "primary_color": payload.primary_color,
        },
    )
    view = await branding_service.branding_view(session, ctx.organization_id)
    return BrandingView(**view)


async def _upload_brand_asset(
    *, field: str, file: UploadFile, ctx: OrgContext, session: AsyncSession
) -> BrandingView:
    ext = _ALLOWED_IMAGE_TYPES.get((file.content_type or "").lower())
    if not ext:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Upload a PNG, JPG, WEBP or GIF image.",
        )
    body = await read_capped(
        file, _MAX_ASSET_BYTES, detail="Image must be 2 MB or smaller."
    )
    if len(body) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file."
        )
    if not _image_signature_matches(ext, body):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Upload a PNG, JPG, WEBP or GIF image.",
        )

    key = f"org/{ctx.organization_id}/branding/{uuid.uuid4().hex}__{field}.{ext}"
    storage.put_object(key=key, body=io.BytesIO(body), content_type=file.content_type)
    public_url = f"{_public_base()}/api/branding/asset/{key}"

    await branding_service.set_branding_asset(
        session, ctx.organization_id, field=field, url=public_url
    )
    audit(
        "update",
        resource="org_branding",
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after={f"{field}_url": public_url},
    )
    view = await branding_service.branding_view(session, ctx.organization_id)
    return BrandingView(**view)


@router.post("/api/branding/logo", response_model=BrandingView)
async def upload_logo(
    file: UploadFile = File(...),
    ctx: OrgContext = Depends(require_permission(Permission.SETTINGS_MANAGE)),
    session: AsyncSession = Depends(get_db),
) -> BrandingView:
    return await _upload_brand_asset(field="logo", file=file, ctx=ctx, session=session)


@router.post("/api/branding/icon", response_model=BrandingView)
async def upload_icon(
    file: UploadFile = File(...),
    ctx: OrgContext = Depends(require_permission(Permission.SETTINGS_MANAGE)),
    session: AsyncSession = Depends(get_db),
):
    return await _upload_brand_asset(field="icon", file=file, ctx=ctx, session=session)


@router.get("/api/branding/asset/{key:path}")
async def branding_asset(key: str):
    """Serve an uploaded brand asset (public — used by white-label surfaces)."""
    if not _ASSET_KEY_RE.match(key):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    # Local-disk mode: stream the file, guarding against path traversal.
    local = storage.local_path("local://" + key)
    root = storage._local_root().resolve()
    try:
        resolved = local.resolve()
    except OSError:
        resolved = local
    if str(resolved).startswith(str(root)) and resolved.is_file():
        return FileResponse(resolved)
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")


@router.get("/api/public/branding", response_model=PublicBranding)
async def public_branding(
    org: str = Query(..., description="Organization slug or UUID"),
    session: AsyncSession = Depends(get_db),
) -> PublicBranding:
    data = await branding_service.public_branding(session, org_ref=org)
    if data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
        )
    return PublicBranding(**data)
