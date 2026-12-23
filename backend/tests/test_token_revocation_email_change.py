"""Refresh-token index races, access-token revocation, email-change privacy.

All without a database or the network: token/code/guard stores are
in-process caches, the user repository and mail sender are fakes.
"""

from __future__ import annotations

import threading
import time
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.middleware.jwt_auth import verify_access_token
from app.services import auth_service, email_service, token_service
from app.services.auth_service import (
    common as auth_common,
    email_change as auth_email_change,
)
from app.services.cache import InProcessCacheBackend

SUBJECT = "sub-token-tests"
CURRENT_EMAIL = "current@example.com"


@pytest.fixture
def stores(monkeypatch):
    codes = InProcessCacheBackend()
    guard = InProcessCacheBackend()
    tokens = InProcessCacheBackend()
    monkeypatch.setattr(auth_email_change, "_cache", lambda: codes)
    monkeypatch.setattr(auth_common, "get_shared_cache", lambda namespace: guard)
    monkeypatch.setattr(token_service, "_cache", lambda: tokens)
    monkeypatch.setattr(auth_service.settings, "environment", "development")
    return SimpleNamespace(codes=codes, guard=guard, tokens=tokens)


# ── family / user index consistency under concurrency ─────────────────────


class _SlowIndexCache(InProcessCacheBackend):
    """Widens read-modify-write windows on the index keys."""

    def get(self, key):
        if key.startswith(("userfam:", "family:")):
            time.sleep(0.02)
        return super().get(key)


def test_concurrent_logins_all_reach_the_user_index(monkeypatch):
    store = _SlowIndexCache()
    monkeypatch.setattr(token_service, "_cache", lambda: store)
    pairs: list = []
    errors: list = []

    def login():
        try:
            pairs.append(
                token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
            )
        except Exception as exc:  # noqa: BLE001 - collected and asserted below
            errors.append(exc)

    threads = [threading.Thread(target=login) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert len({pair.family_id for pair in pairs}) == 8
    # No login was overwritten in the index: every session is listed...
    assert len(token_service.list_sessions(SUBJECT)) == 8
    # ...and logout-everywhere reaches every one of them.
    token_service.revoke_all_for_user(SUBJECT)
    assert token_service.list_sessions(SUBJECT) == []
    for pair in pairs:
        with pytest.raises(ValueError):
            token_service.rotate(pair.refresh_token)


def test_concurrent_rotation_single_winner_then_replay_revokes(stores):
    pair = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    results: list = []
    barrier = threading.Barrier(2)

    def rotate():
        barrier.wait()
        try:
            results.append(("ok", token_service.rotate(pair.refresh_token)))
        except ValueError:
            results.append(("rejected", None))

    threads = [threading.Thread(target=rotate) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    winners = [pair for status, pair in results if status == "ok"]
    assert len(winners) == 1

    # Sequential replay of an already-rotated token is reuse and kills
    # the whole family, successor included.
    fresh = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    rotated = token_service.rotate(fresh.refresh_token)
    with pytest.raises(ValueError):
        token_service.rotate(fresh.refresh_token)
    with pytest.raises(ValueError):
        token_service.rotate(rotated.refresh_token)
    with pytest.raises(HTTPException) as exc:
        verify_access_token(rotated.access_token)
    assert exc.value.status_code == 401


def test_rotation_racing_session_list_keeps_session(stores):
    pair = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    current = pair
    for _ in range(20):
        listed: list = []
        thread = threading.Thread(
            target=lambda: listed.append(token_service.list_sessions(SUBJECT))
        )
        thread.start()
        current = token_service.rotate(current.refresh_token)
        thread.join()
        assert len(listed[0]) == 1
    assert len(token_service.list_sessions(SUBJECT)) == 1
    token_service.rotate(current.refresh_token)


def test_logout_with_rotated_out_token_ends_session(stores):
    pair = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    rotated = token_service.rotate(pair.refresh_token)
    # Logout presents the pre-rotation token (a concurrent refresh won the
    # race); the session must still end, access token included.
    token_service.revoke(pair.refresh_token)
    with pytest.raises(ValueError):
        token_service.rotate(rotated.refresh_token)
    with pytest.raises(HTTPException) as exc:
        verify_access_token(rotated.access_token)
    assert exc.value.status_code == 401
    assert token_service.list_sessions(SUBJECT) == []


def test_issue_into_revoked_family_is_refused(stores):
    pair = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    token_service.revoke(pair.refresh_token)
    with pytest.raises(ValueError):
        token_service._issue(
            user_id=SUBJECT,
            email=CURRENT_EMAIL,
            name=None,
            family_id=pair.family_id,
        )


# ── access-token revocation ───────────────────────────────────────────────


def test_access_token_revoked_on_logout_and_logout_all(stores):
    first = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    second = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    assert verify_access_token(first.access_token)["sub"] == SUBJECT

    # Revoking one session kills only that session's access token.
    assert token_service.revoke_session(SUBJECT, first.family_id) is True
    with pytest.raises(HTTPException) as exc:
        verify_access_token(first.access_token)
    assert exc.value.status_code == 401
    assert verify_access_token(second.access_token)["sub"] == SUBJECT

    token_service.revoke_all_for_user(SUBJECT)
    with pytest.raises(HTTPException) as exc:
        verify_access_token(second.access_token)
    assert exc.value.status_code == 401

    # A fresh login after the revocation is accepted again.
    third = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    assert verify_access_token(third.access_token)["sub"] == SUBJECT


def test_revocation_marker_outlives_token_and_leeway(stores):
    pair = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)
    token_service.revoke_all_for_user(SUBJECT)
    key = token_service._user_access_cutoff_key(SUBJECT)
    _value, expires_at = stores.tokens._store[key]
    remaining = expires_at - time.monotonic()
    # The marker must cover the full window in which a token issued just
    # before revocation could still verify: access TTL + leeway.
    assert (
        remaining > settings.jwt_access_ttl_minutes * 60 + settings.jwt_leeway_seconds
    )
    assert remaining <= token_service._access_revocation_ttl_seconds()
    assert pair.family_id  # the family marker is written alongside
    assert (
        stores.tokens.get(token_service._family_access_cutoff_key(pair.family_id))
        is not None
    )


def test_legacy_claims_without_family_are_cut_off(stores):
    token_service.revoke_all_for_user(SUBJECT)
    now = time.time()
    # Tokens minted before the fam/issued_at claims fall back to iat.
    assert token_service.is_access_token_revoked({"sub": SUBJECT, "iat": int(now) - 10})
    assert not token_service.is_access_token_revoked(
        {"sub": SUBJECT, "iat": int(now) + 10}
    )
    # Missing subject or issue time fails closed.
    assert token_service.is_access_token_revoked({"iat": int(now)})
    assert token_service.is_access_token_revoked({"sub": SUBJECT})


def test_revocation_store_failure_fails_closed(stores, monkeypatch):
    pair = token_service.issue_token_pair(user_id=SUBJECT, email=CURRENT_EMAIL)

    def broken_cache():
        raise RuntimeError("store unavailable")

    monkeypatch.setattr(token_service, "_cache", broken_cache)
    with pytest.raises(HTTPException) as exc:
        verify_access_token(pair.access_token)
    assert exc.value.status_code == 503


# ── email-change enumeration ──────────────────────────────────────────────


def _user(email, subject):
    return SimpleNamespace(
        id=uuid.uuid4(),
        auth_subject=subject,
        email=email,
        full_name="Session Tester",
        status=SimpleNamespace(value="active"),
        is_email_verified=True,
    )


@pytest.fixture
def email_change_env(stores, monkeypatch):
    by_subject = {SUBJECT: _user(CURRENT_EMAIL, SUBJECT)}
    by_email = {CURRENT_EMAIL: by_subject[SUBJECT]}

    class _Users:
        def __init__(self, session):
            pass

        async def get_by_auth_subject(self, subject):
            return by_subject.get(subject)

        async def get_by_email(self, email):
            return by_email.get(email.strip().lower())

    sent: dict[str, str] = {}

    def fake_send(to: str, *, code: str, expires_in: str = "5 minutes") -> bool:
        sent[to] = code
        return True

    monkeypatch.setattr(auth_email_change, "UserRepository", _Users)
    monkeypatch.setattr(email_service, "send_email_change_otp", fake_send)
    return SimpleNamespace(by_subject=by_subject, by_email=by_email, sent=sent)


class _FakeSession:
    async def commit(self):
        pass

    async def rollback(self):
        pass


@pytest.mark.asyncio
async def test_email_change_taken_and_free_addresses_look_the_same(
    stores, email_change_env
):
    session = _FakeSession()
    other = _user("taken@example.com", "sub-other")
    email_change_env.by_email["taken@example.com"] = other

    # Taken address: same outward result as a free one — request succeeds,
    # a pending record is stored, and an email is sent (equal work, so
    # timing does not separate the two cases either).
    await auth_service.request_email_change(
        session, auth_subject=SUBJECT, new_email="taken@example.com"
    )
    assert "taken@example.com" in email_change_env.sent
    pending = stores.codes.get(auth_service._email_change_key(SUBJECT))
    assert pending["new_email"] == "taken@example.com"

    # The emailed code never verifies, and the refusal is the generic one.
    with pytest.raises(HTTPException) as exc:
        await auth_service.verify_email_change(
            session,
            auth_subject=SUBJECT,
            code=email_change_env.sent["taken@example.com"],
        )
    assert exc.value.status_code == 400
    assert exc.value.detail == "Incorrect or expired code."
    assert email_change_env.by_subject[SUBJECT].email == CURRENT_EMAIL

    # Free address: identical request behaviour, and its code does verify.
    stores.guard.clear()
    await auth_service.request_email_change(
        session, auth_subject=SUBJECT, new_email="free@example.com"
    )
    assert "free@example.com" in email_change_env.sent
    result = await auth_service.verify_email_change(
        session,
        auth_subject=SUBJECT,
        code=email_change_env.sent["free@example.com"],
    )
    assert result == "free@example.com"


@pytest.mark.asyncio
async def test_email_change_delivery_failure_is_the_same_for_taken(
    stores, email_change_env, monkeypatch
):
    monkeypatch.setattr(
        email_service,
        "send_email_change_otp",
        lambda to, *, code, expires_in="5 minutes": False,
    )
    other = _user("taken@example.com", "sub-other")
    email_change_env.by_email["taken@example.com"] = other
    # A mail outage is reported the same way for taken and free addresses.
    for address in ("taken@example.com", "free@example.com"):
        stores.guard.clear()
        with pytest.raises(auth_service.EmailDeliveryError):
            await auth_service.request_email_change(
                _FakeSession(), auth_subject=SUBJECT, new_email=address
            )
        assert stores.codes.get(auth_service._email_change_key(SUBJECT)) is None
