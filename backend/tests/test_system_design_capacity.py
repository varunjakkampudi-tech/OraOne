"""System-design audit fixes: capacity model, sliding-window rate limit,
idempotency-key bounds and Postgres statement timeouts.

See docs/architecture/SYSTEM-DESIGN.md for the audit these tests pin.
"""

from __future__ import annotations

import json
import time

import pytest
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse

from app.middleware import idempotency, rate_limit
from app.services import capacity
from app.services.cache import InProcessCacheBackend

# ---------------------------------------------------------------- capacity


def test_shipped_layout_is_within_connection_budget() -> None:
    # docker-compose.prod.yml: 2 API workers + worker + migrate, pool 2+3,
    # Postgres max_connections 60.
    budget = capacity.connection_budget(
        api_workers=2, pool_size=2, max_overflow=3, postgres_max_connections=60
    )
    assert budget.processes == 4
    assert budget.peak_connections == 20
    assert budget.allowed_connections == 48
    assert budget.headroom_connections == 28
    assert budget.within_budget


def test_oversized_layout_exceeds_budget() -> None:
    budget = capacity.connection_budget(
        api_workers=16, pool_size=5, max_overflow=5, postgres_max_connections=60
    )
    assert budget.peak_connections == 180
    assert not budget.within_budget
    assert budget.headroom_connections < 0


def test_capacity_problems_defaults_pass_and_oversizing_fails() -> None:
    assert capacity.capacity_problems({}) == []
    problems = capacity.capacity_problems({"GUNICORN_WORKERS": "16"})
    assert len(problems) == 1
    assert "POSTGRES_MAX_CONNECTIONS=60" in problems[0]
    # Raising the Postgres ceiling together with the workers passes again.
    assert (
        capacity.capacity_problems(
            {"GUNICORN_WORKERS": "16", "POSTGRES_MAX_CONNECTIONS": "200"}
        )
        == []
    )
    # Garbage values fall back to the shipped defaults, never crash boot.
    assert capacity.capacity_problems({"GUNICORN_WORKERS": "many"}) == []


def test_capacity_problems_wired_into_startup_checks() -> None:
    from app.core.startup_checks import find_configuration_problems

    problems = find_configuration_problems({"GUNICORN_WORKERS": "64"})
    assert any("peak" in problem for problem in problems)


def test_littles_law_and_growth_estimates() -> None:
    assert capacity.required_concurrency(2, 10) == 20
    assert capacity.max_requests_per_second(20, 10) == 2
    assert capacity.storage_bytes(1000, 500, 365) == 182_500_000
    # 1024-dim float32 vectors: 4 KiB per chunk.
    assert capacity.embedding_bytes(100_000, 1024) == 409_600_000
    assert capacity.redis_bytes(1000, 100) == 190_000
    with pytest.raises(ValueError):
        capacity.max_requests_per_second(1, 0)
    with pytest.raises(ValueError):
        capacity.connection_budget(
            api_workers=0, pool_size=2, max_overflow=3, postgres_max_connections=60
        )


# ------------------------------------------------------------- rate limiting


def _request(path: str = "/api/agents", method: str = "GET") -> Request:
    return Request(
        {
            "type": "http",
            "method": method,
            "path": path,
            "headers": [],
            "client": ("203.0.113.7", 1234),
        }
    )


async def _ok(_request: Request) -> JSONResponse:
    return JSONResponse({"ok": True})


@pytest.fixture
def rate_cache(monkeypatch):
    cache = InProcessCacheBackend()
    monkeypatch.setattr(rate_limit, "_cache", lambda: cache)
    return cache


async def test_rate_limit_headers_on_success_and_429(rate_cache, monkeypatch) -> None:
    tier = next(t for t in rate_limit.TIERS if t.name == "api")
    monkeypatch.setattr(tier, "limit", 2)
    first = await rate_limit.rate_limit_middleware(_request(), _ok)
    assert first.status_code == 200
    assert first.headers["X-RateLimit-Limit"] == "2"
    assert first.headers["X-RateLimit-Remaining"] == "1"
    assert int(first.headers["X-RateLimit-Reset"]) > int(time.time())
    await rate_limit.rate_limit_middleware(_request(), _ok)
    blocked = await rate_limit.rate_limit_middleware(_request(), _ok)
    assert blocked.status_code == 429
    # Retry-After is time to window roll, never more than the window.
    assert 1 <= int(blocked.headers["Retry-After"]) <= tier.window_seconds
    assert blocked.headers["X-RateLimit-Remaining"] == "0"


async def test_sliding_window_blocks_boundary_burst(rate_cache, monkeypatch) -> None:
    """Spending the limit late in one window must not reset it instantly."""
    tier = next(t for t in rate_limit.TIERS if t.name == "api")
    monkeypatch.setattr(tier, "limit", 10)
    now = time.time()
    bucket = int(now // tier.window_seconds)
    # Previous window was fully spent; the caller is the test client IP.
    rate_cache.set(f"api:ip:203.0.113.7:{bucket - 1}", 10, ttl_seconds=3600)
    # Freeze time at the very start of the current window: the weighted
    # estimate is ~10 previous + 1 current, over the limit of 10.
    monkeypatch.setattr(rate_limit.time, "time", lambda: bucket * tier.window_seconds)
    blocked = await rate_limit.rate_limit_middleware(_request(), _ok)
    assert blocked.status_code == 429


# --------------------------------------------------------------- idempotency


def _idem_request(key: str) -> Request:
    body = json.dumps({"name": "x"}).encode()
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/agents",
            "headers": [
                (b"idempotency-key", key.encode()),
                (b"content-length", str(len(body)).encode()),
            ],
            "client": ("203.0.113.7", 1234),
            "query_string": b"",
        },
        receive=receive,
    )


async def test_oversized_or_spaced_idempotency_key_refused(monkeypatch) -> None:
    cache = InProcessCacheBackend()
    monkeypatch.setattr(idempotency, "_cache", lambda: cache)
    calls = 0

    async def call_next(_request: Request) -> StreamingResponse:
        nonlocal calls
        calls += 1
        # BaseHTTPMiddleware hands the idempotency layer a streaming body.
        return StreamingResponse(iter([b'{"ok": true}']), media_type="application/json")

    for bad_key in ("k" * 256, "has space", "tab\tkey"):
        response = await idempotency.idempotency_middleware(
            _idem_request(bad_key), call_next
        )
        assert response.status_code == 400
    assert calls == 0
    # A normal UUID-shaped key still works and replays.
    key = "550e8400-e29b-41d4-a716-446655440000"
    first = await idempotency.idempotency_middleware(_idem_request(key), call_next)
    second = await idempotency.idempotency_middleware(_idem_request(key), call_next)
    assert first.status_code == second.status_code == 200
    assert calls == 1


# ---------------------------------------------------------- statement timeouts


def test_statement_timeout_defaults_and_overrides(monkeypatch) -> None:
    from app.database.session import statement_timeout_settings

    for name in (
        "DB_STATEMENT_TIMEOUT_MS",
        "DB_LOCK_TIMEOUT_MS",
        "DB_IDLE_IN_TRANSACTION_TIMEOUT_MS",
    ):
        monkeypatch.delenv(name, raising=False)
    assert statement_timeout_settings() == {
        "statement_timeout": "30000",
        "lock_timeout": "5000",
        "idle_in_transaction_session_timeout": "60000",
    }
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "0")  # 0 disables
    monkeypatch.setenv("DB_LOCK_TIMEOUT_MS", "garbage")  # falls back
    monkeypatch.setenv("DB_IDLE_IN_TRANSACTION_TIMEOUT_MS", "-5")  # falls back
    settings = statement_timeout_settings()
    assert "statement_timeout" not in settings
    assert settings["lock_timeout"] == "5000"
    assert settings["idle_in_transaction_session_timeout"] == "60000"
