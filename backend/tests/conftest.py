"""Shared test isolation for process-wide middleware stores.

The rate-limit and idempotency middleware read a process-wide shared
cache (Redis in CI). Without isolation, counters and replay records
leak between tests: every test client shares the ``testclient`` /
``127.0.0.1`` rate-limit bucket, so whether a later test is throttled
with 429 depends on how many requests earlier tests made inside the
same fixed minute window — that is, on suite speed and where the
window boundary falls. The same applies to fixed idempotency keys,
whose replay records live for 24 hours.

Give each test a fresh in-process store for both middleware. Tests
that exercise these stores directly monkeypatch ``_cache`` themselves
and override this fixture; behaviour inside one test is unchanged.
"""

from __future__ import annotations

import pytest

# A few suites do ``import conftest`` to reach the real usage-service
# functions preserved by ``backend/conftest.py``. This file shadows
# that module name for test imports, so re-export the same references
# (captured here, before any fixture stubbing runs).
from app.services import usage_service as _usage_service  # noqa: E402

REAL_RESERVE_METERED = _usage_service.reserve_metered
REAL_SETTLE_METERED = _usage_service.settle_metered
REAL_RESERVE_COUNTER = _usage_service.reserve_counter


@pytest.fixture(autouse=True)
def _isolated_middleware_stores(monkeypatch):
    from app.middleware import idempotency, rate_limit
    from app.services.cache import InProcessCacheBackend

    rate_store = InProcessCacheBackend()
    idempotency_store = InProcessCacheBackend()
    monkeypatch.setattr(rate_limit, "_cache", lambda: rate_store)
    monkeypatch.setattr(idempotency, "_cache", lambda: idempotency_store)


@pytest.fixture(autouse=True)
def _isolated_notification_and_widget_config_caches():
    """Fresh owner-email throttle + public widget config stores per test.

    Both live in process-wide shared-cache singletons (Redis in CI): without
    isolation, one test's throttle reservations could suppress a later
    test's alert email for the same fixture organization, and a cached
    loader config could outlive the widget row a later test recreates.
    """
    from app.services import cache as cache_module
    from app.services.cache import InProcessCacheBackend

    for namespace in ("notify-throttle", "widget-config"):
        backend = InProcessCacheBackend()
        backend.namespace = namespace
        cache_module._namespaced_singletons[namespace] = backend
    yield
    for namespace in ("notify-throttle", "widget-config"):
        cache_module._namespaced_singletons.pop(namespace, None)
