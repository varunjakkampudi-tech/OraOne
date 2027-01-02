"""Super Admin voice-latency endpoint (Monitoring page panel).

Read-only and platform-admin gated like every console endpoint. The
audit record carries the requested limit only; no transcript text or
caller detail is returned or logged.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.super_admin.deps import PlatformAdminContext, get_platform_admin
from app.api.super_admin.helpers import _audit
from app.database.session import get_db
from app.services import platform_admin as svc
from app.services.platform_admin.voice_latency import VoiceLatencyUnavailable

router = APIRouter(prefix="/api/super-admin", tags=["super-admin"])


@router.get("/voice/latency")
async def get_voice_latency(
    limit: int = Query(50, ge=1, le=200),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Per-turn latency for the newest recorded voice replies.

    An empty turn list is the honest state before any voice call has
    been answered; an unreadable store answers 503 instead of
    pretending there were no calls.
    """
    _audit(admin, "read", "platform_voice_latency", limit=limit)
    try:
        return await svc.voice_turn_latency(db, limit=limit)
    except VoiceLatencyUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voice latency data is unavailable right now. Please retry.",
        ) from None
