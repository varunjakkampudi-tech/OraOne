"""Retention status view for operational records (Super Admin section 9).

The aggregate SQL runs for real against in-memory SQLite copies of the
five pruned tables behind the async session interface (the unit
environment has no PostgreSQL; the queries use only portable counting,
case and min). The counts must use the same row sets the daily prune
pass deletes by: pending/processing outbox rows are undelivered work
and never appear, and a failed outbox row is kept 90 days, not 30.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN202
    # Test-only: the outbox payload column is JSONB on PostgreSQL; the
    # SQLite copy only needs a type the dialect can render.
    return "JSON"


from app.database.models.api_log import ApiRequestLog
from app.database.models.channel_inbound_receipt import ChannelInboundReceipt
from app.database.models.error_event import ErrorEvent
from app.database.models.operations import RequestHourlyBucket, RetentionPruneRun
from app.database.models.webhook import OutboxStatus, WebhookOutbox
from app.services.ops_service import retention_targets
from app.services.platform_admin.retention_status import retention_status

NOW = datetime(2026, 12, 31, 22, 30, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()
_MODELS = (
    ErrorEvent,
    WebhookOutbox,
    ChannelInboundReceipt,
    ApiRequestLog,
    RequestHourlyBucket,
    RetentionPruneRun,
)


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        for model in _MODELS:
            model.__table__.create(engine)
        self._session = Session(engine)
        self._session.add_all(rows)
        self._session.commit()
        self.info: dict = {}

    async def execute(self, stmt):
        return self._session.execute(stmt)


def _days_ago(days: int) -> datetime:
    return NOW - timedelta(days=days)


def _error(days_ago: int) -> ErrorEvent:
    return ErrorEvent(
        request_id=f"req-{days_ago}",
        occurred_at=_days_ago(days_ago),
        method="GET",
        route="/api/example",
        status_code=500,
        release_version="test",
    )


def _outbox(status: str, processed_days_ago: int | None) -> WebhookOutbox:
    return WebhookOutbox(
        organization_id=uuid.uuid4(),
        event="example.event",
        payload={},
        status=status,
        processed_at=(
            None if processed_days_ago is None else _days_ago(processed_days_ago)
        ),
    )


def _receipt(days_ago: int) -> ChannelInboundReceipt:
    return ChannelInboundReceipt(
        organization_id=uuid.uuid4(),
        agent_id=uuid.uuid4(),
        message_key=f"telegram:{days_ago}",
        created_at=_days_ago(days_ago),
        updated_at=_days_ago(days_ago),
    )


def _api_log(days_ago: int) -> ApiRequestLog:
    return ApiRequestLog(
        method="GET",
        endpoint="/api/v1/example",
        created_at=_days_ago(days_ago),
        updated_at=_days_ago(days_ago),
    )


def _bucket(days_ago: int) -> RequestHourlyBucket:
    return RequestHourlyBucket(bucket_start=_days_ago(days_ago))


async def test_status_counts_backlog_with_the_prune_row_sets():
    session = _SqliteBackedSession(
        [
            _error(31),  # past the 30-day window
            _error(1),
            _outbox(OutboxStatus.COMPLETED, 31),  # past 30 days
            _outbox(OutboxStatus.COMPLETED, 1),
            _outbox(OutboxStatus.COMPLETED, None),  # never counted
            _outbox(OutboxStatus.FAILED, 91),  # past the 90-day window
            _outbox(OutboxStatus.FAILED, 31),  # kept: dead-letter window is 90
            _outbox(OutboxStatus.PENDING, 200),  # undelivered work, never pruned
            _receipt(91),
            _receipt(1),
            _api_log(91),
            _api_log(1),
            _bucket(91),
            _bucket(1),
        ]
    )

    status = await retention_status(session, now=NOW)

    assert status["generated_at"] == NOW.isoformat()
    assert status["prune_interval_hours"] == 24
    # Same targets, same order as the prune pass deletes by.
    assert [t["key"] for t in status["targets"]] == [t.key for t in retention_targets()]
    targets = {t["key"]: t for t in status["targets"]}

    errors = targets["error_events"]
    assert errors["window_days"] == 30
    assert errors["cutoff_at"] == _days_ago(30).isoformat()
    assert errors["total_records"] == 2
    assert errors["eligible_records"] == 1
    assert errors["oldest_record_at"] == _days_ago(31).isoformat()
    assert errors["state"] == "awaiting_prune"

    completed = targets["webhook_outbox_completed"]
    assert completed["total_records"] == 2  # null processed_at excluded
    assert completed["eligible_records"] == 1

    failed = targets["webhook_outbox_failed"]
    assert failed["window_days"] == 90
    assert failed["total_records"] == 2
    assert failed["eligible_records"] == 1  # the 31-day row is still kept

    for key in (
        "channel_inbound_receipts",
        "api_request_logs",
        "request_hourly_buckets",
    ):
        assert targets[key]["window_days"] == 90
        assert targets[key]["total_records"] == 2
        assert targets[key]["eligible_records"] == 1
        assert targets[key]["state"] == "awaiting_prune"

    # The 200-day pending outbox row appears in no target total.
    assert sum(t["total_records"] for t in status["targets"]) == 12
    assert status["total_eligible_records"] == 6
    assert status["targets_awaiting_prune"] == 6

    notes = " ".join(status["notes"])
    assert "customer and business data is never pruned" in notes
    assert "never pruned, however old" in notes
    assert "Only successful passes are recorded" in notes
    assert "deletes nothing" in notes
    # No pass recorded yet: stated as none, never a guessed time.
    assert status["last_prune"] is None


async def test_status_with_no_records_reports_zeroes_not_inventions():
    status = await retention_status(_SqliteBackedSession(), now=NOW)

    assert status["total_eligible_records"] == 0
    assert status["targets_awaiting_prune"] == 0
    assert status["last_prune"] is None
    assert len(status["targets"]) == 6
    for target in status["targets"]:
        assert target["total_records"] == 0
        assert target["eligible_records"] == 0
        assert target["oldest_record_at"] is None
        assert target["state"] == "within_window"


def test_retention_route_is_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    matches = [
        r
        for r in router.routes
        if getattr(r, "path", "") == "/api/super-admin/retention" and "GET" in r.methods
    ]
    assert len(matches) == 1
    calls = [d.call for d in matches[0].dependant.dependencies]
    assert get_platform_admin in calls


async def test_retention_route_audits_the_read_and_returns_counts_only():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import get_retention
    from app.database.models.user import UserRole
    from app.services import audit as audit_service

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    session = _SqliteBackedSession([_error(40)])
    audit_service._PENDING.clear()

    result = await get_retention(admin=admin, db=session)

    assert result["total_eligible_records"] == 1
    # Counts only: no record content or identities anywhere in the payload.
    assert "req-40" not in str(result)
    assert "@" not in str(result)
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["action"] == "read"
    assert records[0]["resource"] == "platform_retention_status"
    assert records[0]["user_id"] == str(ADMIN_ID)


async def test_status_reports_latest_recorded_prune_pass_only():
    older = RetentionPruneRun(
        started_at=_days_ago(2),
        finished_at=_days_ago(2),
        total_removed=5,
        removed_counts={"error_events": 5},
    )
    latest = RetentionPruneRun(
        started_at=_days_ago(1),
        finished_at=_days_ago(1),
        total_removed=7,
        removed_counts={"error_events": 3, "api_request_logs": 4},
    )
    status = await retention_status(_SqliteBackedSession([older, latest]), now=NOW)
    assert status["last_prune"] == {
        "started_at": _days_ago(1).isoformat(),
        "finished_at": _days_ago(1).isoformat(),
        "total_removed": 7,
        "removed_counts": {"error_events": 3, "api_request_logs": 4},
    }


def test_prune_run_migration_is_service_only_and_chained():
    import importlib.util
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "20270101_0101_retention_prune_runs.py"
    )
    spec = importlib.util.spec_from_file_location("retention_prune_runs", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0101_retention_prune_runs"
    assert module.down_revision == "0100_support_ticket_replies"
    assert module.GLOBAL_TABLES == ("retention_prune_runs",)
    assert module.SERVICE_ONLY_TABLES == ("retention_prune_runs",)
    source = path.read_text()
    assert "ENABLE ROW LEVEL SECURITY" in source
    assert "FORCE ROW LEVEL SECURITY" in source
    assert "app.bypass_rls" in source
