"""Retention pruning for operational records (ops_service.prune_retention).

Only terminal/operational rows past their window are deleted. Pending or
processing webhook-outbox rows are undelivered work and must never match.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from app.services import ops_service


class _DeleteSession:
    def __init__(self, rowcounts: list[int]):
        self._rowcounts = list(rowcounts)
        self.statements = []
        self.added = []
        self.commits = 0

    async def execute(self, stmt):
        self.statements.append(stmt)
        return SimpleNamespace(rowcount=self._rowcounts.pop(0))

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.commits += 1


def _sql(stmt) -> str:
    return str(
        stmt.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )


async def test_prune_retention_deletes_only_expired_operational_rows():
    # Six target deletes plus the bounded run-history delete.
    session = _DeleteSession(rowcounts=[1, 2, 3, 4, 5, 6, 0])
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)

    removed = await ops_service.prune_retention(session, now=now)

    assert removed == {
        "error_events": 1,
        "webhook_outbox_completed": 2,
        "webhook_outbox_failed": 3,
        "channel_inbound_receipts": 4,
        "api_request_logs": 5,
        "request_hourly_buckets": 6,
    }
    # One commit for the whole pass: a failed pass deletes nothing.
    assert session.commits == 1

    sql = [_sql(stmt) for stmt in session.statements]
    assert "error_events" in sql[0] and "2026-11-28" in sql[0]  # 30 days
    # Completed outbox: 30 days by processed_at, terminal status only.
    assert "webhook_outbox" in sql[1]
    assert "'completed'" in sql[1] and "2026-11-28" in sql[1]
    # Failed (dead-letter) outbox: kept 90 days for investigation.
    assert "'failed'" in sql[2] and "2026-09-29" in sql[2]
    assert "channel_inbound_receipts" in sql[3] and "2026-09-29" in sql[3]
    assert "api_request_logs" in sql[4] and "2026-09-29" in sql[4]
    # Hourly request buckets: kept 90 days by bucket_start.
    assert "request_hourly_buckets" in sql[5] and "2026-09-29" in sql[5]
    # Undelivered work is never pruned, however old.
    joined = " ".join(sql)
    assert "'pending'" not in joined
    assert "'processing'" not in joined
    # Run history is bounded by the pass itself (400 days), then the
    # successful pass records itself in the same transaction: counts
    # only, one row, added before the single commit.
    assert "retention_prune_runs" in sql[6] and "2025-11-23" in sql[6]
    assert len(session.added) == 1
    run = session.added[0]
    assert run.started_at == now and run.finished_at == now
    assert run.total_removed == 21
    assert run.removed_counts == removed


def test_retention_windows_are_past_every_reader():
    assert ops_service.ERROR_EVENT_RETENTION_DAYS == 30
    assert ops_service.OUTBOX_COMPLETED_RETENTION_DAYS == 30
    assert ops_service.OUTBOX_FAILED_RETENTION_DAYS == 90
    assert ops_service.INBOUND_RECEIPT_RETENTION_DAYS == 90
    assert ops_service.API_REQUEST_LOG_RETENTION_DAYS == 90
    assert ops_service.REQUEST_BUCKET_RETENTION_DAYS == 90
