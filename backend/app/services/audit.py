"""Audit logging (Phase 6, persisted in Phase 12 Module 5).

Emits structured JSON log records via Python's stdlib ``logging`` to a
dedicated logger (``app.audit``) AND buffers them in-process so they can be
flushed to the ``audit_logs`` table after each request. The logger sink
(stdout → CloudWatch / Loki / Datadog) is kept for streaming; the DB table
gives an org-scoped, queryable history for compliance review.

``audit()`` stays synchronous and call-site compatible — it just appends to
a bounded buffer. ``flush_pending(session)`` drains the buffer into the DB
and is invoked by middleware after each request.

The buffer is process-global while ``audit_logs`` is RLS-protected
(migration 0079: a row may be inserted only by a session pinned to its
organization, or by an explicit service context for NULL-org platform
rows). A flush therefore groups records by organization and stamps the
matching tenant/service context for each group, restoring the caller's
context afterwards — the sessions it is handed (an unstamped middleware
session, a tenant request session, a platform session) are never
assumed to already carry the right pin for every buffered record.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi.encoders import jsonable_encoder

log = logging.getLogger("app.audit")

# Bounded buffer of records awaiting DB persistence. Bounded so a flush
# outage can never exhaust memory; oldest records are dropped first.
_MAX_PENDING = 5000
_PENDING: "deque[dict[str, Any]]" = deque(maxlen=_MAX_PENDING)


def audit(
    action: str,
    *,
    resource: str,
    organization_id: str | uuid.UUID,
    # None for actions by someone who is not a team user (for example a
    # visitor cancelling their own booking request); name the actor in
    # ``meta`` instead of inventing a user id.
    user_id: str | uuid.UUID | None,
    resource_id: Optional[str | uuid.UUID] = None,
    before: Optional[dict[str, Any]] = None,
    after: Optional[dict[str, Any]] = None,
    meta: Optional[dict[str, Any]] = None,
) -> None:
    """Emit one structured audit record.

    Args:
        action: ``create`` / ``update`` / ``delete`` / ``read`` / etc.
        resource: Resource family (``agent`` / ``integration`` / …).
        resource_id: Stringified UUID of the affected row, if any.
        organization_id / user_id: Tenant + actor (stringified UUIDs).
        before / after: Field snapshots for diffing. Keep them small.
        meta: Arbitrary extras (search query, filter set, pagination, …).
    """
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "resource": resource,
        "resource_id": resource_id,
        "organization_id": organization_id,
        "user_id": user_id,
        "before": before,
        "after": after,
        "meta": meta,
    }
    # Normalize the buffered snapshot as well as the log representation. JSONB
    # cannot encode UUIDs/enums/datetimes, and caller mutations must not alter it.
    record = jsonable_encoder(record)
    log.info("AUDIT %s", json.dumps(record))
    _PENDING.append(record)


def _coerce_uuid(value: Any) -> Optional[uuid.UUID]:
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_ts(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except (ValueError, TypeError):
        return None


def _row_for(rec: dict[str, Any], audit_log_cls) -> Any:
    created = _parse_ts(rec.get("ts"))
    kwargs: dict[str, Any] = {
        "organization_id": _coerce_uuid(rec.get("organization_id")),
        "user_id": _coerce_uuid(rec.get("user_id")),
        "action": str(rec.get("action") or "")[:40],
        "resource": str(rec.get("resource") or "")[:80],
        "resource_id": (
            str(rec["resource_id"])[:120] if rec.get("resource_id") else None
        ),
        "before": rec.get("before"),
        "after": rec.get("after"),
        "meta": rec.get("meta"),
    }
    if created is not None:
        kwargs["created_at"] = created
    return audit_log_cls(**kwargs)


def _can_stamp(session) -> bool:
    """Whether ``session`` is a real DB session we can pin a context on.

    A bound PostgreSQL/SQLite session always can (``app.database.rls``
    skips ``set_config`` off PostgreSQL). A session-like object with
    neither a dialect nor ``session.info`` is not connected to a
    database at all, so there is no policy to satisfy.
    """
    dialect = getattr(getattr(session, "bind", None), "dialect", None)
    if isinstance(getattr(dialect, "name", None), str):
        return True
    return isinstance(getattr(session, "info", None), dict)


async def _flush_group(session, organization_id, records, audit_log_cls) -> bool:
    """Persist one organization's records under its own RLS context.

    Returns True once committed. The caller's previous context is
    restored by ``scoped_rls_context`` even on failure, so a flush in
    the middle of a tenant request never leaves the session pinned to
    another tenant (or to the service bypass).
    """
    rows = [_row_for(rec, audit_log_cls) for rec in records]
    if not _can_stamp(session):
        session.add_all(rows)
        await session.commit()
        return True
    # Local imports avoid a circular import at module load time.
    from app.database.rls import RLSContext, scoped_rls_context

    if organization_id is None:
        # NULL-org rows are platform/system records; the policy admits
        # them only to the explicit service context.
        context = RLSContext(service_bypass=True)
        reason = "audit_flush_platform"
    else:
        context = RLSContext(organization_id=organization_id)
        reason = "audit_flush"
    committed = False
    try:
        async with scoped_rls_context(session, context, reason=reason):
            session.add_all(rows)
            await session.commit()
            committed = True
    except Exception:
        if not committed:
            raise
        # The rows are durable; only restoring the caller's context
        # failed. Report it, but never re-queue committed records —
        # that would duplicate them on the next flush.
        log.exception("Audit records persisted but tenant context restore failed")
    return True


async def flush_pending(session) -> int:
    """Drain buffered audit records into the ``audit_logs`` table.

    Best-effort: never raises. Returns the number of rows persisted.

    Records are grouped by organization (NULL-org platform records
    form their own group) and each group is inserted under a session
    context stamped for that organization, because the RLS policy
    admits a row only for its own tenant or the service context. The
    caller's context is restored after every group. A group that
    fails is re-queued alone — one organization's failure must not
    poison the whole buffer and block every later record.
    """
    if not _PENDING:
        return 0
    # Local import avoids a circular import at module load time.
    from app.database.models.audit_log import AuditLog

    batch: list[dict[str, Any]] = []
    while _PENDING:
        batch.append(_PENDING.popleft())

    groups: dict[Optional[uuid.UUID], list[dict[str, Any]]] = {}
    for rec in batch:
        groups.setdefault(_coerce_uuid(rec.get("organization_id")), []).append(rec)

    persisted = 0
    for organization_id, records in groups.items():
        try:
            await _flush_group(session, organization_id, records, AuditLog)
            persisted += len(records)
        except Exception:  # noqa: BLE001 — audit must never break a request
            try:
                await session.rollback()
            except Exception:  # noqa: BLE001
                pass
            # Re-queue only this group so the next flush retries it;
            # preserve original order within the group.
            for rec in reversed(records):
                _PENDING.appendleft(rec)
            log.exception("Failed to flush %d audit records", len(records))
    return persisted
