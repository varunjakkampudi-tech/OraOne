"""Phase 12 Module 6 + R8 — Organization analytics & observability API.

Org-scoped roll-ups powering the Analytics dashboards: an overview plus per
-module breakdowns (chat, agents, knowledge, RAG, widget, workflows,
integrations, cost, users, executive). Read access requires the
``analytics.read`` permission. Everything is computed live and strictly
scoped by ``organization_id``.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.middleware.org_context import OrgContext, require_permission, require_role
from app.middleware.project_context import ProjectContext, get_current_project
from app.schemas.analytics import OrgAnalyticsResponse
from app.services import admin_analytics_service, analytics_service
from app.services.analytics_service import daily_report_email

router = APIRouter(tags=["analytics"])


@router.get("/api/analytics/overview", response_model=OrgAnalyticsResponse)
async def analytics_overview(
    days: int = Query(30, ge=1, le=90),
    ctx: OrgContext = Depends(require_permission("analytics.read")),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> OrgAnalyticsResponse:
    data = await analytics_service.org_overview(
        session, ctx.organization_id, days, project_id=pctx.project_id
    )
    return OrgAnalyticsResponse(**data)


@router.get("/api/analytics/summary")
async def analytics_summary(
    ctx: OrgContext = Depends(require_role("owner")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """30-day summary for the organisation owner. Counts only; scoped to the caller's org."""
    return await admin_analytics_service.org_summary(session, ctx.organization_id)


@router.get("/api/analytics/daily-report")
async def analytics_daily_report(
    day: date | None = Query(default=None),
    timezone: str = Query("Asia/Kolkata", max_length=64),
    ctx: OrgContext = Depends(require_permission("analytics.read")),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """Owner's daily results: one day vs the previous, counts only.

    Defaults to yesterday in the given timezone (Asia/Kolkata unless
    overridden). No visitor names, contact details or message text.
    """
    try:
        return await analytics_service.daily_report(
            session,
            ctx.organization_id,
            day=day,
            timezone_name=timezone,
            project_id=pctx.project_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


class DailyReportSettingsUpdate(BaseModel):
    enabled: bool
    timezone: str = Field(default="Asia/Kolkata", max_length=64)


@router.get("/api/analytics/daily-report/settings")
async def analytics_daily_report_settings(
    ctx: OrgContext = Depends(require_role("owner", "admin")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """Whether the daily results email is on for this organization."""
    settings = await daily_report_email.get_daily_report_settings(
        session, ctx.organization_id
    )
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
        )
    return settings


@router.put("/api/analytics/daily-report/settings")
async def analytics_daily_report_settings_update(
    payload: DailyReportSettingsUpdate,
    ctx: OrgContext = Depends(require_role("owner", "admin")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """Turn the daily results email on or off (off by default).

    When on, yesterday's counts-only report is emailed to active
    owners/admins at 08:00 in the chosen timezone.
    """
    try:
        settings = await daily_report_email.update_daily_report_settings(
            session,
            ctx.organization_id,
            enabled=payload.enabled,
            timezone_name=payload.timezone,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
        )
    return settings


@router.get("/api/analytics/modules")
async def analytics_modules(
    ctx: OrgContext = Depends(require_permission("analytics.read")),
) -> dict:
    """List the available analytics module keys."""
    return {"modules": sorted(analytics_service.MODULE_FUNCTIONS.keys())}


@router.get("/api/analytics/export")
async def analytics_export(
    module: str = Query("executive"),
    days: int = Query(30, ge=1, le=90),
    format: str = Query("json", pattern="^(json|csv)$"),
    ctx: OrgContext = Depends(require_permission("analytics.read")),
    session: AsyncSession = Depends(get_db),
):
    """Export a module's analytics as JSON or a flattened CSV of its KPIs."""
    fn = analytics_service.MODULE_FUNCTIONS.get(module) or (
        analytics_service.org_overview if module == "overview" else None
    )
    if fn is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown module '{module}'."
        )
    data = await fn(session, ctx.organization_id, days)
    if format == "json":
        return data

    # CSV: flatten the top-level numeric "totals"/"kpis" maps.
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["metric", "value"])
    for section in ("kpis", "totals"):
        for k, v in (data.get(section) or {}).items():
            if isinstance(v, (int, float, str)) or v is None:
                writer.writerow([f"{section}.{k}", v])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=oraone_{module}_{days}d.csv"
        },
    )


@router.get("/api/analytics/{module}")
async def analytics_module(
    module: str,
    days: int = Query(30, ge=1, le=90),
    agent_id: uuid.UUID | None = Query(default=None),
    ctx: OrgContext = Depends(require_permission("analytics.read")),
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> dict:
    fn = analytics_service.MODULE_FUNCTIONS.get(module)
    if fn is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown analytics module '{module}'.",
        )
    if module == "agents":
        return await fn(
            session,
            ctx.organization_id,
            days,
            agent_id=agent_id,
            project_id=pctx.project_id,
        )
    return await fn(session, ctx.organization_id, days)
