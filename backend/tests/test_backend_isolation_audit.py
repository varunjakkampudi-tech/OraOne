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
