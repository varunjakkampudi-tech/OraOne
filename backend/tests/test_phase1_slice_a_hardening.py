"""Phase 1 Slice A regressions: fail-closed ENVIRONMENT, cache TTL,
hashed OTP/refresh tokens, and disabled-user revocation.

All fixtures are obviously fake (``test-only-not-a-secret`` style); this
repository is public.
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


# ── Canonical ENVIRONMENT ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "raw,development",
    [
        ("development", True),
        ("dev", True),
        ("local", True),
        ("test", True),
        (" Development ", True),
        ("production", False),
        ("prod", False),
        ("staging", False),
        ("", False),
        (None, False),
        ("not-a-real-environment", False),
    ],
)
def test_environment_classification_fails_closed(raw, development):
    from app.core.config import is_development_environment, is_production_environment

    assert is_development_environment(raw) is development
    assert is_production_environment(raw) is (not development)


def test_unset_environment_is_production_for_cors_cache_and_cookies(monkeypatch):
    from app.core import cookies
    from app.core.config import settings
    from app.core.cors import dashboard_origins
    from app.services import cache

    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert settings.is_production is True
    assert settings.is_development is False
    assert cookies._is_production() is True
    with pytest.raises(RuntimeError):
        dashboard_origins()
    cache._namespaced_singletons.pop("slice-a-unset-env", None)
    with pytest.raises(RuntimeError, match="Shared Redis cache is required"):
        cache.get_shared_cache("slice-a-unset-env")


def test_unknown_environment_is_production_for_cors(monkeypatch):
    from app.core.cors import dashboard_origins

    monkeypatch.setenv("ENVIRONMENT", "not-a-real-environment")
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    with pytest.raises(RuntimeError):
        dashboard_origins()


@pytest.mark.asyncio
async def test_unset_environment_readiness_requires_redis(monkeypatch):
    from app.api import health

    class _Conn:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def execute(self, _query):
            return None

    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr(
        health, "init_engine", lambda: SimpleNamespace(connect=lambda: _Conn())
    )
    with pytest.raises(HTTPException) as exc:
        await health.readiness()
    assert exc.value.status_code == 503
    assert exc.value.detail["checks"]["redis"] == "not_configured"


def test_startup_requires_mail_and_dedicated_encryption_key():
    from app.core.startup_checks import find_configuration_problems

    env = {
        "ENVIRONMENT": "production",
        "JWT_SECRET_KEY": "unit-test-jwt-value-unit-test-jwt-value",
        "OPENROUTER_API_KEY": "unit-test-openrouter-value",
    }
    problems = find_configuration_problems(env)
    assert any(p.startswith("RESEND_API_KEY") for p in problems)
    assert any(p.startswith("INTEGRATIONS_ENCRYPTION_KEY") for p in problems)

    # A Resend key satisfies mail; a malformed encryption key does not pass.
    env["RESEND_API_KEY"] = "unit-test-resend-value"
    env["INTEGRATIONS_ENCRYPTION_KEY"] = "not-a-fernet-key"
    problems = find_configuration_problems(env)
    assert not any(p.startswith("RESEND_API_KEY") for p in problems)
    assert any("Fernet" in p for p in problems)

    # Resend + published legal versions + a Fernet-shaped key passes.
    # SMTP alone no longer satisfies production sign-up delivery.
    env.update(
        RESEND_FROM="OraOne <auth@oraone.in>",
        LEGAL_TERMS_VERSION="2026-12-21",
        LEGAL_PRIVACY_VERSION="2026-12-21",
        LEGAL_MARKETING_VERSION="2026-12-21",
        INTEGRATIONS_ENCRYPTION_KEY="AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=",
    )
    assert find_configuration_problems(env) == []
    smtp_only = dict(env)
    del smtp_only["RESEND_API_KEY"]
    smtp_only.update(
        SMTP_HOST="smtp.unit-test.invalid",
        SMTP_USER="mailer@unit-test.invalid",
        SMTP_PASSWORD="unit-test-smtp-value",
    )
    assert any(
        p.startswith("RESEND_API_KEY") for p in find_configuration_problems(smtp_only)
    )

    # Placeholder/dummy values are refused in production (public repo:
    # example values must never boot a real deployment), while the same
    # values are fine in development because checks are not enforced there.
    from app.core.startup_checks import validate_startup_configuration

    placeholder_env = dict(
        env,
        JWT_SECRET_KEY="change-me-change-me-change-me-change-me",
        OPENROUTER_API_KEY="test-only-not-a-secret",
        RESEND_API_KEY="change-me",
        INTEGRATIONS_ENCRYPTION_KEY="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
    )
    problems = find_configuration_problems(placeholder_env)
    assert any("JWT_SECRET_KEY" in p and "placeholder" in p for p in problems)
    assert any("OPENROUTER_API_KEY" in p and "placeholder" in p for p in problems)
    assert any("RESEND_API_KEY" in p and "placeholder" in p for p in problems)
    assert any("INTEGRATIONS_ENCRYPTION_KEY" in p for p in problems)
    validate_startup_configuration(
        dict(placeholder_env, ENVIRONMENT="development")
    )  # dummy values never block dev/test


# ── In-process cache TTL ──────────────────────────────────────────────────


@pytest.fixture
def cache_clock(monkeypatch):
    """Fake monotonic clock for the cache TTL tests.

    Real sleeps made these tests depend on scheduler timing: a stall
    between two increments could expire the counter window early and
    fail the test on a loaded CI runner.
    """
    from app.services import cache as cache_module

    clock = [1000.0]
    monkeypatch.setattr(
        cache_module, "time", SimpleNamespace(monotonic=lambda: clock[0])
    )
    return clock


def test_inprocess_cache_honours_ttl(cache_clock):
    from app.services.cache import InProcessCacheBackend

    store = InProcessCacheBackend()
    store.set("short", "value", ttl_seconds=0.05)
    store.set("forever", "value")
    assert store.get("short") == "value"
    cache_clock[0] += 0.07
    assert store.get("short") is None
    assert "short" not in store._store  # expired entries are purged
    assert store.get("forever") == "value"
    assert store.consume("short") is None


def test_inprocess_cache_counter_window_does_not_extend(cache_clock):
    from app.services.cache import InProcessCacheBackend

    store = InProcessCacheBackend()
    assert store.increment("hits", ttl_seconds=0.3) == 1
    cache_clock[0] += 0.1
    assert store.increment("hits", ttl_seconds=0.3) == 2
    cache_clock[0] += 0.25
    # Original window expired; the counter restarts instead of extending.
    assert store.increment("hits", ttl_seconds=0.3) == 1


def test_inprocess_set_if_not_exists_respects_expiry(cache_clock):
    from app.services.cache import InProcessCacheBackend

    store = InProcessCacheBackend()
    assert store.set_if_not_exists("lock", "a", ttl_seconds=0.03) is True
    assert store.set_if_not_exists("lock", "b", ttl_seconds=0.03) is False
    cache_clock[0] += 0.05
    assert store.set_if_not_exists("lock", "b", ttl_seconds=0.03) is True
    assert store.get("lock") == "b"


# ── Hashed OTP and refresh tokens ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_otp_is_stored_only_as_keyed_digest(monkeypatch):
    from app.schemas.auth import EmailCodeRequest
    from app.services import auth_service, email_service
    from app.services.auth_service import (
        email_code as auth_email_code,
        email_change as auth_email_change,
        common as auth_common,
        sessions as auth_sessions,
    )
    from app.services.cache import InProcessCacheBackend

    monkeypatch.setattr(auth_service.settings, "environment", "development")
    codes = InProcessCacheBackend()
    guard = InProcessCacheBackend()
    monkeypatch.setattr(auth_email_code, "_cache", lambda: codes)
    monkeypatch.setattr(auth_email_change, "_cache", lambda: codes)
    monkeypatch.setattr(auth_common, "get_shared_cache", lambda namespace: guard)

    sent: dict[str, str] = {}
    monkeypatch.setattr(
        email_service,
        "send_login_otp",
        lambda to, *, code, expires_in="5 minutes": sent.update({to: code}) or True,
    )
    user = SimpleNamespace(
        auth_subject="sub-otp-hash", status=SimpleNamespace(value="active")
    )

    class _Users:
        def __init__(self, session):
            pass

        async def get_by_email(self, _email):
            return user

    monkeypatch.setattr(auth_email_code, "UserRepository", _Users)
    monkeypatch.setattr(auth_sessions, "UserRepository", _Users)
    monkeypatch.setattr(auth_email_change, "UserRepository", _Users)
    email = "otp-hash@example.com"
    await auth_service.request_email_code(None, EmailCodeRequest(email=email))

    stored = codes.get(auth_service._code_key(email))
    assert stored is not None
    assert stored["digest"] != sent[email]
    assert sent[email] not in str(stored)
    assert stored["digest"] == auth_service._hash_code(email, sent[email])
    # Not a plain hash of the low-entropy code either.
    assert hashlib.sha256(sent[email].encode()).hexdigest() not in str(stored)


def test_refresh_token_is_stored_only_as_digest(monkeypatch):
    from app.services import token_service
    from app.services.cache import InProcessCacheBackend

    store = InProcessCacheBackend()
    monkeypatch.setattr(token_service, "_cache", lambda: store)
    pair = token_service.issue_token_pair(user_id="user-hash", email="hash@example.com")
    raw = pair.refresh_token
    assert raw not in repr(store._store)
    assert token_service.hash_token(raw) in repr(store._store)

    rotated = token_service.rotate(raw)
    assert raw not in repr(store._store)
    assert rotated.refresh_token not in repr(store._store)
    # Reuse detection still works through digests.
    with pytest.raises(ValueError):
        token_service.rotate(raw)
    with pytest.raises(ValueError):
        token_service.rotate(rotated.refresh_token)


def test_share_invite_digest_is_sha256():
    from app.services.token_service import hash_token

    raw = "test-only-not-a-secret"
    assert hash_token(raw) == hashlib.sha256(raw.encode()).hexdigest()
    assert len(hash_token(raw)) == 64  # fits the String(64) columns


# ── Disabled-user revocation ──────────────────────────────────────────────


def _user(status_value: str):
    return SimpleNamespace(
        auth_subject="sub-disabled",
        email="disabled@example.com",
        full_name="Disabled Tester",
        status=SimpleNamespace(value=status_value),
        role=SimpleNamespace(value="user"),
        is_email_verified=True,
        last_login_at=None,
    )


@pytest.mark.asyncio
async def test_disabled_user_refresh_is_denied_and_family_revoked(monkeypatch):
    from app.schemas.auth import RefreshTokenRequest
    from app.services import auth_service, token_service
    from app.services.auth_service import (
        email_code as auth_email_code,
        sessions as auth_sessions,
        email_change as auth_email_change,
    )
    from app.services.cache import InProcessCacheBackend

    store = InProcessCacheBackend()
    monkeypatch.setattr(token_service, "_cache", lambda: store)
    pair = token_service.issue_token_pair(
        user_id="sub-disabled", email="disabled@example.com"
    )

    class _Users:
        def __init__(self, session):
            pass

        async def get_by_auth_subject(self, _subject):
            return _user("suspended")

    monkeypatch.setattr(auth_email_code, "UserRepository", _Users)
    monkeypatch.setattr(auth_sessions, "UserRepository", _Users)
    monkeypatch.setattr(auth_email_change, "UserRepository", _Users)
    with pytest.raises(HTTPException) as exc:
        await auth_service.refresh_tokens(
            RefreshTokenRequest(refresh_token=pair.refresh_token),
            session=SimpleNamespace(),
        )
    assert exc.value.status_code == 403
    # The whole family is gone: even direct rotation now fails.
    with pytest.raises(ValueError):
        token_service.rotate(pair.refresh_token)


@pytest.mark.asyncio
async def test_disabled_user_verify_email_code_is_denied(monkeypatch):
    from app.schemas.auth import VerifyLoginOtpRequest
    from app.services import auth_service
    from app.services.auth_service import (
        email_code as auth_email_code,
        email_change as auth_email_change,
        common as auth_common,
        sessions as auth_sessions,
    )
    from app.services.cache import InProcessCacheBackend

    monkeypatch.setattr(auth_service.settings, "environment", "development")
    codes = InProcessCacheBackend()
    guard = InProcessCacheBackend()
    monkeypatch.setattr(auth_email_code, "_cache", lambda: codes)
    monkeypatch.setattr(auth_email_change, "_cache", lambda: codes)
    monkeypatch.setattr(auth_common, "get_shared_cache", lambda namespace: guard)
    email = "disabled@example.com"
    codes.set(
        auth_service._code_key(email),
        {"digest": auth_service._hash_code(email, "123456"), "name": None},
        ttl_seconds=600,
    )

    class _Users:
        def __init__(self, session):
            pass

        async def get_by_email(self, _email):
            return _user("deleted")

    monkeypatch.setattr(auth_email_code, "UserRepository", _Users)
    monkeypatch.setattr(auth_sessions, "UserRepository", _Users)
    monkeypatch.setattr(auth_email_change, "UserRepository", _Users)
    revoked: list[str] = []
    monkeypatch.setattr(auth_email_code, "logout_all", revoked.append)
    monkeypatch.setattr(auth_email_change, "logout_all", revoked.append)
    monkeypatch.setattr(auth_sessions, "logout_all", revoked.append)
    with pytest.raises(HTTPException) as exc:
        await auth_service.verify_email_code(
            SimpleNamespace(commit=_noop),
            VerifyLoginOtpRequest(email=email, code="123456"),
        )
    assert exc.value.status_code == 403
    assert revoked == ["sub-disabled"]


async def _noop():
    return None


@pytest.mark.asyncio
async def test_disabled_user_current_organization_is_denied(monkeypatch):
    import uuid

    from app.middleware import org_context

    user = _user("suspended")
    user.id = uuid.uuid4()
    member = SimpleNamespace(role=SimpleNamespace(value="owner"))
    org = SimpleNamespace(id=uuid.uuid4())

    async def _resolve(session, subject):
        return user, member, org

    monkeypatch.setattr(org_context, "_resolve_org_from_db", _resolve)
    request = SimpleNamespace(state=SimpleNamespace())

    class _StampableSession:
        info: dict = {}

        async def execute(self, _stmt):
            return SimpleNamespace()

    with pytest.raises(HTTPException) as exc:
        await org_context.get_current_organization(
            request, claims={"sub": "sub-disabled"}, session=_StampableSession()
        )
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_disabled_platform_admin_is_denied():
    import uuid

    from app.api.super_admin import deps
    from app.database.models.user import UserRole, UserStatus

    admin = SimpleNamespace(
        id=uuid.uuid4(),
        auth_subject="sub-admin",
        email="admin@example.com",
        full_name="Admin Tester",
        role=UserRole.super_admin,
        status=UserStatus.suspended,
    )

    class _Session:
        info: dict = {}

        async def execute(self, _stmt):
            # Accept RLS set_config stamps.
            return SimpleNamespace()

        async def scalar(self, _query):
            return admin

    with pytest.raises(HTTPException) as exc:
        await deps.get_platform_admin(claims={"sub": "sub-admin"}, session=_Session())
    assert exc.value.status_code == 403
