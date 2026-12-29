"""Persisted hourly request buckets (Super Admin checklist section 2).

Covers bucket/window maths, batched fail-open recording, the atomic
upsert shape, persisted-window reads, the console headline selection
(persisted first, per-worker fallback, honest no-data), and migration
0091's service-only RLS shape. No live PostgreSQL: fake sessions in the
same contract style as the backup-status and RLS suites.
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql

from app.services import request_buckets
from app.services.platform_admin.console import (
    combined_request_metrics,
    process_request_metrics,
)
from app.services.request_buckets import (
    bucket_start_for,
    flush_pending,
    note_request,
    pending_counts,
    persisted_totals,
    reset_pending,
    upsert_statement,
    window_start,
)

BACKEND = Path(__file__).resolve().parents[1]
MIGRATION = BACKEND / "alembic" / "versions" / "20261228_0091_request_hourly_buckets.py"
NOW = datetime(2026, 12, 28, 22, 37, 12, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _clean_pending():
    reset_pending()
    yield
    reset_pending()


def _sql(stmt) -> str:
    return str(
        stmt.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )


# ───────────────────────── bucket / window maths ─────────────────────────


def test_bucket_start_floors_to_utc_hour():
    assert bucket_start_for(NOW) == datetime(2026, 12, 28, 22, tzinfo=timezone.utc)
    # Non-UTC input converts first; naive input is read as UTC.
    ist = timezone(timedelta(hours=5, minutes=30))
    assert bucket_start_for(datetime(2026, 12, 29, 4, 7, tzinfo=ist)) == datetime(
        2026, 12, 28, 22, tzinfo=timezone.utc
    )
    assert bucket_start_for(datetime(2026, 12, 28, 22, 59)) == datetime(
        2026, 12, 28, 22, tzinfo=timezone.utc
    )


def test_window_start_is_trailing_hourly_buckets():
    assert window_start(NOW, 24) == datetime(2026, 12, 27, 23, tzinfo=timezone.utc)
    assert window_start(NOW, 24 * 7) == datetime(2026, 12, 21, 23, tzinfo=timezone.utc)


# ───────────────────────── recording / batching ─────────────────────────


class _FlushSession:
    """Records executed statements; optionally fails like a dead database."""

    def __init__(self, *, fail: bool = False):
        self.statements = []
        self.commits = 0
        self.info: dict = {}
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
        self._fail = fail

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, stmt, params=None):
        if self._fail:
            raise ConnectionError("connection dropped")
        self.statements.append(stmt)
        return SimpleNamespace()

    async def commit(self):
        self.commits += 1


async def test_note_request_batches_until_threshold(monkeypatch):
    flushed = []

    async def fake_flush(**kwargs):
        flushed.append(True)
        return True

    monkeypatch.setattr(request_buckets, "flush_pending", fake_flush)
    for _ in range(request_buckets.FLUSH_THRESHOLD - 1):
        await note_request(200, now=NOW, monotonic=100.0)
    assert flushed == []
    assert pending_counts() == {
        bucket_start_for(NOW): (request_buckets.FLUSH_THRESHOLD - 1, 0, 0, 0, 0)
    }
    await note_request(503, now=NOW, monotonic=100.0)
    assert flushed == [True]
    assert pending_counts()[bucket_start_for(NOW)][1] == 1


async def test_note_request_flushes_after_interval(monkeypatch):
    flushed = []

    async def fake_flush(**kwargs):
        flushed.append(kwargs.get("monotonic"))
        return True

    monkeypatch.setattr(request_buckets, "flush_pending", fake_flush)
    # First request starts the interval clock; no flush yet.
    await note_request(200, now=NOW, monotonic=100.0)
    await note_request(
        200, now=NOW, monotonic=100.0 + request_buckets.FLUSH_INTERVAL_SECONDS - 1
    )
    assert flushed == []
    await note_request(
        500, now=NOW, monotonic=100.0 + request_buckets.FLUSH_INTERVAL_SECONDS
    )
    assert flushed == [100.0 + request_buckets.FLUSH_INTERVAL_SECONDS]
    assert pending_counts() == {bucket_start_for(NOW): (3, 1, 0, 0, 0)}


async def test_flush_upserts_each_bucket_once_and_stamps_service_context():
    session = _FlushSession()
    await note_request(200, duration_ms=120, now=NOW, monotonic=0.0)
    await note_request(502, duration_ms=900, now=NOW, monotonic=0.0)
    await note_request(200, now=NOW + timedelta(hours=1), monotonic=0.0)

    assert await flush_pending(session_factory=lambda: session, monotonic=1.0)
    assert pending_counts() == {}
    assert session.commits == 1
    sql = [_sql(stmt) for stmt in session.statements]
    # Three service-context stamps, then one upsert per bucket.
    assert sum("set_config" in stmt for stmt in sql) == 3
    upserts = [stmt for stmt in sql if "INSERT INTO request_hourly_buckets" in stmt]
    assert len(upserts) == 2
    assert all("ON CONFLICT (bucket_start) DO UPDATE" in stmt for stmt in upserts)
    # Atomic add, never overwrite: concurrent workers accumulate.
    assert all(
        "total_requests = (request_hourly_buckets.total_requests + excluded.total_requests)"
        in stmt
        for stmt in upserts
    )
    assert all(
        "server_errors = (request_hourly_buckets.server_errors + excluded.server_errors)"
        in stmt
        for stmt in upserts
    )
    # Latency sums add atomically; the slowest response keeps the max.
    assert all(
        "latency_sample_count = (request_hourly_buckets.latency_sample_count"
        " + excluded.latency_sample_count)" in stmt
        for stmt in upserts
    )
    assert all(
        "latency_total_ms = (request_hourly_buckets.latency_total_ms"
        " + excluded.latency_total_ms)" in stmt
        for stmt in upserts
    )
    assert all(
        "greatest(request_hourly_buckets.latency_max_ms" in stmt for stmt in upserts
    )


async def test_flush_failure_restores_pending_and_never_raises():
    await note_request(500, now=NOW, monotonic=0.0)
    assert not await flush_pending(
        session_factory=lambda: _FlushSession(fail=True), monotonic=1.0
    )
    assert pending_counts() == {bucket_start_for(NOW): (1, 1, 0, 0, 0)}
    # Retry against a healthy session drains the same counts once.
    session = _FlushSession()
    assert await flush_pending(session_factory=lambda: session, monotonic=2.0)
    assert pending_counts() == {}


async def test_flush_with_nothing_pending_is_a_noop():
    assert await flush_pending(session_factory=lambda: _FlushSession(fail=True))


def test_upsert_statement_shape():
    sql = _sql(upsert_statement(bucket_start_for(NOW), 10, 1))
    assert "INSERT INTO request_hourly_buckets" in sql
    assert "ON CONFLICT (bucket_start) DO UPDATE" in sql
    assert "updated_at = now()" in sql
    # NOT NULL timestamps are stamped explicitly, never inserted as NULL.
    assert "NULL" not in sql


# ───────────────────────── persisted window reads ─────────────────────────


class _ReadSession:
    def __init__(self, row=None, *, fail: bool = False):
        self._row = row
        self._fail = fail
        self.statements = []
        self.rollbacks = 0

    async def execute(self, stmt):
        self.statements.append(stmt)
        if self._fail:
            raise ConnectionError("relation does not exist")
        row = self._row
        return SimpleNamespace(one=lambda: row)

    async def rollback(self):
        self.rollbacks += 1


async def test_persisted_totals_sums_trailing_window():
    latest = bucket_start_for(NOW)
    session = _ReadSession(row=(2000, 1, 24, latest, 2000, 400000, 3000))
    result = await persisted_totals(session, now=NOW, hours=24)
    assert result == {
        "window_hours": 24,
        "window_start": "2026-12-27T23:00:00+00:00",
        "total_requests": 2000,
        "server_errors": 1,
        "bucket_count": 24,
        "latest_bucket_start": latest.isoformat(),
        "latency_sample_count": 2000,
        "latency_total_ms": 400000,
        "latency_max_ms": 3000,
        "avg_latency_ms": 200.0,
    }
    sql = _sql(session.statements[0])
    assert "sum(request_hourly_buckets.total_requests)" in sql
    assert "request_hourly_buckets.bucket_start >=" in sql
    assert "request_hourly_buckets.bucket_start <=" in sql
    assert "sum(request_hourly_buckets.latency_sample_count)" in sql
    assert "max(request_hourly_buckets.latency_max_ms)" in sql


async def test_persisted_totals_empty_window_is_zero_not_none():
    session = _ReadSession(row=(0, 0, 0, None, 0, 0, 0))
    result = await persisted_totals(session, now=NOW, hours=24)
    assert result is not None
    assert result["total_requests"] == 0
    assert result["latest_bucket_start"] is None
    # No duration samples: average is unknown, never a fabricated 0ms.
    assert result["latency_sample_count"] == 0
    assert result["avg_latency_ms"] is None


async def test_persisted_totals_failure_is_none_and_rolls_back():
    session = _ReadSession(fail=True)
    assert await persisted_totals(session, now=NOW, hours=24) is None
    assert session.rollbacks == 1


# ───────────────────────── console headline selection ─────────────────────────


def _process(total: int, errors: int) -> dict:
    series = [{"labels": {"status_class": "2xx"}, "value": total - errors}]
    if errors:
        series.append({"labels": {"status_class": "5xx"}, "value": errors})
    return process_request_metrics(
        {"counters": {"http_requests_total": series}, "histograms": {}}
    )


def _window(total: int, errors: int) -> dict:
    return {
        "window_hours": 24,
        "window_start": "2026-12-27T23:00:00+00:00",
        "total_requests": total,
        "server_errors": errors,
        "bucket_count": 24 if total else 0,
        "latest_bucket_start": "2026-12-28T22:00:00+00:00" if total else None,
    }


def test_headline_prefers_persisted_buckets_over_process_counters():
    result = combined_request_metrics(
        _process(10, 5), _window(2000, 1), _window(9000, 9)
    )
    assert result["source"] == "persisted_hourly_buckets"
    assert result["requests_observed"] == 2000
    assert result["server_errors_observed"] == 1
    assert result["error_rate_pct"] == 0.05
    assert result["within_target"] is True
    assert "all workers" in result["scope"]
    assert result["persisted"]["last_7d"]["error_rate_pct"] == 0.1
    # The per-worker figure stays available, labelled, underneath.
    assert result["process"]["requests_observed"] == 10


def test_headline_falls_back_to_process_counters_when_buckets_empty():
    result = combined_request_metrics(_process(100, 1), _window(0, 0), _window(0, 0))
    assert result["source"] == "process_counters"
    assert result["error_rate_pct"] == 1.0
    assert result["within_target"] is False
    assert "resets on restart" in result["scope"]
    assert result["persisted"]["available"] is True


def test_headline_falls_back_when_buckets_unreadable():
    result = combined_request_metrics(_process(0, 0), None, None)
    assert result["source"] == "process_counters"
    assert result["error_rate_pct"] is None
    assert result["persisted"]["available"] is False
    assert "could not be read" in result["persisted"]["note"]


def test_headline_no_data_anywhere_is_never_zero_percent():
    result = combined_request_metrics(_process(0, 0), _window(0, 0), _window(0, 0))
    assert result["source"] == "persisted_hourly_buckets"
    assert result["requests_observed"] == 0
    assert result["error_rate_pct"] is None
    assert result["within_target"] is None


# ───────────────────────── migration 0091 shape ─────────────────────────


def _load_migration():
    spec = importlib.util.spec_from_file_location("request_buckets_0091", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_chain_and_classification():
    migration = _load_migration()
    assert migration.revision == "0091_request_hourly_buckets"
    assert migration.down_revision == "0090_backup_status_records"
    assert migration.GLOBAL_TABLES == ("request_hourly_buckets",)
    assert migration.SERVICE_ONLY_TABLES == ("request_hourly_buckets",)


def test_migration_service_only_rls_shape():
    migration = _load_migration()
    executed: list[str] = []
    created: dict = {}
    original = migration.op
    migration.op = SimpleNamespace(
        execute=executed.append,
        create_table=lambda name, *cols, **kw: created.update(name=name),
        create_index=lambda *args, **kw: None,
        drop_table=lambda name: created.update(dropped=name),
    )
    try:
        migration.upgrade()
        migration.downgrade()
    finally:
        migration.op = original
    joined = "\n".join(executed)
    assert created == {
        "name": "request_hourly_buckets",
        "dropped": "request_hourly_buckets",
    }
    assert (
        "ALTER TABLE public.request_hourly_buckets ENABLE ROW LEVEL SECURITY" in joined
    )
    assert (
        "ALTER TABLE public.request_hourly_buckets FORCE ROW LEVEL SECURITY" in joined
    )
    assert "current_setting('app.bypass_rls', true) = 'on'" in joined
    assert (
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.request_hourly_buckets "
        "TO oraone_app" in joined
    )
