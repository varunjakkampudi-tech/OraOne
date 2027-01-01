"""R10 — Enterprise Security & Release-Readiness models.

Backing tables for the operations layer: security events (threat / audit
signal stream distinct from the immutable ``audit_logs``), feature flags
(per-org / per-environment rollout switches), and a deployment history /
release log used by the Operations dashboard and release pipeline.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SecuritySeverity:
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"
    ALL = (INFO, LOW, MEDIUM, HIGH, CRITICAL)
    RANK = {INFO: 0, LOW: 1, MEDIUM: 2, HIGH: 3, CRITICAL: 4}


class SecurityEventType:
    LOGIN_FAILED = "login_failed"
    LOGIN_SUCCESS = "login_success"
    ACCOUNT_LOCKED = "account_locked"
    PERMISSION_CHANGED = "permission_changed"
    PROMPT_INJECTION = "prompt_injection"
    PII_DETECTED = "pii_detected"
    CONTENT_BLOCKED = "content_blocked"
    OUTPUT_REDACTED = "output_redacted"
    MALWARE_DETECTED = "malware_detected"
    RATE_LIMIT_HIT = "rate_limit_hit"
    KEY_ROTATED = "key_rotated"
    SUSPICIOUS_ACTIVITY = "suspicious_activity"
    ALL = (
        LOGIN_FAILED,
        LOGIN_SUCCESS,
        ACCOUNT_LOCKED,
        PERMISSION_CHANGED,
        PROMPT_INJECTION,
        PII_DETECTED,
        CONTENT_BLOCKED,
        OUTPUT_REDACTED,
        MALWARE_DETECTED,
        RATE_LIMIT_HIT,
        KEY_ROTATED,
        SUSPICIOUS_ACTIVITY,
    )


class SecurityEventStatus:
    """Operator triage state: open → acknowledged → resolved.

    Events are recorded ``open``; only a platform administrator moves
    them (Super Admin console, audit-logged). ``resolved`` is terminal —
    a recurrence is a new event, not a reopened one.
    """

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    ALL = (OPEN, ACKNOWLEDGED, RESOLVED)


class SecurityEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A security-relevant signal (threat detections, auth anomalies, …)."""

    __tablename__ = "security_events"
    __table_args__ = (
        Index("ix_security_events_org", "organization_id"),
        Index("ix_security_events_severity", "severity"),
        Index("ix_security_events_type", "event_type"),
        Index("ix_security_events_created", "created_at"),
        Index("ix_security_events_status", "status"),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved')",
            name="ck_security_events_status",
        ),
    )

    organization_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    severity: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=SecuritySeverity.INFO,
        server_default=SecuritySeverity.INFO,
    )
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    # Operator triage (migration 0093). Existing rows start ``open``:
    # they were never triaged, and the console must not imply otherwise.
    # Actor columns keep the platform admin who acted; ON DELETE SET
    # NULL so removing an admin account never deletes the event history.
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=SecurityEventStatus.OPEN,
        server_default=SecurityEventStatus.OPEN,
    )
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    acknowledged_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class FeatureFlag(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A rollout switch. ``organization_id`` NULL == a global/platform flag."""

    __tablename__ = "feature_flags"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "name",
            "environment",
            name="uq_feature_flags_scope",
        ),
        Index("ix_feature_flags_org", "organization_id"),
        Index("ix_feature_flags_name", "name"),
    )

    organization_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    environment: Mapped[str] = mapped_column(
        String(20), nullable=False, default="production", server_default="production"
    )
    rollout_percentage: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default="100"
    )
    updated_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


class DeploymentStatus:
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    ALL = (PENDING, IN_PROGRESS, SUCCEEDED, FAILED, ROLLED_BACK)


class DeploymentRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One release-pipeline run / deployment, for the changelog + rollback view."""

    __tablename__ = "deployment_history"
    __table_args__ = (
        Index("ix_deployment_history_org", "organization_id"),
        Index("ix_deployment_history_created", "created_at"),
    )

    organization_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    environment: Mapped[str] = mapped_column(
        String(20), nullable=False, default="production", server_default="production"
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DeploymentStatus.SUCCEEDED,
        server_default=DeploymentStatus.SUCCEEDED,
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    deployed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    meta: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )


class BackupRecordKind:
    BACKUP = "backup"
    RESTORE_DRILL = "restore_drill"
    ALL = (BACKUP, RESTORE_DRILL)


class BackupRecordStatus:
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    ALL = (SUCCEEDED, FAILED)


class BackupStatusRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One host-reported backup or restore-drill outcome.

    Backups run on the host, usually outside the app container, so the
    console cannot see the backup directory. The backup/drill scripts
    (or a platform admin recording a manual run) write one row per run
    here instead; the Super Admin console reads the latest rows and
    reports age/staleness. No path, passphrase location or other secret
    is stored — ``location_label`` is a short operator label such as
    "host backup directory", validated to reject path-like values.
    Platform/global data: service-context-only under RLS (migration
    ``0090_backup_status_records``).
    """

    __tablename__ = "backup_status_records"
    __table_args__ = (
        Index("ix_backup_status_records_kind_occurred", "kind", "occurred_at"),
        Index("ix_backup_status_records_occurred", "occurred_at"),
        UniqueConstraint(
            "idempotency_key", name="uq_backup_status_records_idempotency_key"
        ),
        CheckConstraint(
            "kind IN ('backup', 'restore_drill')",
            name="ck_backup_status_records_kind",
        ),
        CheckConstraint(
            "status IN ('succeeded', 'failed')",
            name="ck_backup_status_records_status",
        ),
        CheckConstraint(
            "size_bytes IS NULL OR size_bytes >= 0",
            name="ck_backup_status_records_size_bytes",
        ),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    # scheduled / pre_deploy / manual for backups; restore_drill for drills.
    mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    size_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    location_label: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    alembic_revision: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    # Short machine-readable failure code (never a raw error message,
    # which could carry host paths).
    error_code: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    # host (token-authenticated script) or admin (console manual record).
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="host", server_default="host"
    )
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)


class RequestHourlyBucket(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """HTTP request counts and response durations in one UTC hour.

    Every worker accumulates counts in-process and flushes them here
    in batches with an atomic upsert on ``bucket_start``
    (``app.services.request_buckets``), so the Super Admin error rate
    is platform-wide and survives restarts. The latency columns
    (migration ``0097_request_bucket_latency``) aggregate the
    middleware-measured duration of each response: how many responses
    carried a duration sample, their summed milliseconds, and the
    slowest single response. Rows written before that migration hold
    zero samples — honestly "no latency recorded", never a fabricated
    average. Aggregates only — no path, actor or tenant data.
    Platform/global data: service-context-only under RLS (migration
    ``0091_request_hourly_buckets``).
    """

    __tablename__ = "request_hourly_buckets"
    __table_args__ = (
        Index("ix_request_hourly_buckets_bucket_start", "bucket_start"),
        UniqueConstraint("bucket_start", name="uq_request_hourly_buckets_bucket_start"),
        CheckConstraint(
            "total_requests >= 0",
            name="ck_request_hourly_buckets_total_requests",
        ),
        CheckConstraint(
            "server_errors >= 0 AND server_errors <= total_requests",
            name="ck_request_hourly_buckets_server_errors",
        ),
        CheckConstraint(
            "latency_sample_count >= 0 AND latency_sample_count <= total_requests",
            name="ck_request_hourly_buckets_latency_samples",
        ),
        CheckConstraint(
            "latency_total_ms >= 0 AND latency_max_ms >= 0",
            name="ck_request_hourly_buckets_latency_ms",
        ),
    )

    # Start of the UTC hour the counts belong to; the upsert key.
    bucket_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    total_requests: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    server_errors: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    # Responses in this bucket that carried a measured duration, the
    # sum of those durations, and the slowest one (milliseconds).
    latency_sample_count: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    latency_total_ms: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    latency_max_ms: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )


class WorkerHeartbeat(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One background-worker process identity and its last heartbeat.

    The dedicated worker process (``backend/worker.py``) upserts its row
    every 30 seconds; the Super Admin console reports the worker alive
    only while a heartbeat is recent, stale when rows exist but none is
    recent, and never seen when the table is empty. Platform/global
    data: service-context-only under RLS (migration
    ``0092_worker_heartbeats``). No tenant data or credential is stored.
    """

    __tablename__ = "worker_heartbeats"
    __table_args__ = (
        Index("ix_worker_heartbeats_last_seen", "last_seen_at"),
        Index("ix_worker_heartbeats_name_seen", "worker_name", "last_seen_at"),
        UniqueConstraint(
            "worker_name",
            "hostname",
            "pid",
            name="uq_worker_heartbeats_identity",
        ),
        CheckConstraint("pid > 0", name="ck_worker_heartbeats_pid"),
        CheckConstraint("heartbeat_count >= 1", name="ck_worker_heartbeats_count"),
    )

    worker_name: Mapped[str] = mapped_column(String(80), nullable=False)
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    pid: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    heartbeat_count: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=1, server_default="1"
    )


class RetentionPruneRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One successful daily retention prune pass, recorded atomically.

    ``prune_retention`` inserts this row in the same transaction as the
    deletes it counts, so a recorded run always means those rows were
    actually removed, and a failed pass (which rolls its deletes back)
    records nothing — an ageing latest run is therefore the honest
    signal that passes are failing or the worker is down. Only counts
    per target key are stored, never record content or identities.
    Platform/global data: service-context-only under RLS (migration
    ``0101_retention_prune_runs``). Runs older than 400 days are
    deleted by the pass itself, so the history stays bounded.
    """

    __tablename__ = "retention_prune_runs"
    __table_args__ = (
        Index("ix_retention_prune_runs_finished", "finished_at"),
        CheckConstraint(
            "total_removed >= 0",
            name="ck_retention_prune_runs_total_removed",
        ),
        CheckConstraint(
            "finished_at >= started_at",
            name="ck_retention_prune_runs_window",
        ),
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    total_removed: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    # Removed rows per retention target key (ops_service.retention_targets).
    removed_counts: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )


class OperationalAlertKind:
    """Alert conditions the platform evaluates and records."""

    ERROR_RATE_BREACH = "error_rate_breach"
    LATENCY_BREACH = "latency_breach"
    WORKER_STALE = "worker_stale"
    SECURITY_UNACKNOWLEDGED = "security_unacknowledged"
    BACKUP_STALE = "backup_stale"
    ALL = (
        ERROR_RATE_BREACH,
        LATENCY_BREACH,
        WORKER_STALE,
        SECURITY_UNACKNOWLEDGED,
        BACKUP_STALE,
    )


class OperationalAlertStatus:
    FIRING = "firing"
    RESOLVED = "resolved"
    ALL = (FIRING, RESOLVED)


class OperationalAlertPageStatus:
    """Outcome of the latest operator-paging attempt for an alert.

    ``pending`` is a committed claim whose delivery has not recorded
    an outcome yet (the sender may still be running, or died
    mid-send); it is never reported as delivered. ``not_configured``
    means no operator webhook URL was set, so nothing was sent.
    """

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    NOT_CONFIGURED = "not_configured"
    ALL = (PENDING, SENT, FAILED, NOT_CONFIGURED)


class OperationalAlertPageEvent:
    """Which transition the latest paging attempt announced."""

    FIRING = "firing"
    ESCALATED = "escalated"
    REMINDER = "reminder"
    RESOLVED = "resolved"
    ALL = (FIRING, ESCALATED, REMINDER, RESOLVED)


class OperationalAlert(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One recorded operational alert condition, keyed by ``alert_key``.

    Evaluators (``app.services.operational_alerts``) upsert by the
    stable ``alert_key``: a condition that is still true updates the
    same firing row and increments ``occurrence_count`` instead of
    piling up duplicates, a condition that clears resolves the row,
    and a recurrence reopens it. This is the durable alert record the
    Super Admin console reads. Operator paging
    (``app.services.operator_paging``) records its latest attempt on
    the ``last_page_*`` columns (migration
    ``0096_operational_alert_paging``); a firing row alone never
    implies an operator was paged — only ``last_page_status`` says
    what delivery actually did. Platform/global data:
    service-context-only under RLS (migration
    ``0094_operational_alerts``). No tenant data or credential is
    stored; ``details`` carries only the measurements behind the
    decision, and the paging columns never store the webhook URL.
    """

    __tablename__ = "operational_alerts"
    __table_args__ = (
        Index("ix_operational_alerts_status", "status"),
        Index("ix_operational_alerts_kind", "kind"),
        Index("ix_operational_alerts_last_evaluated", "last_evaluated_at"),
        UniqueConstraint("alert_key", name="uq_operational_alerts_alert_key"),
        CheckConstraint(
            "status IN ('firing', 'resolved')",
            name="ck_operational_alerts_status",
        ),
        CheckConstraint(
            "occurrence_count >= 1",
            name="ck_operational_alerts_occurrence_count",
        ),
        CheckConstraint(
            "last_page_status IS NULL OR last_page_status IN "
            "('pending', 'sent', 'failed', 'not_configured')",
            name="ck_operational_alerts_last_page_status",
        ),
        CheckConstraint(
            "last_page_event IS NULL OR last_page_event IN "
            "('firing', 'escalated', 'reminder', 'resolved')",
            name="ck_operational_alerts_last_page_event",
        ),
        CheckConstraint(
            "page_count >= 0",
            name="ck_operational_alerts_page_count",
        ),
    )

    # Stable identity of the condition, e.g. "error_rate_breach".
    alert_key: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=OperationalAlertStatus.FIRING,
        server_default=OperationalAlertStatus.FIRING,
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    first_fired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    occurrence_count: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=1, server_default="1"
    )
    # Latest operator-paging attempt (app.services.operator_paging).
    # last_paged_at is the claim time of that attempt, whatever its
    # outcome; page_count counts attempts actually sent to the
    # webhook (delivered or failed), never not_configured records.
    # last_page_error carries a short reason only — never the webhook
    # URL, which may itself be a secret.
    last_paged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_page_status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    last_page_event: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    last_paged_severity: Mapped[Optional[str]] = mapped_column(
        String(16), nullable=True
    )
    last_page_http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_page_error: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    page_count: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
