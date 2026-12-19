"""Integrations expansion: new provider status and fail-closed OAuth.

No network access. OAuth authorize URLs are built locally and token exchanges
are never reached.
"""

import asyncio
import uuid
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException, Response

from app.api.integrations import routes
from app.connectors import registry
from app.database.models.integration import IntegrationStatus
from app.services import cache, oauth_service

OAUTH_PROVIDERS = ["google_calendar", "google_sheets", "slack", "hubspot", "notion"]
PLANNED_PROVIDERS = ["zapier", "make", "generic_webhook", "salesforce"]

_ALL_OAUTH_ENV = [
    f"{prefix}_{suffix}"
    for prefix in (
        "GOOGLE",
        "GOOGLE_CALENDAR",
        "GOOGLE_SHEETS",
        "SLACK",
        "HUBSPOT",
        "NOTION",
    )
    for suffix in ("CLIENT_ID", "CLIENT_SECRET")
]
FAKE_CLIENT_ID = "fake-client-id-for-tests"
FAKE_CLIENT_SECRET = "fake-client-secret-for-tests"


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-integrations-secret-32-bytes!!!")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("FRONTEND_URL", "http://frontend.test")
    for name in _ALL_OAUTH_ENV:
        monkeypatch.delenv(name, raising=False)
    cache._namespaced_singletons.clear()


def _configure(monkeypatch, provider: str) -> None:
    prefix = oauth_service._OAUTH_PROVIDERS[provider]["env_prefix"]
    monkeypatch.setenv(f"{prefix}_CLIENT_ID", FAKE_CLIENT_ID)
    monkeypatch.setenv(f"{prefix}_CLIENT_SECRET", FAKE_CLIENT_SECRET)


def _pctx():
    return SimpleNamespace(
        org=SimpleNamespace(organization_id=uuid.uuid4(), user_id=uuid.uuid4()),
        project_id=uuid.uuid4(),
    )


def _connect(provider: str, *, mock: bool = False):
    payload = SimpleNamespace(provider=provider, code=None, config=None, mock=mock)
    return asyncio.run(
        routes.connect_integration(payload, Response(), pctx=_pctx(), session=None)
    )


# ── catalog status ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("provider", OAUTH_PROVIDERS)
def test_oauth_provider_needs_setup_without_credentials(provider):
    spec = registry.get_spec(provider)
    assert spec is not None and spec.available is True
    status = registry.provider_setup_status(
        spec, connected=False, oauth_configured=oauth_service.is_configured(provider)
    )
    assert status == registry.SETUP_REQUIRES_ACCOUNT_SETUP


@pytest.mark.parametrize("provider", OAUTH_PROVIDERS)
def test_oauth_provider_is_not_connected_once_credentials_exist(provider, monkeypatch):
    _configure(monkeypatch, provider)
    spec = registry.get_spec(provider)
    status = registry.provider_setup_status(
        spec, connected=False, oauth_configured=oauth_service.is_configured(provider)
    )
    assert status == registry.SETUP_NOT_CONNECTED


@pytest.mark.parametrize("provider", PLANNED_PROVIDERS)
def test_planned_provider_stays_planned_even_with_credentials(provider, monkeypatch):
    for name in ("GOOGLE_CALENDAR", "SLACK", "HUBSPOT", "NOTION"):
        monkeypatch.setenv(f"{name}_CLIENT_ID", FAKE_CLIENT_ID)
        monkeypatch.setenv(f"{name}_CLIENT_SECRET", FAKE_CLIENT_SECRET)
    spec = registry.get_spec(provider)
    assert spec is not None and spec.available is False
    assert (
        registry.provider_setup_status(spec, connected=False, oauth_configured=True)
        == registry.SETUP_PLANNED
    )


def test_sync_is_planned_for_every_new_provider():
    for provider in OAUTH_PROVIDERS + ["zapier", "make", "generic_webhook"]:
        spec = registry.get_spec(provider)
        assert spec is not None
        if provider != "google_drive":
            assert spec.sync_available is False, provider


def test_no_provider_is_reported_connected_without_a_live_row(monkeypatch):
    for provider in OAUTH_PROVIDERS:
        _configure(monkeypatch, provider)
    for spec in registry.list_specs():
        status = registry.provider_setup_status(
            spec,
            connected=False,
            oauth_configured=oauth_service.is_configured(spec.provider),
        )
        assert status != registry.SETUP_CONNECTED, spec.provider


def test_catalog_item_lists_setting_names_only(monkeypatch):
    _configure(monkeypatch, "google_calendar")
    names = oauth_service.required_settings("google_calendar")
    assert names == ["GOOGLE_CALENDAR_CLIENT_ID", "GOOGLE_CALENDAR_CLIENT_SECRET"]
    item = routes._catalog_item(registry.get_spec("google_calendar"))
    assert item.required_settings == names
    assert FAKE_CLIENT_ID not in str(item.model_dump())
    assert FAKE_CLIENT_SECRET not in str(item.model_dump())


# ── connect: fail closed without credentials ────────────────────────────────


@pytest.mark.parametrize("provider", OAUTH_PROVIDERS)
def test_connect_without_credentials_returns_503_and_connects_nothing(provider):
    with pytest.raises(HTTPException) as exc:
        _connect(provider)
    assert exc.value.status_code == 503
    detail = exc.value.detail.lower()
    assert "not configured yet" in detail
    assert "nothing has been connected" in detail
    prefix = oauth_service._OAUTH_PROVIDERS[provider]["env_prefix"]
    assert f"{prefix}_CLIENT_ID" in exc.value.detail
    assert f"{prefix}_CLIENT_SECRET" in exc.value.detail


@pytest.mark.parametrize("provider", OAUTH_PROVIDERS)
def test_mock_connection_is_still_refused_for_new_providers(provider):
    with pytest.raises(HTTPException) as exc:
        _connect(provider, mock=True)
    assert exc.value.status_code == 503


@pytest.mark.parametrize("provider", PLANNED_PROVIDERS)
def test_planned_providers_cannot_be_connected(provider):
    with pytest.raises(HTTPException) as exc:
        _connect(provider)
    assert exc.value.status_code == 409


@pytest.mark.parametrize(
    "provider, expected_scope",
    [
        ("google_calendar", "https://www.googleapis.com/auth/calendar.events"),
        ("google_sheets", "https://www.googleapis.com/auth/spreadsheets"),
        ("slack", "chat:write"),
    ],
)
def test_configured_oauth_provider_returns_authorize_url_only(
    provider, expected_scope, monkeypatch
):
    _configure(monkeypatch, provider)
    result = _connect(provider)
    assert result.integration is None
    assert result.authorize_url is not None
    query = parse_qs(urlsplit(result.authorize_url).query)
    assert query["client_id"] == [FAKE_CLIENT_ID]
    assert query["scope"] == [expected_scope]
    assert query["redirect_uri"] == [
        "http://localhost:3000/api/integrations/oauth/callback"
    ]


def test_notion_authorize_url_asks_for_user_owner_and_no_scope(monkeypatch):
    _configure(monkeypatch, "notion")
    query = parse_qs(urlsplit(_connect("notion").authorize_url).query)
    assert query["owner"] == ["user"]
    assert "scope" not in query


def test_generic_callback_path_is_registered_alongside_google():
    paths = {getattr(route, "path", None) for route in routes.router.routes}
    assert "/api/integrations/oauth/callback" in paths
    assert "/api/integrations/google/callback" in paths


# ── no fake connection: sync stays planned ───────────────────────────────────


class _OneRowSession:
    def __init__(self, row):
        self._row = row

    async def scalar(self, *_args, **_kwargs):
        return self._row

    def add(self, _obj):
        raise AssertionError("no sync job may be created for a planned sync")


@pytest.mark.parametrize("provider", OAUTH_PROVIDERS)
def test_sync_on_a_live_planned_provider_is_refused(provider):
    row = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        provider=provider,
        status=IntegrationStatus.connected,
    )
    ctx = SimpleNamespace(organization_id=row.organization_id, user_id=uuid.uuid4())
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            routes.trigger_sync(
                row.id,
                background_tasks=SimpleNamespace(add_task=lambda *a, **k: None),
                ctx=ctx,
                session=_OneRowSession(row),
            )
        )
    assert exc.value.status_code == 409
    assert "planned" in exc.value.detail.lower()
