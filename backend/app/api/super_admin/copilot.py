"""Super Admin universal search, Ora Copilot and report endpoints (split from routes.py)."""

from __future__ import annotations

from typing import Any
from fastapi import (
    APIRouter,
    Depends,
    Query,
)
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.super_admin.deps import (
    PlatformAdminContext,
    get_platform_admin,
)
from app.database.session import get_db
from app.services import platform_assistant as assistant
from app.api.super_admin.helpers import _audit

router = APIRouter(prefix="/api/super-admin", tags=["super-admin"])


@router.get("/search")
async def universal_search(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(8, ge=1, le=25),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await assistant.universal_search(db, q=q, limit=limit)


class CopilotAsk(BaseModel):
    question: str


@router.post("/copilot")
async def ora_copilot(
    body: CopilotAsk,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _audit(admin, "ask", "ora_copilot", question=body.question[:200])
    return await assistant.ora_copilot(db, question=body.question)


@router.get("/reports/{period}")
async def generate_report(
    period: str,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _audit(admin, "generate", "platform_report", period=period)
    return await assistant.generate_report(db, period=period)
