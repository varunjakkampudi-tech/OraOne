"""Public API auth plumbing, scoping helpers and request bodies (split from routes.py)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import (
    Depends,
    HTTPException,
    Request,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.api_key import ApiKey
from app.database.session import get_db
from app.services import (
    api_key_service,
)


# ── auth plumbing ────────────────────────────────────────────────────────────
def _extract_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            return token
    header_key = request.headers.get("x-api-key")
    if header_key:
        return header_key.strip()
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing API key. Provide 'Authorization: Bearer <key>' or 'X-API-Key'.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_api_key_context(
    request: Request, session: AsyncSession = Depends(get_db)
) -> ApiKey:
    """Authenticate, rate-limit, and stamp last-used for an API key request."""
    raw = _extract_key(request)
    key = await api_key_service.authenticate(session, raw)
    await api_key_service.enforce_rate_limit(session, key)
    await api_key_service.touch_last_used(session, key)
    # Expose context for the access-log middleware.
    request.state.api_ctx = {
        "organization_id": key.organization_id,
        "api_key_id": key.id,
        "key_prefix": key.prefix,
    }
    return key


def require_api_scope(scope: str):
    async def _dep(key: ApiKey = Depends(get_api_key_context)) -> ApiKey:
        api_key_service.require_scope(key, scope)
        return key

    return _dep


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _scoped(model: Any, key: ApiKey) -> list:
    """Extra WHERE clauses that confine a query to the key's project.

    Organization-wide keys (no project) see every project in the organization.
    Project-scoped keys see only their project, on every read and write.
    """
    if key.project_id is None:
        return []
    return [model.project_id == key.project_id]


def _owns(row: Any, key: ApiKey) -> bool:
    """True when a fetched row belongs to the key's organization and, for a
    project-scoped key, to its project."""
    if row is None or row.organization_id != key.organization_id:
        return False
    return key.project_id is None or row.project_id == key.project_id


def _org_wide_only(key: ApiKey) -> None:
    """Usage and analytics are aggregated per organization, so project keys are refused."""
    if key.project_id is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This endpoint is organization-wide. Use an organization-scoped key.",
        )


# ── request bodies ───────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    knowledge_base_ids: Optional[list[uuid.UUID]] = None
    agent_id: Optional[uuid.UUID] = None
    conversation_id: Optional[uuid.UUID] = None
    top_k: int = Field(5, ge=1, le=20)
    model: Optional[str] = None
    temperature: float = Field(0.2, ge=0.0, le=1.0)


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    knowledge_base_ids: Optional[list[uuid.UUID]] = None
    top_k: int = Field(8, ge=1, le=50)
    source_types: Optional[list[str]] = None


class WorkflowRunRequest(BaseModel):
    input: dict[str, Any] = Field(default_factory=dict)
