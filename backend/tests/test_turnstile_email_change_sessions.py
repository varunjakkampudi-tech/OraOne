"""Turnstile captcha, email change, session list/revoke, AI cap defaults.

All without a database or the network: Turnstile siteverify is a mock
transport, the OTP/token stores are in-process caches, the user repository
and mail sender are fakes, and routes run on a minimal app with dependency
overrides. The real Postgres-backed flows are covered by the DB suites.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.services import auth_service, email_service, token_service, turnstile
from app.services.auth_service import (
    email_code as auth_email_code,
    email_change as auth_email_change,
    common as auth_common,
    sessions as auth_sessions,
)
from app.services.cache import InProcessCacheBackend

SUBJECT = "sub-email-change"
CURRENT_EMAIL = "current@example.com"
NEW_EMAIL = "new@example.com"


# ── fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def clean_captcha_env(monkeypatch):
    monkeypatch.delenv("TURNSTILE_SITE_KEY", raising=False)
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.setattr(turnstile, "_TRANSPORT", None)
    # The guard store refuses the in-process cache in production-like envs.
    monkeypatch.setattr(auth_service.settings, "environment", "development")


@pytest.fixture
def stores(monkeypatch):
    """In-process OTP, guard and refresh-token stores."""
    codes = InProcessCacheBackend()
    guard = InProcessCacheBackend()
    tokens = InProcessCacheBackend()
    monkeypatch.setattr(auth_email_code, "_cache", lambda: codes)
    monkeypatch.setattr(auth_email_change, "_cache", lambda: codes)
    monkeypatch.setattr(auth_common, "get_shared_cache", lambda namespace: guard)
    monkeypatch.setattr(token_service, "_cache", lambda: tokens)
    return SimpleNamespace(codes=codes, guard=guard, tokens=tokens)


def _user(email=CURRENT_EMAIL, subject=SUBJECT):
    return SimpleNamespace(
        id=uuid.uuid4(),
        auth_subject=subject,
        email=email,
        full_name="Session Tester",
        status=SimpleNamespace(value="active"),
        is_email_verified=True,
        last_login_at=None,
    )


@pytest.fixture
def users(monkeypatch):
    """Fake user repository keyed by subject and email."""
    by_subject = {SUBJECT: _user()}
    by_email = {CURRENT_EMAIL: by_subject[SUBJECT]}

    class _Users:
        def __init__(self, session):
            pass

        async def get_by_auth_subject(self, subject):
            return by_subject.get(subject)

        async def get_by_email(self, email):
            return by_email.get(email.strip().lower())

    monkeypatch.setattr(auth_email_code, "UserRepository", _Users)
    monkeypatch.setattr(auth_sessions, "UserRepository", _Users)
    monkeypatch.setattr(auth_email_change, "UserRepository", _Users)
    return SimpleNamespace(by_subject=by_subject, by_email=by_email)


@pytest.fixture
def sent_change_codes(monkeypatch):
    sent: dict[str, str] = {}

    def fake_send(to: str, *, code: str, expires_in: str = "5 minutes") -> bool:
        sent[to] = code
        return True

    monkeypatch.setattr(email_service, "send_email_change_otp", fake_send)
    return sent


class _FakeSession:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.info: dict = {}

    async def execute(self, _stmt):
        # Accept RLS set_config stamps.
        return None

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _mock_siteverify(monkeypatch, handler):
    monkeypatch.setattr(turnstile, "_TRANSPORT", httpx.MockTransport(handler))


def _enable_turnstile(monkeypatch):
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "site-key-test")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret-key-test")


# ── Turnstile service ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_turnstile_absent_keys_is_noop():
    assert turnstile.captcha_config() == {"enabled": False, "site_key": None}
    await turnstile.verify_turnstile(None)
    await turnstile.verify_turnstile("anything")


@pytest.mark.asyncio
async def test_turnstile_secret_without_site_key_still_fails_closed(monkeypatch):
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret-key-test")
    # Widget cannot render without a site key, so config stays disabled...
    assert turnstile.captcha_config() == {"enabled": False, "site_key": None}
    # ...but a configured secret is never silently ignored.
    with pytest.raises(HTTPException) as exc:
        await turnstile.verify_turnstile(None)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_turnstile_valid_token_passes_and_posts_secret(monkeypatch):
    _enable_turnstile(monkeypatch)
    assert turnstile.captcha_config() == {
        "enabled": True,
        "site_key": "site-key-test",
    }
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["form"] = parse_qs(request.content.decode())
        return httpx.Response(200, json={"success": True})

    _mock_siteverify(monkeypatch, handler)
    await turnstile.verify_turnstile("token-abc")
    assert seen["url"] == turnstile.SITEVERIFY_URL
    assert seen["form"] == {"secret": ["secret-key-test"], "response": ["token-abc"]}


@pytest.mark.asyncio
async def test_turnstile_invalid_token_rejected(monkeypatch):
    _enable_turnstile(monkeypatch)
    _mock_siteverify(
        monkeypatch,
        lambda request: httpx.Response(
            200, json={"success": False, "error-codes": ["invalid-input-response"]}
        ),
    )
    with pytest.raises(HTTPException) as exc:
        await turnstile.verify_turnstile("token-bad")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_turnstile_unreachable_fails_closed(monkeypatch):
    _enable_turnstile(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    _mock_siteverify(monkeypatch, handler)
    with pytest.raises(HTTPException) as exc:
        await turnstile.verify_turnstile("token-abc")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_turnstile_http_error_fails_closed(monkeypatch):
    _enable_turnstile(monkeypatch)
    _mock_siteverify(monkeypatch, lambda request: httpx.Response(500, text="oops"))
    with pytest.raises(HTTPException) as exc:
        await turnstile.verify_turnstile("token-abc")
    assert exc.value.status_code == 403


# ── route wiring (minimal app) ────────────────────────────────────────────


def _app(*, subject=SUBJECT, session=None):
    from app.api.auth.routes import router as auth_router
    from app.database.session import get_db
    from app.middleware.jwt_auth import get_current_user_claims

    app = FastAPI()
    app.include_router(auth_router)
    fake_session = session if session is not None else _FakeSession()

    async def fake_get_db():
        yield fake_session

    app.dependency_overrides[get_db] = fake_get_db
    app.dependency_overrides[get_current_user_claims] = lambda: {"sub": subject}
    return app


def test_captcha_config_route(monkeypatch):
    client = TestClient(_app())
    assert client.get("/api/auth/captcha-config").json() == {
        "enabled": False,
        "site_key": None,
    }
    _enable_turnstile(monkeypatch)
    body = client.get("/api/auth/captcha-config").json()
    assert body == {"enabled": True, "site_key": "site-key-test"}
    assert "secret" not in str(body)


def test_email_code_request_turnstile_gate(monkeypatch):
    calls = []

    async def fake_request(session, payload):
        calls.append(payload.email)

    monkeypatch.setattr(auth_service, "request_email_code", fake_request)
    client = TestClient(_app())

    # No keys: no token needed, behaviour unchanged.
    resp = client.post("/api/auth/email-code/request", json={"email": NEW_EMAIL})
    assert resp.status_code == 200, resp.text
    assert calls == [NEW_EMAIL]

    _enable_turnstile(monkeypatch)
    _mock_siteverify(
        monkeypatch,
        lambda request: httpx.Response(200, json={"success": False}),
    )
    resp = client.post("/api/auth/email-code/request", json={"email": NEW_EMAIL})
    assert resp.status_code == 400, resp.text  # missing token
    resp = client.post(
        "/api/auth/email-code/request",
        json={"email": NEW_EMAIL, "turnstile_token": "bad"},
    )
    assert resp.status_code == 403, resp.text  # invalid token
    assert calls == [NEW_EMAIL]  # service never reached

    _mock_siteverify(
        monkeypatch,
        lambda request: httpx.Response(200, json={"success": True}),
    )
    resp = client.post(
        "/api/auth/email-code/request",
        json={"email": NEW_EMAIL, "turnstile_token": "good"},
    )
    assert resp.status_code == 200, resp.text
    assert calls == [NEW_EMAIL, NEW_EMAIL]


def test_contact_turnstile_gate(monkeypatch):
    from fastapi import APIRouter

    from app.api.contact.routes import register_contact_routes
    from app.services import notifications

    monkeypatch.setattr(
        notifications, "notify_contact_submission", lambda **kwargs: None
    )

    class _ContactSession(_FakeSession):
        def add(self, row):
            row.id = uuid.uuid4()

    session = _ContactSession()

    async def fake_get_db():
        yield session

    api = APIRouter(prefix="/api")
    register_contact_routes(api, fake_get_db)
    app = FastAPI()
    app.include_router(api)
    client = TestClient(app)
    payload = {"name": "Tester", "email": NEW_EMAIL, "message": "Hello"}

    resp = client.post("/api/contact", json=payload)
    assert resp.status_code == 200, resp.text

    _enable_turnstile(monkeypatch)
    resp = client.post("/api/contact", json=payload)
    assert resp.status_code == 400, resp.text

    _mock_siteverify(
        monkeypatch,
        lambda request: httpx.Response(200, json={"success": True}),
    )
    resp = client.post("/api/contact", json={**payload, "turnstile_token": "good"})
    assert resp.status_code == 200, resp.text


# ── email change ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_email_change_happy_path_revokes_all_sessions(
    stores, users, sent_change_codes, monkeypatch
):
    from app.services import audit as audit_module

    events = []
    monkeypatch.setattr(
        audit_module, "audit", lambda action, **kwargs: events.append((action, kwargs))
    )
    pair = token_service.issue_token_pair(
        user_id=SUBJECT, email=CURRENT_EMAIL, user_agent="TestBrowser/1.0"
    )
    session = _FakeSession()

    await auth_service.request_email_change(
        session, auth_subject=SUBJECT, new_email=NEW_EMAIL
    )
    assert NEW_EMAIL in sent_change_codes
    # Only a keyed digest is stored, never the code itself.
    pending = stores.codes.get(auth_service._email_change_key(SUBJECT))
    assert pending["new_email"] == NEW_EMAIL
    assert sent_change_codes[NEW_EMAIL] not in str(pending["digest"])

    result = await auth_service.verify_email_change(
        session, auth_subject=SUBJECT, code=sent_change_codes[NEW_EMAIL]
    )
    assert result == NEW_EMAIL
    user = users.by_subject[SUBJECT]
    assert user.email == NEW_EMAIL and user.is_email_verified is True
    assert session.commits == 1
    # Every session revoked, including the one that made the change.
    with pytest.raises(ValueError):
        token_service.rotate(pair.refresh_token)
    assert token_service.list_sessions(SUBJECT) == []
    # Audit event recorded without either address.
    assert events and events[0][0] == "email_change"
    assert CURRENT_EMAIL not in str(events) and NEW_EMAIL not in str(events)


@pytest.mark.asyncio
async def test_email_change_same_and_taken_addresses_refused(
    stores, users, sent_change_codes
):
    session = _FakeSession()
    with pytest.raises(HTTPException) as exc:
        await auth_service.request_email_change(
            session, auth_subject=SUBJECT, new_email=CURRENT_EMAIL
        )
    assert exc.value.status_code == 400
    assert "already your" in exc.value.detail

    other = _user(email="taken@example.com", subject="sub-other")
    users.by_email["taken@example.com"] = other
    # Cooldown from the first request would mask this; clear it to isolate
    # the taken-address refusal.
    stores.guard.clear()
    # Silently refused: the request succeeds exactly as it would for a
    # usable address (same pending record, same email send), so the
    # response cannot be used to check which addresses have accounts.
    await auth_service.request_email_change(
        session, auth_subject=SUBJECT, new_email="taken@example.com"
    )
    assert "taken@example.com" in sent_change_codes
    pending = stores.codes.get(auth_service._email_change_key(SUBJECT))
    assert pending["new_email"] == "taken@example.com"
    # But the emailed code is not the stored one, so it can never verify,
    # and the refusal reads exactly like a wrong code.
    with pytest.raises(HTTPException) as exc:
        await auth_service.verify_email_change(
            session, auth_subject=SUBJECT, code=sent_change_codes["taken@example.com"]
        )
    assert exc.value.status_code == 400
    assert exc.value.detail == "Incorrect or expired code."
    assert users.by_subject[SUBJECT].email == CURRENT_EMAIL


@pytest.mark.asyncio
async def test_email_change_cooldown_and_attempt_lockout(
    stores, users, sent_change_codes
):
    session = _FakeSession()
    await auth_service.request_email_change(
        session, auth_subject=SUBJECT, new_email=NEW_EMAIL
    )
    with pytest.raises(HTTPException) as exc:
        await auth_service.request_email_change(
            session, auth_subject=SUBJECT, new_email=NEW_EMAIL
        )
    assert exc.value.status_code == 429

    code = sent_change_codes[NEW_EMAIL]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(auth_service.MAX_CODE_ATTEMPTS):
        with pytest.raises(HTTPException) as exc:
            await auth_service.verify_email_change(
                session, auth_subject=SUBJECT, code=wrong
            )
        assert exc.value.status_code == 400
    # Pending code invalidated: even the right code no longer works.
    with pytest.raises(HTTPException) as exc:
        await auth_service.verify_email_change(session, auth_subject=SUBJECT, code=code)
    assert exc.value.status_code in (400, 429)
    assert users.by_subject[SUBJECT].email == CURRENT_EMAIL


@pytest.mark.asyncio
async def test_email_change_delivery_failure_clears_pending(stores, users, monkeypatch):
    monkeypatch.setattr(
        email_service,
        "send_email_change_otp",
        lambda to, *, code, expires_in="5 minutes": False,
    )
    with pytest.raises(auth_service.EmailDeliveryError):
        await auth_service.request_email_change(
            _FakeSession(), auth_subject=SUBJECT, new_email=NEW_EMAIL
        )
    assert stores.codes.get(auth_service._email_change_key(SUBJECT)) is None


def test_email_change_routes(stores, users, sent_change_codes, monkeypatch):
    pair = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    client = TestClient(_app())

    _enable_turnstile(monkeypatch)
    resp = client.post("/api/auth/email-change/request", json={"new_email": NEW_EMAIL})
    assert resp.status_code == 400, resp.text  # captcha token required
    monkeypatch.delenv("TURNSTILE_SITE_KEY")
    monkeypatch.delenv("TURNSTILE_SECRET_KEY")

    resp = client.post("/api/auth/email-change/request", json={"new_email": NEW_EMAIL})
    assert resp.status_code == 200, resp.text
    resp = client.post(
        "/api/auth/email-change/verify",
        json={"code": sent_change_codes[NEW_EMAIL]},
    )
    assert resp.status_code == 200, resp.text
    assert "sign in again" in resp.json()["message"]
    # Cookies cleared because every session was revoked.
    cookies = resp.headers.get_list("set-cookie")
    assert any(c.startswith("oraone_access_token=") for c in cookies)
    assert any(c.startswith("oraone_refresh_token=") for c in cookies)
    with pytest.raises(ValueError):
        token_service.rotate(pair.refresh_token)


# ── sessions ──────────────────────────────────────────────────────────────


def test_sessions_list_and_revoke_routes(stores):
    first = token_service.issue_token_pair(
        user_id=SUBJECT, email=CURRENT_EMAIL, user_agent="BrowserOne/1.0"
    )
    second = token_service.issue_token_pair(
        user_id=SUBJECT, email=CURRENT_EMAIL, user_agent="BrowserTwo/2.0"
    )
    other_user = token_service.issue_token_pair(
        user_id="sub-other", email="other@example.com"
    )
    client = TestClient(_app())
    cookie = {"Cookie": f"oraone_refresh_token={second.refresh_token}"}

    resp = client.get("/api/auth/sessions", headers=cookie)
    assert resp.status_code == 200, resp.text
    sessions = resp.json()
    assert len(sessions) == 2
    by_id = {s["id"]: s for s in sessions}
    assert set(by_id) == {first.family_id, second.family_id}
    assert by_id[second.family_id]["current"] is True
    assert by_id[first.family_id]["current"] is False
    assert by_id[first.family_id]["user_agent"] == "BrowserOne/1.0"
    assert by_id[first.family_id]["created_at"] is not None
    assert by_id[first.family_id]["last_seen_at"] is not None
    # No token material in the payload.
    assert first.refresh_token not in resp.text
    assert second.refresh_token not in resp.text

    # Another user's session id is indistinguishable from unknown.
    resp = client.delete(f"/api/auth/sessions/{other_user.family_id}", headers=cookie)
    assert resp.status_code == 404, resp.text
    resp = client.delete(f"/api/auth/sessions/{uuid.uuid4()}", headers=cookie)
    assert resp.status_code == 404, resp.text

    # Revoke the other session; the current one keeps working.
    resp = client.delete(f"/api/auth/sessions/{first.family_id}", headers=cookie)
    assert resp.status_code == 200, resp.text
    with pytest.raises(ValueError):
        token_service.rotate(first.refresh_token)
    rotated = token_service.rotate(second.refresh_token, user_agent="BrowserTwo/2.0")
    assert rotated.family_id == second.family_id

    # Revoking the current session clears the cookies.
    cookie = {"Cookie": f"oraone_refresh_token={rotated.refresh_token}"}
    resp = client.delete(f"/api/auth/sessions/{second.family_id}", headers=cookie)
    assert resp.status_code == 200, resp.text
    cookies = resp.headers.get_list("set-cookie")
    assert any(c.startswith("oraone_access_token=") for c in cookies)
    assert any(c.startswith("oraone_refresh_token=") for c in cookies)
    with pytest.raises(ValueError):
        token_service.rotate(rotated.refresh_token)
    assert client.get("/api/auth/sessions", headers=cookie).json() == []


def test_sessions_without_metadata_and_after_logout(stores):
    pair = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    # Simulate a pre-metadata session.
    stores.tokens.delete(token_service._family_meta_key(pair.family_id))
    sessions = token_service.list_sessions(SUBJECT)
    assert len(sessions) == 1
    assert sessions[0]["created_at"] is None
    assert sessions[0]["user_agent"] is None
    assert sessions[0]["current"] is False

    # Logout removes the session from the list; logout-all still works.
    token_service.revoke(pair.refresh_token)
    assert token_service.list_sessions(SUBJECT) == []
    again = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    token_service.revoke_all_for_user(SUBJECT)
    assert token_service.list_sessions(SUBJECT) == []
    with pytest.raises(ValueError):
        token_service.rotate(again.refresh_token)


def test_sessions_store_unavailable_is_honest_503(monkeypatch):
    def broken_cache():
        raise RuntimeError("redis unavailable")

    monkeypatch.setattr(token_service, "_cache", broken_cache)
    with pytest.raises(HTTPException) as exc:
        auth_service.list_sessions(SUBJECT, None)
    assert exc.value.status_code == 503
    with pytest.raises(HTTPException) as exc:
        auth_service.revoke_session(SUBJECT, str(uuid.uuid4()), None)
    assert exc.value.status_code == 503


# ── AI caps audit ─────────────────────────────────────────────────────────


def test_ai_cap_defaults_and_env_tuning(monkeypatch):
    from app.services import usage_service

    for key in (
        "AI_DAILY_MESSAGE_CAP",
        "AI_MONTHLY_TOKEN_CAP",
        "AI_DAILY_TOKEN_CAP",
        "AI_DAILY_USD_CAP",
        "AI_MONTHLY_USD_CAP",
    ):
        monkeypatch.delenv(key, raising=False)

    messages = usage_service.METERED_METRICS["ai_messages"]
    tokens = usage_service.METERED_METRICS["ai_tokens"]
    daily_tokens = usage_service.METERED_METRICS["ai_tokens_daily"]
    daily_usd = usage_service.METERED_METRICS["ai_cost_micro_usd_daily"]
    monthly_usd = usage_service.METERED_METRICS["ai_cost_micro_usd"]

    # Code defaults: 100/day, 250k/month, $1/day, $5/month.
    assert usage_service._metered_limit({}, messages) == 100
    assert usage_service._metered_limit({}, tokens) == 250_000
    assert usage_service._metered_limit({}, daily_usd) == 1_000_000
    assert usage_service._metered_limit({}, monthly_usd) == 5_000_000
    # Daily token default never exceeds the monthly allowance.
    assert (
        usage_service._metered_limit({"ai_tokens_per_month": 250_000}, daily_tokens)
        == 250_000
    )

    # Env tuning applies to defaults; explicit plan limits still win.
    monkeypatch.setenv("AI_DAILY_MESSAGE_CAP", "7")
    monkeypatch.setenv("AI_MONTHLY_TOKEN_CAP", "9000")
    monkeypatch.setenv("AI_DAILY_USD_CAP", "2.5")
    monkeypatch.setenv("AI_MONTHLY_USD_CAP", "0")
    assert usage_service._metered_limit({}, messages) == 7
    assert usage_service._metered_limit({"ai_messages_per_day": 100}, messages) == 100
    assert usage_service._metered_limit({}, tokens) == 9000
    assert usage_service._metered_limit({}, daily_usd) == 2_500_000
    assert usage_service._metered_limit({}, monthly_usd) == 0  # explicit zero blocks

    # Junk or negative env values fall back to the code default, never
    # to unlimited.
    monkeypatch.setenv("AI_DAILY_MESSAGE_CAP", "junk")
    monkeypatch.setenv("AI_DAILY_USD_CAP", "-5")
    monkeypatch.setenv("AI_MONTHLY_TOKEN_CAP", "-1")
    assert usage_service._metered_limit({}, messages) == 100
    assert usage_service._metered_limit({}, daily_usd) == 1_000_000
    assert usage_service._metered_limit({}, tokens) == 250_000


def test_free_plan_and_registry_caps():
    from app.core.config_registry import BY_NAME
    from app.core.model_catalogue import SAFE_DEFAULT_MODEL
    from app.services.billing_service import PLAN_CATALOGUE

    free = next(p for p in PLAN_CATALOGUE if p["code"].value == "free")
    assert free["limits"]["ai_messages_per_day"] == 100
    assert free["limits"]["ai_tokens_per_month"] == 250_000
    assert SAFE_DEFAULT_MODEL == "google/gemini-2.5-flash"

    assert BY_NAME["TURNSTILE_SECRET_KEY"].kind == "secret"
    assert BY_NAME["TURNSTILE_SECRET_KEY"].console_managed is False
    assert BY_NAME["TURNSTILE_SITE_KEY"].kind == "plain"
    for key in (
        "AI_DAILY_USD_CAP",
        "AI_MONTHLY_USD_CAP",
        "AI_DAILY_MESSAGE_CAP",
        "AI_MONTHLY_TOKEN_CAP",
        "AI_DAILY_TOKEN_CAP",
    ):
        assert key in BY_NAME
