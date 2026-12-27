"""Regression tests for backend isolation hardening.

Covers: owner-token cache locks, unverified widget identity, webhook
project scoping, crawler robots/sitemap scope, validation error shape
and provider error leakage.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services.cache import InProcessCacheBackend


def test_cache_lock_owner_token_delete_and_extend():
    cache = InProcessCacheBackend()
    assert cache.set_if_not_exists("lock", "owner-a", ttl_seconds=30)
    assert not cache.delete_if_value("lock", "owner-b")
    assert not cache.extend_if_value("lock", "owner-b", 30)
    assert cache.extend_if_value("lock", "owner-a", 30)
    assert cache.delete_if_value("lock", "owner-a")
    assert cache.get("lock") is None


@pytest.mark.asyncio
async def test_unverified_widget_identity_never_merges(monkeypatch):
    from app.services import visitor_service

    victim = SimpleNamespace(
        id=uuid.uuid4(),
        visitor_key="victim-key",
        name="Victim",
        email="victim@example.test",
        phone=None,
        shared_context={},
        channels_used=["chat"],
        aliases=[],
        memory=[{"role": "user", "text": "private detail", "at": "2026-01-01"}],
        conversation_count=1,
        last_conversation_id=None,
        lead_score=None,
        lead_status=None,
        last_seen_at=None,
    )
    created = {}

    async def fake_by_key(session, org, project, key):
        return None

    async def fake_by_identity(session, org, project, email=None, phone=None):
        raise AssertionError("unverified identity must not be looked up")

    class FakeSession:
        def add(self, profile):
            created["profile"] = profile

        async def flush(self):
            pass

    monkeypatch.setattr(visitor_service, "_lookup_by_key", fake_by_key)
    monkeypatch.setattr(visitor_service, "find_by_identity", fake_by_identity)

    profile = await visitor_service.upsert_profile(
        FakeSession(),
        organization_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        visitor_key="attacker-key",
        email="victim@example.test",
        phone="+919999999999",
        context={"email": "victim@example.test", "company": "Acme"},
    )

    assert profile.id != victim.id
    assert profile.email is None
    assert profile.phone is None
    assert "email" not in (profile.shared_context or {})
    assert profile.memory == []


@pytest.mark.asyncio
async def test_webhook_endpoint_scoped_to_project(monkeypatch):
    from app.api.webhooks import routes

    endpoint = SimpleNamespace(id=uuid.uuid4(), project_id=uuid.uuid4())

    async def fake_get(session, org_id, endpoint_id):
        return endpoint

    monkeypatch.setattr(routes.webhook_service, "get_endpoint", fake_get)
    ctx = SimpleNamespace(organization_id=uuid.uuid4())
    other_project = SimpleNamespace(project_id=uuid.uuid4())
    with pytest.raises(HTTPException) as exc:
        await routes._require_endpoint(None, ctx, other_project, endpoint.id)
    assert exc.value.status_code == 404

    same_project = SimpleNamespace(project_id=endpoint.project_id)
    assert (
        await routes._require_endpoint(None, ctx, same_project, endpoint.id) is endpoint
    )


def test_cgnat_is_not_public():
    from app.services.website_crawler.safety import _is_public_ip

    assert not _is_public_ip("100.64.1.1")
    assert _is_public_ip("8.8.8.8")


@pytest.mark.asyncio
async def test_robots_loaded_via_pinned_fetch(monkeypatch):
    from app.services.website_crawler import discovery

    async def fake_fetch(client, url):
        assert url == "https://example.com/robots.txt"
        return 200, "text/plain", "User-agent: *\nDisallow: /private\n"

    monkeypatch.setattr(discovery, "_fetch", fake_fetch)
    robots = await discovery.load_robots(object(), "https://example.com/")
    assert robots is not None
    assert not robots.can_fetch("OraOneBot", "https://example.com/private/x")
    assert robots.can_fetch("OraOneBot", "https://example.com/public")
    # Legacy sync entry point performs no network I/O.
    assert discovery._load_robots("https://example.com/") is None


@pytest.mark.asyncio
async def test_sitemap_discovery_stays_in_scope(monkeypatch):
    from app.services.website_crawler import discovery

    fetched = []

    async def fake_fetch(client, url):
        fetched.append(url)
        if url.endswith("sitemap.xml"):
            return (
                200,
                "application/xml",
                "<urlset><url><loc>https://example.com/a</loc></url>"
                "<url><loc>https://evil.example.net/b.xml</loc></url></urlset>",
            )
        return 404, "text/html", ""

    monkeypatch.setattr(discovery, "_fetch", fake_fetch)
    urls = await discovery.discover_sitemap_urls(
        object(),
        "https://example.com/",
        10,
        extra_roots=["https://evil.example.net/sitemap.xml"],
    )
    assert urls == ["https://example.com/a"]
    assert all("evil.example.net" not in url for url in fetched)


def test_provider_error_does_not_leak_vendor_text():
    from app.providers.openrouter_provider import OpenRouterProvider

    provider = OpenRouterProvider.__new__(OpenRouterProvider)
    error = provider._translate_error(RuntimeError("account acct_123 quota detail"))
    assert "acct_123" not in str(error)
    assert error.code == "provider"


@pytest.mark.asyncio
async def test_validation_handler_strips_input():
    from fastapi.exceptions import RequestValidationError

    from server import structured_validation_handler

    exc = RequestValidationError(
        [
            {
                "loc": ("body", "code"),
                "msg": "Field required",
                "type": "missing",
                "input": {"code": "123456"},
                "ctx": {"secret": "x"},
            }
        ]
    )
    request = SimpleNamespace(state=SimpleNamespace(request_id="req-1"))
    response = await structured_validation_handler(request, exc)
    body = response.body.decode()
    assert response.status_code == 422
    assert "123456" not in body
    assert "VALIDATION_ERROR" in body


# ---------------------------------------------------------------------------
# Cache base-class fallback + Redis owner-token scripts
# ---------------------------------------------------------------------------


def test_cache_base_fallback_delete_and_extend_if_value():
    from app.services.cache import CacheBackend

    class DictCache(CacheBackend):
        def __init__(self):
            self.store = {}
            self.ttls = {}

        def get(self, key):
            return self.store.get(key)

        def set(self, key, value, ttl_seconds=None):
            self.store[key] = value
            self.ttls[key] = ttl_seconds

        def delete(self, key):
            self.store.pop(key, None)

        def clear(self):
            self.store.clear()

    cache = DictCache()
    cache.set("lock", "owner-a", ttl_seconds=30)
    assert not cache.delete_if_value("lock", "owner-b")
    assert not cache.extend_if_value("lock", "owner-b", 60)
    assert cache.get("lock") == "owner-a"
    assert cache.extend_if_value("lock", "owner-a", 60)
    assert cache.ttls["lock"] == 60
    assert cache.delete_if_value("lock", "owner-a")
    assert cache.get("lock") is None
    assert not cache.delete_if_value("lock", "owner-a")


def test_redis_cache_owner_token_scripts():
    import json

    from app.services.cache import RedisCacheBackend

    calls = []

    class FakeRedis:
        def eval(self, script, num_keys, key, *args):
            calls.append((script, num_keys, key, args))
            return 1 if len(calls) == 1 else 0

    backend = RedisCacheBackend.__new__(RedisCacheBackend)
    backend._redis = FakeRedis()
    backend._prefix = "test:"

    assert backend.delete_if_value("lock", "owner-a") is True
    assert backend.extend_if_value("lock", "owner-b", 45) is False

    delete_script, num_keys, key, args = calls[0]
    assert "redis.call('del'" in delete_script
    assert num_keys == 1
    assert key == "test:lock"
    assert args == (json.dumps("owner-a"),)

    extend_script, _, extend_key, extend_args = calls[1]
    assert "redis.call('expire'" in extend_script
    assert extend_key == "test:lock"
    assert extend_args == (json.dumps("owner-b"), "45")


# ---------------------------------------------------------------------------
# Idempotency: secret detection, project scope, lock heartbeat, no-cache
# ---------------------------------------------------------------------------


def _idem_request(*, project="project-a", key="key-1", api_key=None):
    from starlette.requests import Request

    headers = [(b"idempotency-key", key.encode())]
    if project is not None:
        headers.append((b"x-project-id", project.encode()))
    if api_key is not None:
        headers.append((b"x-api-key", api_key.encode()))
    else:
        headers.append((b"authorization", b"Bearer test-credential"))
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/api-keys",
            "headers": headers,
            "query_string": b"",
            "client": ("127.0.0.1", 0),
        }
    )


class _Streamed:
    def __init__(self, status_code, payload):
        import json as _json

        self.status_code = status_code
        self.headers = {"content-type": "application/json"}
        self.media_type = "application/json"
        self._body = _json.dumps(payload).encode()

    @property
    async def body_iterator(self):
        yield self._body


def test_contains_secret_nested_and_list_shapes():
    from app.middleware.idempotency import _contains_secret

    assert _contains_secret({"api_key": "x"})
    assert _contains_secret({"items": [{"nested": {"refresh_token": "x"}}]})
    assert _contains_secret([{"webhook_secret": "x"}])
    assert _contains_secret({"user": {"password_hash": "x"}})
    assert not _contains_secret({"id": "1", "items": [{"name": "plain"}]})
    assert not _contains_secret([1, "two", None])
    assert not _contains_secret("secret")
    assert not _contains_secret(None)


def test_scope_key_includes_project_and_api_key_principal_is_digest():
    from app.middleware.idempotency import _principal, _scope_key

    key_a = _scope_key(_idem_request(project="project-a"), "same-key")
    key_b = _scope_key(_idem_request(project="project-b"), "same-key")
    key_none = _scope_key(_idem_request(project=None), "same-key")
    assert key_a != key_b
    assert ":project:project-a:" in key_a
    assert ":project:project-b:" in key_b
    assert ":project::" in key_none

    principal = _principal(_idem_request(api_key="presented-api-key"))
    assert principal.startswith("cred:")
    assert "presented-api-key" not in principal
    # Same credential scopes identically; a different one never collides.
    assert principal == _principal(_idem_request(api_key="presented-api-key"))
    assert principal != _principal(_idem_request(api_key="other-api-key"))


@pytest.mark.asyncio
async def test_idempotency_nested_secret_and_error_responses_not_cached(monkeypatch):
    from app.middleware import idempotency as idem

    shared = InProcessCacheBackend()
    monkeypatch.setattr(idem, "_cache", lambda: shared)
    calls = 0

    async def call_next(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _Streamed(403, {"error": "forbidden for now"})
        return _Streamed(201, {"items": [{"nested": {"refresh_token": "one-time"}}]})

    first = await idem.idempotency_middleware(_idem_request(key="nested"), call_next)
    second = await idem.idempotency_middleware(_idem_request(key="nested"), call_next)
    third = await idem.idempotency_middleware(_idem_request(key="nested"), call_next)

    assert first.status_code == 403
    assert second.status_code == 201 and third.status_code == 201
    # Neither the transient 403 nor the secret-bearing 201 was replayed.
    assert calls == 3
    assert third.headers.get("Idempotency-Replayed") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("extend_mode", ["ok", "lost", "error"])
async def test_idempotency_lock_heartbeat_extends_only_for_owner(
    monkeypatch, extend_mode
):
    import asyncio

    from app.middleware import idempotency as idem

    extend_calls = []

    class RecordingCache(InProcessCacheBackend):
        def extend_if_value(self, key, value, ttl_seconds):
            extend_calls.append((key, value, ttl_seconds))
            if extend_mode == "error":
                raise RuntimeError("cache unavailable")
            if extend_mode == "lost":
                return False
            return super().extend_if_value(key, value, ttl_seconds)

    shared = RecordingCache()
    monkeypatch.setattr(idem, "_cache", lambda: shared)
    monkeypatch.setattr(idem, "_LOCK_TTL_SECONDS", 0.03)

    async def slow_call_next(request):
        await asyncio.sleep(0.055)
        return _Streamed(201, {"id": "created"})

    response = await idem.idempotency_middleware(
        _idem_request(key=f"heartbeat-{extend_mode}"), slow_call_next
    )

    assert response.status_code == 201
    assert extend_calls, "heartbeat never tried to extend the lock"
    lock_key, owner, ttl = extend_calls[0]
    assert lock_key.startswith("lock:POST:/api/api-keys:")
    assert ":project:project-a:" in lock_key
    assert owner and owner is not True
    assert ttl == 0.03
    if extend_mode == "ok":
        # Repeated heartbeats keep extending with the same owner token.
        assert all(call[1] == owner for call in extend_calls)
    else:
        # A lost lock or a cache error stops the heartbeat quietly.
        assert len(extend_calls) == 1
    # Lock released by owner token once the mutation finished.
    assert shared.get(lock_key) is None


# ---------------------------------------------------------------------------
# Webhook management handlers: project is the boundary on every verb
# ---------------------------------------------------------------------------


def _webhook_fixture(monkeypatch):
    from datetime import datetime, timezone

    from app.api.webhooks import routes

    project_id = uuid.uuid4()
    endpoint = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=project_id,
        url="https://hooks.example.com/in",
        description=None,
        status="active",
        events=["agent.created"],
        failure_count=0,
        last_status=None,
        last_delivery_at=None,
        created_at=datetime.now(timezone.utc),
        secret="test-signing-value",
    )
    delivery = SimpleNamespace(
        id=uuid.uuid4(),
        event="webhook.test",
        success=True,
        status_code=200,
        attempts=1,
        error=None,
        created_at=datetime.now(timezone.utc),
    )
    calls = []

    async def get_endpoint(session, org_id, endpoint_id):
        return endpoint

    async def record(name, *args, **kwargs):
        calls.append(name)
        return delivery

    monkeypatch.setattr(routes.webhook_service, "get_endpoint", get_endpoint)
    monkeypatch.setattr(
        routes.webhook_service,
        "update_endpoint",
        lambda *a, **k: record("update", *a, **k),
    )
    monkeypatch.setattr(
        routes.webhook_service,
        "delete_endpoint",
        lambda *a, **k: record("delete", *a, **k),
    )
    monkeypatch.setattr(
        routes.webhook_service,
        "rotate_secret",
        lambda *a, **k: record("rotate", *a, **k),
    )
    monkeypatch.setattr(
        routes.webhook_service, "send_test", lambda *a, **k: record("test", *a, **k)
    )

    async def list_deliveries(session, org_id, endpoint_id=None, limit=50):
        calls.append("deliveries")
        return [delivery]

    monkeypatch.setattr(routes.webhook_service, "list_deliveries", list_deliveries)
    monkeypatch.setattr(routes, "audit", lambda *a, **k: None)

    class FakeSession:
        async def commit(self):
            calls.append("commit")

    ctx = SimpleNamespace(organization_id=uuid.uuid4(), user_id=uuid.uuid4())
    return routes, endpoint, delivery, calls, FakeSession(), ctx, project_id


@pytest.mark.asyncio
async def test_webhook_handlers_same_project_succeed(monkeypatch):
    from app.schemas.webhooks import WebhookUpdateRequest

    routes, endpoint, delivery, calls, session, ctx, project_id = _webhook_fixture(
        monkeypatch
    )
    pctx = SimpleNamespace(project_id=project_id)

    updated = await routes.update_webhook(
        endpoint.id, WebhookUpdateRequest(description="new"), ctx, pctx, session
    )
    assert updated.id == endpoint.id

    rotated = await routes.rotate_webhook_secret(endpoint.id, ctx, pctx, session)
    assert rotated.webhook.id == endpoint.id
    assert rotated.secret == "test-signing-value"

    tested = await routes.test_webhook(endpoint.id, ctx, pctx, session)
    assert tested.id == delivery.id

    deliveries = await routes.webhook_deliveries(endpoint.id, 10, ctx, pctx, session)
    assert [d.id for d in deliveries] == [delivery.id]

    deleted = await routes.delete_webhook(endpoint.id, ctx, pctx, session)
    assert deleted == {"status": "deleted", "id": str(endpoint.id)}

    assert calls == [
        "update",
        "commit",
        "rotate",
        "commit",
        "test",
        "commit",
        "deliveries",
        "delete",
        "commit",
    ]


@pytest.mark.asyncio
async def test_webhook_handlers_cross_project_are_404(monkeypatch):
    from app.schemas.webhooks import WebhookUpdateRequest

    routes, endpoint, _delivery, calls, session, ctx, _project_id = _webhook_fixture(
        monkeypatch
    )
    other = SimpleNamespace(project_id=uuid.uuid4())

    attempts = [
        lambda: routes.update_webhook(
            endpoint.id, WebhookUpdateRequest(description="x"), ctx, other, session
        ),
        lambda: routes.delete_webhook(endpoint.id, ctx, other, session),
        lambda: routes.rotate_webhook_secret(endpoint.id, ctx, other, session),
        lambda: routes.test_webhook(endpoint.id, ctx, other, session),
        lambda: routes.webhook_deliveries(endpoint.id, 10, ctx, other, session),
    ]
    for attempt in attempts:
        with pytest.raises(HTTPException) as exc:
            await attempt()
        assert exc.value.status_code == 404
    # No mutation, delivery or commit happened for another project's endpoint.
    assert calls == []


# ---------------------------------------------------------------------------
# Visitor identity: provider-verified claims may resolve/merge
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_verified_widget_identity_resolves_existing_profile(monkeypatch):
    from app.services import visitor_service

    existing = SimpleNamespace(
        id=uuid.uuid4(),
        visitor_key="wa-original",
        name="Known Person",
        email="known@example.test",
        phone="+919999999999",
        shared_context={"company": "Acme"},
        channels_used=["whatsapp"],
        aliases=[],
        memory=[],
        conversation_count=2,
        last_conversation_id=None,
        lead_score=None,
        lead_status=None,
        last_seen_at=None,
    )
    seen = {}

    async def fake_by_key(session, org, project, key):
        return None

    async def fake_by_identity(session, org, project, email=None, phone=None):
        seen["email"] = email
        seen["phone"] = phone
        return existing

    class FakeSession:
        async def flush(self):
            pass

    monkeypatch.setattr(visitor_service, "_lookup_by_key", fake_by_key)
    monkeypatch.setattr(visitor_service, "find_by_identity", fake_by_identity)

    profile = await visitor_service.upsert_profile(
        FakeSession(),
        organization_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        visitor_key="wa-new-device",
        channel="whatsapp",
        email="known@example.test",
        phone="+919999999999",
        context={"email": "known@example.test"},
        identity_verified=True,
    )

    assert profile is existing
    assert seen == {"email": "known@example.test", "phone": "+919999999999"}
    assert "wa-new-device" in profile.aliases
    assert profile.email == "known@example.test"


@pytest.mark.asyncio
async def test_verified_identity_is_stored_on_new_profile(monkeypatch):
    from app.services import visitor_service

    created = {}

    async def fake_by_key(session, org, project, key):
        return None

    async def fake_by_identity(session, org, project, email=None, phone=None):
        return None

    class FakeSession:
        def add(self, profile):
            created["profile"] = profile

        async def flush(self):
            pass

    monkeypatch.setattr(visitor_service, "_lookup_by_key", fake_by_key)
    monkeypatch.setattr(visitor_service, "find_by_identity", fake_by_identity)

    profile = await visitor_service.upsert_profile(
        FakeSession(),
        organization_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        visitor_key="sms-1",
        channel="sms",
        email="new@example.test",
        phone="+919888888888",
        context={"email": "new@example.test", "company": "Acme"},
        identity_verified=True,
    )

    assert created["profile"] is profile
    assert profile.email == "new@example.test"
    assert profile.phone == "+919888888888"
    assert profile.shared_context.get("email") == "new@example.test"


# ---------------------------------------------------------------------------
# Crawler egress: robots failures, redirect credential stripping, runner
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["missing", "error"])
async def test_load_robots_failures_return_none(monkeypatch, mode):
    from app.services.website_crawler import discovery

    async def fake_fetch(client, url):
        if mode == "error":
            raise RuntimeError("pinned fetch failed")
        return 404, "text/html", "not found"

    monkeypatch.setattr(discovery, "_fetch", fake_fetch)
    assert await discovery.load_robots(object(), "https://example.com/") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "location,expect_stripped",
    [
        ("https://other.example.net/landing", True),
        ("https://example.com/next", False),
    ],
)
async def test_crawler_redirect_strips_credentials_cross_origin(
    monkeypatch, location, expect_stripped
):
    from app.services.website_crawler import safety

    async def fake_pin(url):
        return SimpleNamespace(url=url)

    calls = []

    async def fake_pinned(
        client, method, target, *, max_bytes, follow_redirects=False, **kwargs
    ):
        assert max_bytes == safety.MAX_BYTES
        calls.append((target.url, kwargs))
        if len(calls) == 1:
            return SimpleNamespace(
                status_code=302,
                headers={"location": location},
                content=b"",
                encoding="utf-8",
            )
        return SimpleNamespace(
            status_code=200,
            headers={"content-type": "text/html"},
            content=b"ok",
            encoding="utf-8",
        )

    monkeypatch.setattr(safety, "_pin_public_target", fake_pin)
    monkeypatch.setattr(safety, "pinned_request_capped", fake_pinned)

    client = SimpleNamespace(
        headers={
            "Authorization": "Bearer site-value",
            "Cookie": "session=abc",
            "X-Custom": "v",
            "User-Agent": "OraOneBot",
            "Accept": "text/html",
        }
    )
    status, _ctype, text = await safety._fetch(client, "https://example.com/start")

    assert status == 200
    assert text == "ok"
    assert calls[0][1] == {}
    if expect_stripped:
        assert calls[1][0] == "https://other.example.net/landing"
        assert calls[1][1]["headers"] == {
            "Authorization": "",
            "Cookie": "",
            "X-Custom": "",
        }
        assert calls[1][1]["auth"] is None
    else:
        assert calls[1][1] == {}


@pytest.mark.asyncio
async def test_runner_loads_robots_without_site_credentials(monkeypatch):
    import asyncio

    import httpx

    from app.database.models.website import CrawlMode
    from app.services.website_crawler import runner

    website = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        deleted_at=None,
        base_url="https://example.com/",
        crawl_mode=CrawlMode.single,
        include_paths=[],
        exclude_paths=[],
        allowed_domains=[],
        max_pages=10,
        max_depth=0,
        max_concurrency=1,
        auth_config={"type": "bearer", "token": "site-value"},
        respect_robots=True,
        crawl_delay_ms=0,
        status=None,
        error="old",
        render_js=False,
    )
    job = SimpleNamespace(
        website_id=website.id,
        status=None,
        error=None,
        finished_at=None,
        started_at=None,
        worker_count=0,
        heartbeat_at=None,
    )

    class FakeSession:
        async def get(self, model, _id):
            return job if model.__name__ == "CrawlJob" else website

        async def scalar(self, _stmt):
            return 1  # resuming: frontier already seeded

        async def commit(self):
            pass

        async def rollback(self):
            pass

    client_kwargs = []

    class FakeClient:
        def __init__(self, **kwargs):
            client_kwargs.append(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    robots = SimpleNamespace(crawl_delay=lambda ua: None)
    robots_calls = []

    async def fake_load_robots(client, base):
        robots_calls.append((client, base))
        return robots

    engine_kwargs = {}

    class FakeEngine:
        def __init__(self, **kwargs):
            engine_kwargs.update(kwargs)
            self.stop = asyncio.Event()

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(runner, "load_robots", fake_load_robots)
    monkeypatch.setattr(runner.crawler_queue, "requeue_stale", noop)
    monkeypatch.setattr(runner, "_Engine", FakeEngine)
    monkeypatch.setattr(runner, "_controller", noop)
    monkeypatch.setattr(runner, "_worker", noop)
    monkeypatch.setattr(runner, "_finalize", noop)

    await runner._seed_and_run(FakeSession(), uuid.uuid4())

    # Robots client carries no site headers/auth, unlike the crawl client.
    assert client_kwargs == [{"timeout": runner.FETCH_TIMEOUT}]
    assert robots_calls[0][1] == "https://example.com/"
    assert engine_kwargs["robots"] is robots


# ---------------------------------------------------------------------------
# Provider errors: vendor detail never reaches the caller
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "exc_name,message,code",
    [
        ("APITimeoutError", "timed out for acct_123", "timeout"),
        ("RateLimitError", "quota for acct_123", "rate_limit"),
        ("AuthenticationError", "key acct_123 rejected", "auth"),
        ("APIConnectionError", "connect acct_123 failed", "network"),
        ("RuntimeError", "maximum context for acct_123", "context_overflow"),
        ("RuntimeError", "vendor detail acct_123", "provider"),
    ],
)
def test_openrouter_error_mapping_hides_vendor_text(exc_name, message, code):
    from app.providers.openrouter_provider import OpenRouterProvider

    exc_type = type(exc_name, (Exception,), {})
    provider = OpenRouterProvider.__new__(OpenRouterProvider)
    error = provider._translate_error(exc_type(message))
    assert error.code == code
    assert "acct_123" not in str(error)
