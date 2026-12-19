"""Quota model — measured where a usage source exists, fail-closed otherwise.

Entitlements answer *"may this org use product X?"* (a boolean). Quotas answer
the next question: *"how much of X may they use?"*.

    * :class:`QuotaKey`      — the canonical quota identifiers.
    * :data:`QUOTA_SPECS`    — metadata (label / unit / period) per quota.
    * :data:`DEFAULT_LIMITS` — per-plan default limits (``-1`` == unlimited).
    * :func:`resolve_limit`  — the effective limit for an org/plan+key.
    * :func:`check_quota`    — returns a :class:`QuotaDecision`.

Usage is measured from data the product already records (no new billing
metrics):

    * ``users``      — active organization members.
    * ``projects``   — live (not soft-deleted) projects.
    * ``kb_size_mb`` — summed ``documents.file_size`` of live documents.
    * ``ai_requests``— ``ai_messages`` counter, summed over the current month.
    * ``api_calls``  — ``api_calls`` counter for the current month.

``storage_mb`` has no complete source (recordings and exports are not
metered), so it is unmeasured.

Unmeasured quotas: in production ``check_quota`` returns ``allowed=False`` with
outcome ``"unmeasured"`` and a plain reason, so the request fails closed. In
development the quota is allowed so local work is not blocked. Unlimited plan
limits never need a measurement and are always allowed.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.database.models.document import Document
from app.database.models.organization_member import MemberStatus, OrganizationMember
from app.database.models.project import Project
from app.database.models.usage import UsageCounter

UNLIMITED = -1
UNMEASURED_REASON = "We cannot check this limit yet."
_BYTES_PER_MB = 1024 * 1024


class QuotaKey:
    """Canonical quota identifiers (stable strings, safe for storage)."""

    AI_REQUESTS = "ai_requests"
    KB_SIZE_MB = "kb_size_mb"
    STORAGE_MB = "storage_mb"
    PROJECTS = "projects"
    USERS = "users"
    API_CALLS = "api_calls"

    ALL = (
        AI_REQUESTS,
        KB_SIZE_MB,
        STORAGE_MB,
        PROJECTS,
        USERS,
        API_CALLS,
    )


@dataclass(frozen=True)
class QuotaSpec:
    key: str
    label: str
    unit: str
    period: str  # "month" | "total"
    description: str


QUOTA_SPECS: dict[str, QuotaSpec] = {
    QuotaKey.AI_REQUESTS: QuotaSpec(
        QuotaKey.AI_REQUESTS,
        "AI Requests",
        "requests",
        "month",
        "LLM completions / agent turns per billing period.",
    ),
    QuotaKey.KB_SIZE_MB: QuotaSpec(
        QuotaKey.KB_SIZE_MB,
        "Knowledge Base Size",
        "MB",
        "total",
        "Total stored, indexed knowledge-base content.",
    ),
    QuotaKey.STORAGE_MB: QuotaSpec(
        QuotaKey.STORAGE_MB,
        "Storage",
        "MB",
        "total",
        "Total object storage (uploads, recordings, exports).",
    ),
    QuotaKey.PROJECTS: QuotaSpec(
        QuotaKey.PROJECTS,
        "Projects",
        "projects",
        "total",
        "Concurrent workspaces / projects in the organization.",
    ),
    QuotaKey.USERS: QuotaSpec(
        QuotaKey.USERS,
        "Users",
        "seats",
        "total",
        "Active member seats in the organization.",
    ),
    QuotaKey.API_CALLS: QuotaSpec(
        QuotaKey.API_CALLS,
        "API Calls",
        "calls",
        "month",
        "Public API requests per billing period.",
    ),
}


# Per-plan default limits (-1 == unlimited). A subscription's ``plan.limits``
# JSONB overrides these where present, so ops can tune a single account without
# a code change.
DEFAULT_LIMITS: dict[str, dict[str, int]] = {
    "free": {
        QuotaKey.AI_REQUESTS: 1_000,
        QuotaKey.KB_SIZE_MB: 100,
        QuotaKey.STORAGE_MB: 512,
        QuotaKey.PROJECTS: 1,
        QuotaKey.USERS: 2,
        QuotaKey.API_CALLS: 5_000,
    },
    "starter": {
        QuotaKey.AI_REQUESTS: 25_000,
        QuotaKey.KB_SIZE_MB: 2_048,
        QuotaKey.STORAGE_MB: 10_240,
        QuotaKey.PROJECTS: 3,
        QuotaKey.USERS: 10,
        QuotaKey.API_CALLS: 100_000,
    },
    "business": {
        QuotaKey.AI_REQUESTS: 250_000,
        QuotaKey.KB_SIZE_MB: 20_480,
        QuotaKey.STORAGE_MB: 102_400,
        QuotaKey.PROJECTS: 25,
        QuotaKey.USERS: 100,
        QuotaKey.API_CALLS: 1_000_000,
    },
    "enterprise": {
        QuotaKey.AI_REQUESTS: UNLIMITED,
        QuotaKey.KB_SIZE_MB: UNLIMITED,
        QuotaKey.STORAGE_MB: UNLIMITED,
        QuotaKey.PROJECTS: UNLIMITED,
        QuotaKey.USERS: UNLIMITED,
        QuotaKey.API_CALLS: UNLIMITED,
    },
}

# Fallback plan when an org has no subscription row yet.
_DEFAULT_PLAN = "free"


@dataclass
class QuotaDecision:
    allowed: bool
    key: str
    limit: int  # -1 == unlimited
    used: int
    remaining: int  # -1 == unlimited
    outcome: str  # "allow" | "exceeded" | "unmeasured"
    meta: dict[str, Any] = field(default_factory=dict)


def resolve_limit(
    key: str,
    *,
    plan_code: Optional[str] = None,
    plan_limits: Optional[dict[str, Any]] = None,
) -> int:
    """Effective limit for a quota key: subscription override → plan default."""
    if plan_limits and key in plan_limits:
        try:
            return int(plan_limits[key])
        except (TypeError, ValueError):
            pass
    table = DEFAULT_LIMITS.get(
        (plan_code or _DEFAULT_PLAN), DEFAULT_LIMITS[_DEFAULT_PLAN]
    )
    return int(table.get(key, UNLIMITED))


def _current_month_prefix(now: Optional[datetime] = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


async def _counter_month_total(
    session: AsyncSession, organization_id: uuid.UUID, metric: str
) -> int:
    """Sum a metered counter over the current calendar month (any granularity)."""
    prefix = _current_month_prefix()
    total = await session.scalar(
        select(func.coalesce(func.sum(UsageCounter.value), 0)).where(
            UsageCounter.organization_id == organization_id,
            UsageCounter.metric == metric,
            UsageCounter.period.startswith(prefix),
        )
    )
    return int(total or 0)


async def _current_usage(
    session: AsyncSession, organization_id: uuid.UUID, key: str
) -> Optional[int]:
    """Return the org's current usage for ``key``, or ``None`` if unmeasured.

    Units match :data:`QUOTA_SPECS`. ``None`` means there is no complete
    measurement source, and :func:`check_quota` decides fail-closed vs allow.
    """
    if key == QuotaKey.AI_REQUESTS:
        return await _counter_month_total(session, organization_id, "ai_messages")

    if key == QuotaKey.API_CALLS:
        return await _counter_month_total(session, organization_id, "api_calls")

    if key == QuotaKey.USERS:
        val = await session.scalar(
            select(func.count())
            .select_from(OrganizationMember)
            .where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.status == MemberStatus.active,
                OrganizationMember.deleted_at.is_(None),
            )
        )
        return int(val or 0)

    if key == QuotaKey.PROJECTS:
        val = await session.scalar(
            select(func.count())
            .select_from(Project)
            .where(
                Project.organization_id == organization_id,
                Project.deleted_at.is_(None),
            )
        )
        return int(val or 0)

    if key == QuotaKey.KB_SIZE_MB:
        total_bytes = await session.scalar(
            select(func.coalesce(func.sum(Document.file_size), 0)).where(
                Document.organization_id == organization_id,
                Document.deleted_at.is_(None),
            )
        )
        # Round up so any partial megabyte counts against the limit.
        return -(-int(total_bytes or 0) // _BYTES_PER_MB)

    # STORAGE_MB and any unknown key: no complete measurement source.
    return None


async def check_quota(
    session: AsyncSession,
    organization_id: uuid.UUID,
    key: str,
    *,
    amount: int = 1,
    plan_code: Optional[str] = None,
    plan_limits: Optional[dict[str, Any]] = None,
) -> QuotaDecision:
    """Evaluate a quota. Never *enforces* on its own — the caller decides.

    Returns ``outcome="allow"`` when usage+amount fits the limit,
    ``"exceeded"`` when it does not, and ``"unmeasured"`` when no usage source
    exists (denied in production, allowed in development).
    """
    limit = resolve_limit(key, plan_code=plan_code, plan_limits=plan_limits)
    if limit == UNLIMITED:
        return QuotaDecision(True, key, UNLIMITED, 0, UNLIMITED, "allow")

    used = await _current_usage(session, organization_id, key)
    if used is None:
        # No measurable source. Production fails closed; development allows
        # so local work is not blocked. Both carry the plain reason.
        allowed = not settings.is_production
        return QuotaDecision(
            allowed,
            key,
            limit,
            0,
            limit if allowed else 0,
            "unmeasured",
            meta={"reason": UNMEASURED_REASON},
        )

    remaining = max(limit - used, 0)
    allowed = (used + amount) <= limit
    return QuotaDecision(
        allowed,
        key,
        limit,
        used,
        remaining,
        "allow" if allowed else "exceeded",
    )


# ── document storage quota + type allowlist ────────────────────────────────
# Extensions the document pipeline can actually parse (see
# app.services.document_processing.extract_text). Anything else is refused
# at upload instead of being stored and failing processing later.
ALLOWED_DOCUMENT_EXTENSIONS = frozenset(
    {"pdf", "docx", "xlsx", "xlsm", "pptx", "json", "html", "htm", "csv", "md", "txt"}
)

# Content types accepted per extension. A missing/generic type is tolerated
# (browsers are inconsistent), a contradicting one is not.
_EXTENSION_CONTENT_TYPES: dict[str, frozenset[str]] = {
    "pdf": frozenset({"application/pdf"}),
    "docx": frozenset(
        {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
    ),
    "xlsx": frozenset(
        {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
    ),
    "xlsm": frozenset({"application/vnd.ms-excel.sheet.macroenabled.12"}),
    "pptx": frozenset(
        {"application/vnd.openxmlformats-officedocument.presentationml.presentation"}
    ),
    "json": frozenset({"application/json", "text/json"}),
    "html": frozenset({"text/html"}),
    "htm": frozenset({"text/html"}),
    "csv": frozenset({"text/csv", "application/csv"}),
    "md": frozenset({"text/markdown", "text/plain"}),
    "txt": frozenset({"text/plain"}),
}
_GENERIC_CONTENT_TYPES = frozenset(
    {"", "application/octet-stream", "binary/octet-stream"}
)
_OFFICE_EXTENSIONS = frozenset({"docx", "xlsx", "xlsm", "pptx"})
_TEXT_EXTENSIONS = frozenset({"json", "html", "htm", "csv", "md", "txt"})


def validate_document_type(
    filename: str, content_type: Optional[str], body: bytes
) -> None:
    """Refuse document types the pipeline cannot parse, or disguised content.

    Checks the extension allowlist, that the declared content type does not
    contradict it, and basic magic bytes (PDF header, ZIP container for
    Office formats, no NUL bytes in text formats). Raises HTTP 415.
    """
    from fastapi import HTTPException

    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    allowed = ", ".join(sorted(ALLOWED_DOCUMENT_EXTENSIONS))
    if ext not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type. Upload one of: {allowed}.",
        )
    declared = (content_type or "").split(";")[0].strip().lower()
    if declared not in _GENERIC_CONTENT_TYPES and declared not in (
        _EXTENSION_CONTENT_TYPES.get(ext, frozenset())
    ):
        raise HTTPException(
            status_code=415,
            detail="The file content type does not match its extension.",
        )
    if ext == "pdf" and not body.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=415, detail="This file is not a valid PDF document."
        )
    if ext in _OFFICE_EXTENSIONS and not body.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=415,
            detail="This file is not a valid Office document package.",
        )
    if ext in _TEXT_EXTENSIONS and b"\x00" in body[:8192]:
        raise HTTPException(
            status_code=415, detail="This file does not look like a text document."
        )


async def document_storage_used_bytes(
    session: AsyncSession, organization_id: uuid.UUID
) -> int:
    """Bytes currently stored for the org's live documents (incl. versions)."""
    from app.database.models.document_version import DocumentVersion

    live = await session.scalar(
        select(func.coalesce(func.sum(Document.file_size), 0)).where(
            Document.organization_id == organization_id,
            Document.deleted_at.is_(None),
        )
    )
    versions = await session.scalar(
        select(func.coalesce(func.sum(DocumentVersion.file_size), 0)).where(
            DocumentVersion.organization_id == organization_id
        )
    )
    return int(live or 0) + int(versions or 0)


async def enforce_document_storage_quota(
    session: AsyncSession,
    organization_id: uuid.UUID,
    incoming_bytes: int,
) -> None:
    """Refuse an upload that would exceed the org's storage quota.

    The limit is the plan's ``storage_mb`` (billing catalogue; free = 500MB)
    falling back to the quota table's per-plan default. ``-1`` is unlimited.
    Raises HTTP 413 with the numbers, before any bytes are stored.
    """
    from fastapi import HTTPException

    from app.services import billing_service

    sub = await billing_service.get_or_create_subscription(session, organization_id)
    plan = sub.plan
    limits = dict(plan.limits or {})
    plan_code = str(getattr(plan.code, "value", plan.code))
    limit_mb = resolve_limit(
        QuotaKey.STORAGE_MB, plan_code=plan_code, plan_limits=limits
    )
    if limit_mb == UNLIMITED:
        return
    used = await document_storage_used_bytes(session, organization_id)
    limit_bytes = int(limit_mb) * _BYTES_PER_MB
    if used + max(0, int(incoming_bytes)) > limit_bytes:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Storage limit reached: {used / _BYTES_PER_MB:.1f}MB of "
                f"{limit_mb}MB used. Delete documents or upgrade your plan "
                "to upload more."
            ),
        )
