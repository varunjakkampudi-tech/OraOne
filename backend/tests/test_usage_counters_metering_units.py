"""Unit tests for the usage-service counters and metering split modules.

The conditional-upsert statements are built for real and inspected after
compilation; a fake session supplies the row the database would return so
the allow/refuse branches run without Postgres. Platform caps run against
the real in-process cache backend.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

import conftest
from app.database.models.billing import PlanCode
from app.services.cache import InProcessCacheBackend
from app.services.usage_service import counters, metering
from app.services.usage_service.common import (
    METERED_METRICS,
    RESOURCE_METRICS,
    UNLIMITED,
)

ORG = uuid.uuid4()


class _Result:
    def __init__(self, first=None, scalar=None) -> None:
        self._first = first
        self._scalar = scalar

    def first(self):
        return self._first

    def scalar_one(self):
        return self._scalar


class FakeSession:
    def __init__(self, *, results=None, scalars=None) -> None:
        self.results = list(results or [])
        self.scalars = list(scalars or [])
        self.statements: list = []
        self.scalar_statements: list = []
        self.commits = 0

    async def execute(self, stmt):
        self.statements.append(stmt)
        return self.results.pop(0) if self.results else _Result()

    async def scalar(self, stmt):
        self.scalar_statements.append(stmt)
        if callable(self.scalars):
            return self.scalars(stmt)
        return self.scalars.pop(0) if self.scalars else None

    async def commit(self) -> None:
        self.commits += 1


def _params(stmt) -> dict:
    return stmt.compile(dialect=postgresql.dialect()).params


@pytest.fixture(autouse=True)
def _real_reserve_counter(monkeypatch):
    # conftest stubs reserve_counter for the rest of the suite; these tests
    # exercise the real implementation it preserved.
    monkeypatch.setattr(counters, "reserve_counter", conftest.REAL_RESERVE_COUNTER)


# ── counters ─────────────────────────────────────────────────────────────────


async def test_reserve_counter_non_positive_amount_is_free() -> None:
    session = FakeSession()
    assert await counters.reserve_counter(session, ORG, "widget_ai:x", 0, limit=5)
    assert await counters.reserve_counter(session, ORG, "widget_ai:x", -3, limit=5)
    assert session.statements == [] and session.commits == 0


async def test_reserve_counter_amount_above_limit_refused_without_write() -> None:
    session = FakeSession()
    assert not await counters.reserve_counter(session, ORG, "m", 11, limit=10)
    assert session.statements == []


async def test_reserve_counter_success_builds_conditional_upsert() -> None:
    session = FakeSession(results=[_Result(first=(7,))])
    long_metric = "widget_ai:" + "x" * 80
    assert await counters.reserve_counter(session, ORG, long_metric, 3, limit=10)
    assert session.commits == 1
    params = _params(session.statements[0])
    # Metric names are truncated to the column width.
    assert params["metric"] == long_metric[:60]
    assert params["organization_id"] == ORG
    assert params["value"] == 3
    assert len(params["period"]) == len("2026-12-20")


async def test_reserve_counter_conflict_row_missing_means_cap_hit() -> None:
    session = FakeSession(results=[_Result(first=None)])
    assert not await counters.reserve_counter(
        session, ORG, "m", 3, limit=10, granularity="month"
    )
    assert session.commits == 1
    assert len(_params(session.statements[0])["period"]) == len("2026-12")


async def test_reserve_counter_unlimited_records_unconditionally() -> None:
    session = FakeSession(results=[_Result(scalar=12)])
    assert await counters.reserve_counter(session, ORG, "m", 4, limit=-1)
    assert session.commits == 1
    assert _params(session.statements[0])["value"] == 4


async def test_record_counter_zero_is_noop_and_value_returned() -> None:
    session = FakeSession(results=[_Result(scalar=9)])
    assert await counters.record_counter(session, ORG, "m", 0) == 0
    assert session.statements == []
    assert await counters.record_counter(session, ORG, "m", 9, "month") == 9
    assert session.commits == 1


def _platform_cache(monkeypatch) -> InProcessCacheBackend:
    from app.services import cache as cache_module

    backend = InProcessCacheBackend()
    monkeypatch.setattr(cache_module, "get_shared_cache", lambda _ns: backend)
    return backend


def test_reserve_platform_ai_call_success_and_token_accounting(monkeypatch) -> None:
    backend = _platform_cache(monkeypatch)
    monkeypatch.setenv("AI_PLATFORM_DAILY_CALLS", "2")
    monkeypatch.setenv("AI_PLATFORM_DAILY_TOKENS", "1000")
    assert counters.reserve_platform_ai_call(prompt_tokens=100, max_output_tokens=50)
    assert counters.reserve_platform_ai_call(prompt_tokens=100, max_output_tokens=50)
    # Third call exceeds the daily call cap.
    assert not counters.reserve_platform_ai_call(prompt_tokens=1, max_output_tokens=1)
    token_keys = [k for k in backend._store if k.startswith("tokens:")]
    assert backend.get(token_keys[0]) == 300


def test_reserve_platform_ai_call_token_cap_and_oversized_estimate(
    monkeypatch,
) -> None:
    _platform_cache(monkeypatch)
    monkeypatch.setenv("AI_PLATFORM_DAILY_CALLS", "50")
    monkeypatch.setenv("AI_PLATFORM_DAILY_TOKENS", "200")
    # A single estimate larger than the whole cap is refused up front.
    assert not counters.reserve_platform_ai_call(prompt_tokens=500, max_output_tokens=0)
    assert counters.reserve_platform_ai_call(prompt_tokens=150, max_output_tokens=0)
    # Cumulative estimate would cross the cap.
    assert not counters.reserve_platform_ai_call(prompt_tokens=100, max_output_tokens=0)


def test_reserve_platform_ai_call_invalid_env_falls_back_to_defaults(
    monkeypatch,
) -> None:
    _platform_cache(monkeypatch)
    monkeypatch.setenv("AI_PLATFORM_DAILY_CALLS", "not-a-number")
    monkeypatch.setenv("AI_PLATFORM_DAILY_TOKENS", "also-bad")
    assert counters.reserve_platform_ai_call(prompt_tokens=10, max_output_tokens=10)


def test_reserve_platform_ai_call_fails_closed_without_cache(monkeypatch) -> None:
    from app.services import cache as cache_module

    def boom(_namespace):
        raise RuntimeError("cache unavailable")

    monkeypatch.setattr(cache_module, "get_shared_cache", boom)
    monkeypatch.delenv("AI_PLATFORM_DAILY_CALLS", raising=False)
    monkeypatch.delenv("AI_PLATFORM_DAILY_TOKENS", raising=False)
    assert not counters.reserve_platform_ai_call(prompt_tokens=10, max_output_tokens=10)


# ── metering ─────────────────────────────────────────────────────────────────


def test_entry_percent_and_unlimited() -> None:
    entry = metering._entry("agents", "Agents", "resource", 3, 4, None)
    assert entry == {
        "metric": "agents",
        "label": "Agents",
        "category": "resource",
        "used": 3,
        "limit": 4,
        "unlimited": False,
        "percent": 75,
        "period": None,
    }
    over = metering._entry("agents", "Agents", "resource", 9, 4, "2026-12")
    assert over["percent"] == 100
    unlimited = metering._entry("agents", "Agents", "resource", 9, UNLIMITED, None)
    assert unlimited["unlimited"] is True and unlimited["percent"] == 0
    zero = metering._entry("agents", "Agents", "resource", 0, 0, None)
    assert zero["percent"] == 0 and zero["unlimited"] is False


async def test_record_usage_unknown_metric_and_zero_amount_ignored() -> None:
    session = FakeSession()
    assert await metering.record_usage(session, ORG, "nope", 5) == 0
    assert await metering.record_usage(session, ORG, "ai_messages", 0) == 0
    assert session.statements == [] and session.commits == 0


async def test_record_usage_upserts_and_returns_total() -> None:
    session = FakeSession(results=[_Result(scalar=41)])
    assert await metering.record_usage(session, ORG, "ai_messages", 2) == 41
    params = _params(session.statements[0])
    assert params["metric"] == "ai_messages"
    assert params["value"] == 2
    assert session.commits == 1


async def test_metered_value_defaults_to_zero() -> None:
    assert (
        await metering._metered_value(FakeSession(scalars=[None]), ORG, "ai_tokens")
        == 0
    )
    assert (
        await metering._metered_value(FakeSession(scalars=[17]), ORG, "ai_tokens") == 17
    )


async def test_resource_count_users_counts_active_plus_pending_invites() -> None:
    # 3 active members + 2 pending unexpired invitations = 5 seats in use.
    session = FakeSession(scalars=[3, 2])
    assert await metering._resource_count(session, ORG, "users") == 5
    active_sql = str(
        session.scalar_statements[0].compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "organization_members" in active_sql
    assert "status" in active_sql  # active-seat filter
    assert "deleted_at IS NULL" in active_sql
    pending_sql = str(
        session.scalar_statements[1].compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "organization_invitations" in pending_sql
    assert "pending" in pending_sql
    assert "expires_at" in pending_sql  # only unexpired invites hold a seat


async def test_resource_count_agents_and_none() -> None:
    session = FakeSession(scalars=[None])
    assert await metering._resource_count(session, ORG, "agents") == 0
    sql = str(session.scalar_statements[0])
    assert "agents" in sql


def _plan(limits: dict):
    return SimpleNamespace(code=PlanCode.free, name="Free", limits=limits)


def _patch_plan(monkeypatch, limits: dict) -> None:
    async def get_or_create(_session, _org_id):
        return SimpleNamespace(plan=_plan(limits))

    monkeypatch.setattr(
        metering.billing_service, "get_or_create_subscription", get_or_create
    )


async def test_plan_for_returns_subscription_plan(monkeypatch) -> None:
    _patch_plan(monkeypatch, {"agents": 2})
    plan = await metering._plan_for(FakeSession(), ORG)
    assert plan.code is PlanCode.free
    assert plan.limits == {"agents": 2}


async def test_usage_snapshot_covers_every_metric(monkeypatch) -> None:
    _patch_plan(
        monkeypatch,
        {"agents": 5, "users": 3, "ai_messages_per_day": 100},
    )
    session = FakeSession()
    session.scalars = lambda _stmt: 2
    snapshot = await metering.usage_snapshot(session, ORG)
    assert snapshot["plan_code"] == "free"
    assert snapshot["plan_name"] == "Free"
    assert snapshot["generated_at"] is not None
    by_metric = {m["metric"]: m for m in snapshot["metrics"]}
    assert set(by_metric) == set(RESOURCE_METRICS) | set(METERED_METRICS)
    assert by_metric["agents"]["used"] == 2
    assert by_metric["agents"]["limit"] == 5
    assert by_metric["agents"]["category"] == "resource"
    assert by_metric["ai_messages"]["limit"] == 100
    assert by_metric["ai_messages"]["category"] == "metered"
    assert by_metric["ai_messages"]["period"] is not None


async def test_usage_snapshot_plan_without_limits(monkeypatch) -> None:
    async def get_or_create(_session, _org_id):
        return SimpleNamespace(
            plan=SimpleNamespace(code=PlanCode.starter, name="Starter", limits=None)
        )

    monkeypatch.setattr(
        metering.billing_service, "get_or_create_subscription", get_or_create
    )
    session = FakeSession()
    session.scalars = lambda _stmt: 0
    snapshot = await metering.usage_snapshot(session, ORG)
    assert snapshot["plan_code"] == "starter"
    by_metric = {m["metric"]: m for m in snapshot["metrics"]}
    # Resource metrics without a plan limit stay unlimited; metered AI
    # metrics fail closed onto their defaults.
    assert by_metric["agents"]["unlimited"] is True
    assert by_metric["ai_messages"]["unlimited"] is False


async def test_check_quota_resource_allowed_and_exceeded(monkeypatch) -> None:
    _patch_plan(monkeypatch, {"agents": 3})
    allowed = await metering.check_quota(FakeSession(scalars=[2]), ORG, "agents")
    assert allowed == {
        "metric": "agents",
        "allowed": True,
        "used": 2,
        "limit": 3,
        "remaining": 1,
        "unlimited": False,
    }
    exceeded = await metering.check_quota(
        FakeSession(scalars=[3]), ORG, "agents", amount=2
    )
    assert exceeded["allowed"] is False
    assert exceeded["remaining"] == 0


async def test_check_quota_metered_and_unlimited(monkeypatch) -> None:
    _patch_plan(monkeypatch, {"ai_messages_per_day": 10, "agents": -1})
    metered = await metering.check_quota(FakeSession(scalars=[10]), ORG, "ai_messages")
    assert metered["allowed"] is False and metered["limit"] == 10
    unlimited = await metering.check_quota(FakeSession(scalars=[99]), ORG, "agents")
    assert unlimited["allowed"] is True
    assert unlimited["remaining"] is None
    assert unlimited["unlimited"] is True
    assert unlimited["used"] == 99


async def test_check_quota_unknown_metric_is_unlimited(monkeypatch) -> None:
    _patch_plan(monkeypatch, {})
    result = await metering.check_quota(FakeSession(), ORG, "mystery")
    assert result == {
        "metric": "mystery",
        "allowed": True,
        "used": 0,
        "limit": UNLIMITED,
        "remaining": None,
        "unlimited": True,
    }


async def test_enforce_quota_passes_within_limit(monkeypatch) -> None:
    _patch_plan(monkeypatch, {"agents": 5})
    await metering.enforce_quota(FakeSession(scalars=[1]), ORG, "agents")


async def test_enforce_quota_raises_402_with_label(monkeypatch) -> None:
    _patch_plan(monkeypatch, {"agents": 2})
    with pytest.raises(HTTPException) as exc:
        await metering.enforce_quota(FakeSession(scalars=[2]), ORG, "agents")
    assert exc.value.status_code == 402
    assert "Agents" in exc.value.detail
    assert "2/2" in exc.value.detail
