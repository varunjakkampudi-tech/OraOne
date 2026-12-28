"""Cache metrics, atomic counters, public config cache, owner alerts.

Covers the Redis/cache + notifications stream: measurable cache operations,
atomic ``increment_by`` (platform AI cap, email throttle), the short-TTL
public widget config cache with bounded staleness, in-app owner alerts with
per-admin dedupe, and the per-organization owner-email throttle.
"""

from __future__ import annotations

import threading
import time
import uuid
from types import SimpleNamespace

import pytest

from app.services import metrics, notifications, widget_service
from app.services.cache import InProcessCacheBackend, RedisCacheBackend
from app.services.usage_service import counters


# ── atomic increment_by + metrics ────────────────────────────────────────


def test_increment_by_adds_amount_and_rolls_back():
    backend = InProcessCacheBackend()
    assert backend.increment_by("tokens:day", 150, ttl_seconds=60) == 150
    assert backend.increment_by("tokens:day", 50, ttl_seconds=60) == 200
    assert backend.increment_by("tokens:day", -50, ttl_seconds=60) == 150
    assert backend.increment("calls:day", ttl_seconds=60) == 1


def test_increment_by_keeps_original_window_expiry():
    backend = InProcessCacheBackend()
    backend.increment_by("k", 1, ttl_seconds=0.3)
    time.sleep(0.1)
    backend.increment_by("k", 1, ttl_seconds=60)  # must not extend window
    time.sleep(0.3)
    assert backend.get("k") is None


def test_increment_by_is_exact_under_threads():
    backend = InProcessCacheBackend()

    def bump():
        for _ in range(200):
            backend.increment_by("counter", 3, ttl_seconds=60)

    threads = [threading.Thread(target=bump) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert backend.get("counter") == 8 * 200 * 3


def test_cache_operations_are_measured_by_namespace():
    metrics.reset()
    backend = InProcessCacheBackend()
    backend.namespace = "widget-config"
    assert backend.get("missing") is None
    backend.set("k", {"a": 1}, ttl_seconds=60)
    assert backend.get("k") == {"a": 1}
    backend.increment_by("n", 2, ttl_seconds=60)
    backend.delete("k")
    backend.delete("k")
    series = metrics.snapshot()["counters"]["cache_operations_total"]
    by_label = {
        (entry["labels"]["operation"], entry["labels"]["outcome"]): entry["value"]
        for entry in series
    }
    assert by_label[("get", "miss")] == 1
    assert by_label[("get", "hit")] == 1
    assert by_label[("set", "ok")] == 1
    assert by_label[("increment", "ok")] == 1
    assert by_label[("delete", "hit")] == 1
    assert by_label[("delete", "miss")] == 1
    assert all(entry["labels"]["namespace"] == "widget-config" for entry in series)
    metrics.reset()


class _FakeRedis:
    def __init__(self):
        self.store: dict[str, int] = {}
        self.expires: list[tuple[str, int]] = []

    def incrby(self, key, amount):
        self.store[key] = self.store.get(key, 0) + amount
        return self.store[key]

    def expire(self, key, seconds):
        self.expires.append((key, seconds))
        return True


def test_redis_increment_by_expires_only_on_creation():
    backend = RedisCacheBackend.__new__(RedisCacheBackend)
    backend._redis = _FakeRedis()
    backend._prefix = "oraone:test:"
    backend.namespace = "test"
    assert backend.increment_by("tokens", 100, ttl_seconds=3600) == 100
    assert backend.increment_by("tokens", 50, ttl_seconds=3600) == 150
    assert backend.increment_by("tokens", -50, ttl_seconds=3600) == 100
    # Only the creating increment set the expiry; rollback did not extend it.
    assert backend._redis.expires == [("oraone:test:tokens", 3600)]


# ── platform AI cap atomicity ────────────────────────────────────────────


def _platform_backend(monkeypatch) -> InProcessCacheBackend:
    from app.services import cache as cache_module

    backend = InProcessCacheBackend()
    monkeypatch.setattr(cache_module, "get_shared_cache", lambda _ns: backend)
    return backend


def test_platform_ai_cap_never_overshoots_under_concurrency(monkeypatch):
    _platform_backend(monkeypatch)
    monkeypatch.setenv("AI_PLATFORM_DAILY_CALLS", "100")
    monkeypatch.setenv("AI_PLATFORM_DAILY_TOKENS", "1000")
    results: list[bool] = []

    def reserve():
        results.append(
            counters.reserve_platform_ai_call(prompt_tokens=100, max_output_tokens=0)
        )

    threads = [threading.Thread(target=reserve) for _ in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(True) == 10  # exactly the token budget, never more


def test_platform_ai_cap_refusal_consumes_neither_budget(monkeypatch):
    backend = _platform_backend(monkeypatch)
    monkeypatch.setenv("AI_PLATFORM_DAILY_CALLS", "1")
    monkeypatch.setenv("AI_PLATFORM_DAILY_TOKENS", "1000")
    assert counters.reserve_platform_ai_call(prompt_tokens=100, max_output_tokens=0)
    assert not counters.reserve_platform_ai_call(prompt_tokens=100, max_output_tokens=0)
    token_keys = [k for k in backend._store if k.startswith("tokens:")]
    call_keys = [k for k in backend._store if k.startswith("calls:")]
    assert backend.get(token_keys[0]) == 100  # refused call rolled back
    assert backend.get(call_keys[0]) == 1


# ── owner email throttle ─────────────────────────────────────────────────


def test_owner_email_throttle_is_per_org_and_all_or_nothing(monkeypatch):
    from app.services import cache as cache_module

    backend = InProcessCacheBackend()
    monkeypatch.setattr(cache_module, "get_shared_cache", lambda _ns: backend)
    monkeypatch.setenv("OWNER_ALERT_EMAIL_LIMIT_PER_HOUR", "2")
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    # A reservation larger than the whole cap is refused and rolled back.
    assert not notifications._owner_email_throttle_allows(org_a, 3)
    assert notifications._owner_email_throttle_allows(org_a, 2)
    assert not notifications._owner_email_throttle_allows(org_a, 1)
    # Another organization has its own budget.
    assert notifications._owner_email_throttle_allows(org_b, 2)


def test_owner_email_throttle_fails_open_and_can_be_disabled(monkeypatch):
    from app.services import cache as cache_module

    def boom(_ns):
        raise ConnectionError("redis unreachable")

    monkeypatch.setattr(cache_module, "get_shared_cache", boom)
    monkeypatch.setenv("OWNER_ALERT_EMAIL_LIMIT_PER_HOUR", "1")
    assert notifications._owner_email_throttle_allows(uuid.uuid4(), 5)
    monkeypatch.setenv("OWNER_ALERT_EMAIL_LIMIT_PER_HOUR", "0")
    assert notifications._owner_email_throttle_allows(uuid.uuid4(), 500)


# ── in-app owner alerts ──────────────────────────────────────────────────


class _FakeNotifySession:
    """Minimal session: admin ids, existing notifications, adds, commits."""

    def __init__(self, admin_ids):
        self.admin_ids = list(admin_ids)
        self.added = []
        self.commits = 0
        self.flushes = 0

    async def execute(self, query):
        text = str(query)
        if "notifications" in text:
            rows = [(n.user_id,) for n in self.added]
        else:
            rows = [(uid,) for uid in self.admin_ids]
        return SimpleNamespace(all=lambda: rows)

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        self.flushes += 1

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        pass

    def begin_nested(self):
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def _savepoint():
            yield

        return _savepoint()


@pytest.mark.asyncio
async def test_in_app_alert_dedupes_per_admin_per_resource():
    org = uuid.uuid4()
    admins = [uuid.uuid4(), uuid.uuid4()]
    session = _FakeNotifySession(admins)
    kwargs = dict(
        type="lead_captured",
        title="New lead captured",
        resource_type="lead",
        resource_id=str(uuid.uuid4()),
    )
    assert await notifications.notify_org_admins_in_app(session, org, **kwargs) == 2
    # Retry / re-submit: nobody is notified twice for the same lead.
    assert await notifications.notify_org_admins_in_app(session, org, **kwargs) == 0
    assert len(session.added) == 2
    assert all(n.organization_id == org for n in session.added)


@pytest.mark.asyncio
async def test_lead_in_app_alert_works_without_mail_provider(monkeypatch):
    monkeypatch.setattr(
        notifications.email_service, "delivery_configured", lambda: False
    )
    org = uuid.uuid4()
    session = _FakeNotifySession([uuid.uuid4()])
    lead = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org,
        name="Ada",
        email="ada@example.com",
        phone=None,
        company=None,
        intent=None,
        message="Pricing?",
        source="widget",
        extra={},
    )
    counts = await notifications.notify_lead_captured(session, lead)
    assert counts["skipped"] == 1 and counts["sent"] == 0  # email honest no-op
    assert len(session.added) == 1  # but the in-app alert exists
    assert session.added[0].type == "lead_captured"
    assert "ada@example.com" not in (session.added[0].body or "")
    assert session.commits == 1
    # Repeat capture does not duplicate the in-app alert.
    await notifications.notify_lead_captured(session, lead)
    assert len(session.added) == 1


@pytest.mark.asyncio
async def test_escalation_in_app_alert_without_mail_provider(monkeypatch):
    from app.services import escalation_service

    monkeypatch.setattr(
        escalation_service.email_service, "delivery_configured", lambda: False
    )
    org = uuid.uuid4()
    admin = uuid.uuid4()
    row = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org,
        question="Do you ship to Goa?",
    )

    class _EscalationSession(_FakeNotifySession):
        async def execute(self, query):
            text = str(query)
            if "escalations" in text:
                return SimpleNamespace(
                    scalars=lambda: SimpleNamespace(all=lambda: [row])
                )
            return await super().execute(query)

        async def scalar(self, _query):
            return 1

    session = _EscalationSession([admin])
    counts = await escalation_service.deliver_due(session)
    assert counts["skipped"] == 1  # email stays pending, attempts unspent
    assert len(session.added) == 1
    assert session.added[0].type == "escalation_created"
    assert session.added[0].resource_id == str(row.id)
    # Next worker pass: deduped, no second in-app alert.
    await escalation_service.deliver_due(session)
    assert len(session.added) == 1


# ── public widget config cache ───────────────────────────────────────────


def _widget(public_key="wk_test", status="published"):
    return SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        public_key=public_key,
        name="Shop",
        status=status,
        widget_type="chat",
        position="bottom-right",
        auth_mode="public",
        theme={},
        settings={},
        knowledge_base_id=None,
    )


@pytest.fixture
def _config_cache(monkeypatch):
    backend = InProcessCacheBackend()
    backend.namespace = widget_service.PUBLIC_CONFIG_CACHE_NAMESPACE
    monkeypatch.setattr(widget_service, "get_shared_cache", lambda _ns: backend)
    monkeypatch.delenv("WIDGET_PUBLIC_CONFIG_CACHE_TTL_SECONDS", raising=False)
    return backend


@pytest.mark.asyncio
async def test_public_config_cached_per_widget_and_invalidated(
    monkeypatch, _config_cache
):
    widgets = {"wk_a": _widget("wk_a"), "wk_b": _widget("wk_b")}
    calls = []

    async def fake_get_widget(_session, public_key):
        calls.append(public_key)
        return widgets.get(public_key)

    async def fake_domains(_session, _widget_id):
        return ["shop.example.com"]

    monkeypatch.setattr(widget_service, "get_widget_by_key", fake_get_widget)
    monkeypatch.setattr(widget_service, "widget_domains", fake_domains)

    config_a, domains_a = await widget_service.cached_public_config(None, "wk_a")
    config_a2, _ = await widget_service.cached_public_config(None, "wk_a")
    config_b, _ = await widget_service.cached_public_config(None, "wk_b")
    assert calls == ["wk_a", "wk_b"]  # second wk_a read was a cache hit
    assert config_a == config_a2
    assert config_a["public_key"] == "wk_a"
    assert config_b["public_key"] == "wk_b"  # tenants never share an entry
    assert domains_a == ["shop.example.com"]

    widget_service.invalidate_public_config("wk_a")
    await widget_service.cached_public_config(None, "wk_a")
    assert calls == ["wk_a", "wk_b", "wk_a"]


@pytest.mark.asyncio
async def test_public_config_unpublished_never_cached(monkeypatch, _config_cache):
    calls = []

    async def fake_get_widget(_session, public_key):
        calls.append(public_key)
        return _widget(public_key, status="paused")

    monkeypatch.setattr(widget_service, "get_widget_by_key", fake_get_widget)
    assert await widget_service.cached_public_config(None, "wk_p") is None
    assert await widget_service.cached_public_config(None, "wk_p") is None
    assert calls == ["wk_p", "wk_p"]  # no negative caching


@pytest.mark.asyncio
async def test_public_config_cache_failure_fails_open_to_database(
    monkeypatch, _config_cache
):
    class _BrokenCache:
        def get(self, _key):
            raise ConnectionError("redis unreachable")

    monkeypatch.setattr(widget_service, "get_shared_cache", lambda _ns: _BrokenCache())

    async def fake_get_widget(_session, public_key):
        return _widget(public_key)

    async def fake_domains(_session, _widget_id):
        return []

    monkeypatch.setattr(widget_service, "get_widget_by_key", fake_get_widget)
    monkeypatch.setattr(widget_service, "widget_domains", fake_domains)
    resolved = await widget_service.cached_public_config(None, "wk_a")
    assert resolved is not None
    assert resolved[0]["public_key"] == "wk_a"


@pytest.mark.asyncio
async def test_public_config_cache_can_be_disabled(monkeypatch, _config_cache):
    monkeypatch.setenv("WIDGET_PUBLIC_CONFIG_CACHE_TTL_SECONDS", "0")
    calls = []

    async def fake_get_widget(_session, public_key):
        calls.append(public_key)
        return _widget(public_key)

    async def fake_domains(_session, _widget_id):
        return []

    monkeypatch.setattr(widget_service, "get_widget_by_key", fake_get_widget)
    monkeypatch.setattr(widget_service, "widget_domains", fake_domains)
    await widget_service.cached_public_config(None, "wk_a")
    await widget_service.cached_public_config(None, "wk_a")
    assert calls == ["wk_a", "wk_a"]
