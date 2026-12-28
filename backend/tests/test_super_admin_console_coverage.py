"""Console aggregation helpers against a fake session.

The defensive branches (one bad table must not 500 the console, stored
AI cost is a floor) are exercised without a database by scripting the
session's execute/scalar results.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.services.platform_admin import console as console_mod
from app.services.platform_admin import operations as operations_mod


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows

    def scalar(self):
        return self._rows


class _FakeSession:
    """Scripts execute() results in order; scalar() returns a fixed value."""

    def __init__(self, results, scalar_value=0):
        self._results = list(results)
        self._scalar_value = scalar_value

    async def execute(self, stmt):
        item = self._results.pop(0)
        if isinstance(item, Exception):
            raise item
        return _Result(item)

    async def scalar(self, stmt):
        if isinstance(self._scalar_value, Exception):
            raise self._scalar_value
        return self._scalar_value


@pytest.mark.asyncio
async def test_group_counts_maps_rows_and_unknown_key():
    session = _FakeSession([[("/pricing", 3), (None, None)]])
    rows = await console_mod._group_counts(session, object())
    assert rows == [
        {"key": "/pricing", "count": 3},
        {"key": "unknown", "count": 0},
    ]


@pytest.mark.asyncio
async def test_group_counts_failure_returns_empty_not_500():
    session = _FakeSession([RuntimeError("bad table")])
    assert await console_mod._group_counts(session, object()) == []


@pytest.mark.asyncio
async def test_ai_usage_without_stored_cost_reports_floor():
    # _count uses session.scalar; sequence: tokens, messages, ai_replies,
    # cost_rows, status_rows.
    session = _FakeSession([], scalar_value=0)
    values = iter([1200, 40, 18, 0, 0])
    session.scalar = lambda stmt: _next(values)  # type: ignore[method-assign]
    result = await console_mod._ai_usage(session, datetime.now(timezone.utc))
    assert result["tokens"] == 1200
    assert result["messages"] == 40
    assert result["stored_cost_usd"] is None
    assert result["messages_with_stored_cost"] == 0
    assert result["ai_replies"] == 18
    assert result["messages_without_stored_cost"] == 18
    assert result["cost_coverage_pct"] == 0.0
    assert "floor" in result["cost_note"]


@pytest.mark.asyncio
async def test_ai_usage_with_stored_cost_sums_only_stored_rows():
    session = _FakeSession([], scalar_value=0)
    values = iter([5000, 90, 20, 12, 15, 1.2345678])
    session.scalar = lambda stmt: _next(values)  # type: ignore[method-assign]
    result = await console_mod._ai_usage(session, datetime.now(timezone.utc))
    assert result["stored_cost_usd"] == 1.234568
    assert result["messages_with_stored_cost"] == 12
    # Coverage is against AI replies (20), not all messages (90).
    assert result["cost_coverage_pct"] == 60.0
    assert result["messages_with_cost_status"] == 15
    assert result["messages_without_stored_cost"] == 8


@pytest.mark.asyncio
async def test_ai_usage_cost_query_failure_keeps_none():
    session = _FakeSession([], scalar_value=0)
    values = iter([10, 2, 1, 1, 1])

    async def flaky(stmt):
        try:
            return next(values)
        except StopIteration:
            raise RuntimeError("cast failed") from None

    session.scalar = flaky  # type: ignore[method-assign]
    result = await console_mod._ai_usage(session, datetime.now(timezone.utc))
    assert result["stored_cost_usd"] is None
    assert result["messages_with_stored_cost"] == 1


async def _next(values):
    return next(values)


@pytest.mark.asyncio
async def test_infrastructure_probes_and_honest_unknowns(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "configured-for-test")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    monkeypatch.delenv("TWILIO_ACCOUNT_SID", raising=False)
    session = _FakeSession([[1]])
    result = await operations_mod.infrastructure(session)
    by_name = {s["name"]: s["status"] for s in result["services"]}
    assert by_name["PostgreSQL"] == "operational"
    assert by_name["Redis"] == "not_configured"
    assert by_name["AI provider (OpenRouter)"] == "configured"
    assert by_name["Email provider"] == "not_configured"
    assert by_name["Frontend / CDN"] == "unknown"
    assert result["summary"]["total"] == len(result["services"])
    assert result["summary"]["unknown"] >= 3
    # Credential values never leak into the snapshot.
    assert "configured-for-test" not in repr(result)


@pytest.mark.asyncio
async def test_infrastructure_database_down_is_reported(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6399/0")
    session = _FakeSession([RuntimeError("db down")])
    result = await operations_mod.infrastructure(session)
    by_name = {s["name"]: s["status"] for s in result["services"]}
    assert by_name["PostgreSQL"] == "down"
    assert by_name["Redis"] == "down"
    assert result["summary"]["down"] == 2
