"""Host-reported backup / restore-drill status records.

Backups run on the host, usually outside the app container, so the
Super Admin console often cannot see ``ORAONE_BACKUP_DIR``. Instead the
backup and restore-drill scripts record one row per run (token-
authenticated internal endpoint; a platform admin may also record a
manual run from the console), and the console reads the latest rows.

Honest states only: no record means "never recorded" — never a
fabricated success. A successful backup older than the staleness
threshold, a latest attempt that failed, and a restore drill older
than the monthly cadence (or never recorded) are surfaced as explicit
warnings. No path, passphrase location or raw error message is stored:
``location_label`` is a short operator label validated to reject
path-like values, and failures carry a short ``error_code`` only.
"""

from __future__ import annotations

import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.operations import (
    BackupRecordKind,
    BackupRecordStatus,
    BackupStatusRecord,
)
from app.services.platform_admin.common import _now, log

#: Environment variable holding the shared recording token. The same
#: value is configured on the host for the backup/drill scripts; it is
#: never returned by any endpoint (only whether recording is set up).
BACKUP_STATUS_TOKEN_ENV = "ORAONE_BACKUP_STATUS_TOKEN"
#: Minimum accepted token length; shorter values fail closed.
MIN_TOKEN_LENGTH = 32

#: Daily scheduled backups: warn once the last success is older than
#: this (one missed run plus grace).
BACKUP_STALE_AFTER_HOURS = 36.0
#: Restore drills run at least monthly (docs/operations/BACKUP-RESTORE.md).
DRILL_STALE_AFTER_DAYS = 35.0

_MODES = ("scheduled", "pre_deploy", "manual", "restore_drill")
_ERROR_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,59}$")
_REVISION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class BackupRecordError(ValueError):
    """A recording payload that must be refused (HTTP 422 at the route)."""


def recording_configured() -> bool:
    """Whether host recording can authenticate (token present and long
    enough). Only the boolean ever leaves the server."""
    return len(os.environ.get(BACKUP_STATUS_TOKEN_ENV, "")) >= MIN_TOKEN_LENGTH


def verify_recording_token(presented: Optional[str]) -> str:
    """Classify a presented recording token: ok / not_configured / refused.

    Fails closed: an unset or too-short configured token can never
    authenticate, whatever is presented. Comparison is constant-time
    over bytes (a non-ASCII header must not raise).
    """
    configured = os.environ.get(BACKUP_STATUS_TOKEN_ENV, "")
    if len(configured) < MIN_TOKEN_LENGTH:
        return "not_configured"
    if not presented:
        return "refused"
    if secrets.compare_digest(
        configured.encode("utf-8"), presented.encode("utf-8", "surrogatepass")
    ):
        return "ok"
    return "refused"


def _clean_label(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise BackupRecordError("location_label must be a short text label.")
    label = " ".join(value.split())
    if not label:
        return None
    if len(label) > 120:
        raise BackupRecordError("location_label must be at most 120 characters.")
    # A label, never a location: paths, URLs and host addresses would
    # leak deployment detail into the console and audit trail.
    if any(ch in label for ch in ("/", "\\", ":", "@")) or any(
        ord(ch) < 32 for ch in label
    ):
        raise BackupRecordError(
            "location_label must be a plain label (for example "
            "'host backup directory'), not a path or URL."
        )
    return label


def validate_payload(
    payload: dict[str, Any], *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Validate and normalise one recording payload (pure; no I/O)."""
    reference = now or _now()
    kind = payload.get("kind")
    if kind not in BackupRecordKind.ALL:
        raise BackupRecordError("kind must be 'backup' or 'restore_drill'.")
    status = payload.get("status")
    if status not in BackupRecordStatus.ALL:
        raise BackupRecordError("status must be 'succeeded' or 'failed'.")
    mode = payload.get("mode")
    if mode is not None and mode not in _MODES:
        raise BackupRecordError(f"mode must be one of {', '.join(_MODES)}.")
    if kind == BackupRecordKind.RESTORE_DRILL and mode is None:
        mode = "restore_drill"

    occurred = payload.get("occurred_at")
    if occurred is None:
        occurred_at = reference
    elif isinstance(occurred, datetime):
        occurred_at = occurred
    elif isinstance(occurred, str):
        try:
            occurred_at = datetime.fromisoformat(occurred.replace("Z", "+00:00"))
        except ValueError:
            raise BackupRecordError(
                "occurred_at must be an ISO 8601 timestamp."
            ) from None
    else:
        raise BackupRecordError("occurred_at must be an ISO 8601 timestamp.")
    if occurred_at.tzinfo is None:
        raise BackupRecordError("occurred_at must carry a timezone.")
    occurred_at = occurred_at.astimezone(timezone.utc)
    # Small host clock skew is tolerated; a record from the future or
    # the distant past is a bug or an attempt to fake freshness.
    if occurred_at > reference + timedelta(minutes=15):
        raise BackupRecordError("occurred_at is in the future.")
    if occurred_at < reference - timedelta(days=400):
        raise BackupRecordError("occurred_at is more than 400 days old.")

    size = payload.get("size_bytes")
    if size is not None:
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise BackupRecordError("size_bytes must be a non-negative integer.")
        if (
            kind == BackupRecordKind.BACKUP
            and status == BackupRecordStatus.SUCCEEDED
            and size == 0
        ):
            raise BackupRecordError(
                "A succeeded backup cannot have size_bytes 0; omit it "
                "when the size is unknown."
            )

    error_code = payload.get("error_code")
    if error_code is not None and (
        not isinstance(error_code, str) or not _ERROR_CODE_RE.match(error_code)
    ):
        raise BackupRecordError(
            "error_code must be a short lowercase code, not a message."
        )
    if status == BackupRecordStatus.SUCCEEDED and error_code is not None:
        raise BackupRecordError("error_code applies to failed runs only.")

    revision = payload.get("alembic_revision")
    if revision is not None and (
        not isinstance(revision, str) or not _REVISION_RE.match(revision)
    ):
        raise BackupRecordError("alembic_revision is not a valid revision id.")

    idempotency_key = payload.get("idempotency_key")
    if idempotency_key is not None and (
        not isinstance(idempotency_key, str)
        or not _IDEMPOTENCY_RE.match(idempotency_key)
    ):
        raise BackupRecordError("idempotency_key is not a valid key.")

    return {
        "kind": kind,
        "status": status,
        "mode": mode,
        "occurred_at": occurred_at,
        "size_bytes": size,
        "location_label": _clean_label(payload.get("location_label")),
        "alembic_revision": revision,
        "error_code": error_code,
        "idempotency_key": idempotency_key,
    }


def record_dict(row: BackupStatusRecord) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "status": row.status,
        "mode": row.mode,
        "occurred_at": row.occurred_at.isoformat() if row.occurred_at else None,
        "size_bytes": row.size_bytes,
        "location_label": row.location_label,
        "alembic_revision": row.alembic_revision,
        "error_code": row.error_code,
        "source": row.source,
        "recorded_at": row.created_at.isoformat() if row.created_at else None,
    }


async def record_backup_status(
    session: AsyncSession,
    payload: dict[str, Any],
    *,
    source: str,
    now: Optional[datetime] = None,
) -> tuple[BackupStatusRecord, bool]:
    """Store one validated record; returns ``(row, created)``.

    A retry carrying the same ``idempotency_key`` returns the original
    row with ``created=False`` instead of double-recording the run.
    The caller must already have authorised the write and stamped the
    RLS service context (platform admin or recording token).
    """
    values = validate_payload(payload, now=now)
    key = values["idempotency_key"]
    if key:
        existing = await session.scalar(
            select(BackupStatusRecord).where(BackupStatusRecord.idempotency_key == key)
        )
        if existing is not None:
            return existing, False
    row = BackupStatusRecord(**values, source=source)
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        # Concurrent retry with the same idempotency key won the race.
        await session.rollback()
        if key:
            existing = await session.scalar(
                select(BackupStatusRecord).where(
                    BackupStatusRecord.idempotency_key == key
                )
            )
            if existing is not None:
                return existing, False
        raise
    await session.refresh(row)
    return row, True


async def _latest(
    session: AsyncSession, *, kind: str, status: Optional[str] = None
) -> Optional[BackupStatusRecord]:
    stmt = (
        select(BackupStatusRecord)
        .where(BackupStatusRecord.kind == kind)
        .order_by(
            BackupStatusRecord.occurred_at.desc(),
            BackupStatusRecord.created_at.desc(),
        )
        .limit(1)
    )
    if status is not None:
        stmt = stmt.where(BackupStatusRecord.status == status)
    return await session.scalar(stmt)


def _age_hours(row: Optional[BackupStatusRecord], now: datetime) -> Optional[float]:
    if row is None or row.occurred_at is None:
        return None
    occurred = row.occurred_at
    if occurred.tzinfo is None:  # SQLite test rows; stored values are UTC
        occurred = occurred.replace(tzinfo=timezone.utc)
    return round(max(0.0, (now - occurred).total_seconds() / 3600), 2)


async def backup_record_summary(
    session: AsyncSession, *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Latest recorded backup/drill state for the console.

    Never raises: a query failure reports ``unknown`` (the console must
    not 500, and must not claim a backup state it could not read).
    """
    reference = now or _now()
    base: dict[str, Any] = {
        "recording_configured": recording_configured(),
        "stale_after_hours": BACKUP_STALE_AFTER_HOURS,
        "drill_stale_after_days": DRILL_STALE_AFTER_DAYS,
    }
    try:
        last_backup = await _latest(session, kind=BackupRecordKind.BACKUP)
        last_success = await _latest(
            session,
            kind=BackupRecordKind.BACKUP,
            status=BackupRecordStatus.SUCCEEDED,
        )
        last_drill = await _latest(session, kind=BackupRecordKind.RESTORE_DRILL)
        last_drill_success = await _latest(
            session,
            kind=BackupRecordKind.RESTORE_DRILL,
            status=BackupRecordStatus.SUCCEEDED,
        )
    except Exception as e:  # defensive: one bad table must not 500 the console
        log.warning("backup record summary failed: %s", type(e).__name__)
        return {
            **base,
            "record_status": "unknown",
            "warnings": ["Backup records could not be read from the database."],
            "last_backup": None,
            "last_successful_backup": None,
            "last_success_age_hours": None,
            "backup_stale": None,
            "last_restore_drill": None,
            "last_successful_drill": None,
            "last_drill_age_days": None,
            "drill_stale": None,
        }

    warnings: list[str] = []
    success_age = _age_hours(last_success, reference)
    backup_stale: Optional[bool] = None
    if last_backup is None:
        record_status = "never_recorded"
        warnings.append(
            "No backup run has been recorded yet; backup state is "
            "unknown, not successful."
        )
    elif last_backup.status == BackupRecordStatus.FAILED:
        record_status = "failed"
        warnings.append("The latest recorded backup attempt failed.")
        backup_stale = success_age is None or success_age > BACKUP_STALE_AFTER_HOURS
    elif success_age is not None and success_age > BACKUP_STALE_AFTER_HOURS:
        record_status = "stale"
        backup_stale = True
        warnings.append(
            f"Last successful backup is {success_age} hours old "
            f"(stale after {BACKUP_STALE_AFTER_HOURS:g} hours)."
        )
    else:
        record_status = "ok"
        backup_stale = False

    drill_age_hours = _age_hours(last_drill_success, reference)
    drill_age_days = (
        round(drill_age_hours / 24, 2) if drill_age_hours is not None else None
    )
    if last_drill is None:
        drill_stale: Optional[bool] = True
        warnings.append(
            "No restore drill has been recorded; a backup that has "
            "never been restore-drilled is unproven."
        )
    elif last_drill.status == BackupRecordStatus.FAILED:
        drill_stale = True
        warnings.append("The latest recorded restore drill failed.")
    elif drill_age_days is None or drill_age_days > DRILL_STALE_AFTER_DAYS:
        drill_stale = True
        warnings.append(
            f"Last successful restore drill is {drill_age_days} days old "
            f"(stale after {DRILL_STALE_AFTER_DAYS:g} days)."
        )
    else:
        drill_stale = False

    return {
        **base,
        "record_status": record_status,
        "warnings": warnings,
        "last_backup": record_dict(last_backup) if last_backup else None,
        "last_successful_backup": (record_dict(last_success) if last_success else None),
        "last_success_age_hours": success_age,
        "backup_stale": backup_stale,
        "last_restore_drill": record_dict(last_drill) if last_drill else None,
        "last_successful_drill": (
            record_dict(last_drill_success) if last_drill_success else None
        ),
        "last_drill_age_days": drill_age_days,
        "drill_stale": drill_stale,
    }


async def recent_backup_records(
    session: AsyncSession, limit: int = 20
) -> list[dict[str, Any]]:
    try:
        rows = (
            await session.scalars(
                select(BackupStatusRecord)
                .order_by(
                    BackupStatusRecord.occurred_at.desc(),
                    BackupStatusRecord.created_at.desc(),
                )
                .limit(min(max(limit, 1), 100))
            )
        ).all()
    except Exception as e:
        log.warning("backup records list failed: %s", type(e).__name__)
        return []
    return [record_dict(r) for r in rows]
