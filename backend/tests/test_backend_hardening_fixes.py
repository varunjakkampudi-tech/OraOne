"""Regression tests for the backend hardening batch.

Seat quota (active + pending invites), metering period rollover/clamping,
OTP consume digest re-check, honest /me, error-leakage fixes, org-scoped
repository overrides, dead webhook dispatch removal, and DB pool sizing.
All tests run without Postgres/Redis using fakes at the service seams.
"""

from __future__ import annotations

import sys
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

import conftest
from app.database.models.organization_invitation import InvitationStatus
from app.database.models.organization_member import MemberRole, MemberStatus
from app.services import team_service
from app.services.usage_service import ai_reservations, metering, reservations

ORG = uuid.uuid4()


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── fakes ────────────────────────────────────────────────────────────────────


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
        self.scalar_values = list(scalars or [])
        self.statements: list = []
        self.scalar_statements: list = []
        self.added: list = []
        self.deleted: list = []
        self.commits = 0
        self.info: dict = {}

    async def execute(self, stmt):
        self.statements.append(stmt)
        return self.results.pop(0) if self.results else _Result()

    async def scalar(self, stmt):
        self.scalar_statements.append(stmt)
        return self.scalar_values.pop(0) if self.scalar_values else None

    async def scalars(self, stmt):  # pragma: no cover - shape only
        raise AssertionError("use scalar() in these tests")

    def add(self, obj) -> None:
        self.added.append(obj)

    async def delete(self, obj) -> None:
        self.deleted.append(obj)

    async def flush(self) -> None:
        pass

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        pass

    async def get(self, _model, _id):
        return SimpleNamespace(id=ORG, name="Acme")


def _params(stmt) -> dict:
    return stmt.compile(dialect=postgresql.dialect()).params


def _patch_plan(monkeypatch, limits: dict, module=metering) -> None:
    async def _plan_for(_session, _org_id):
        return SimpleNamespace(limits=limits)

    monkeypatch.setattr(module, "_plan_for", _plan_for)


# ── 1) seat quota ────────────────────────────────────────────────────────────


async def test_enforce_seat_quota_counts_pending_invites(monkeypatch) -> None:
    _patch_plan(monkeypatch, {"users": 2})
    # scalars: org lock, active members, pending invites -> 1 + 1 = full.
    session = FakeSession(scalars=[ORG, 1, 1])
    with pytest.raises(HTTPException) as exc:
        await metering.enforce_seat_quota(session, ORG)
    assert exc.value.status_code == 402
    lock_sql = str(session.scalar_statements[0].compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in lock_sql


async def test_enforce_seat_quota_allows_when_seat_free(monkeypatch) -> None:
    _patch_plan(monkeypatch, {"users": 2})
    await metering.enforce_seat_quota(FakeSession(scalars=[ORG, 1, 0]), ORG)


async def test_check_quota_users_used_includes_pending(monkeypatch) -> None:
    async def _plan_for(_session, _org_id):
        return SimpleNamespace(limits={"users": 2})

    monkeypatch.setattr(metering, "_plan_for", _plan_for)
    result = await metering.check_quota(FakeSession(scalars=[1, 1]), ORG, "users")
    assert result["used"] == 2
    assert result["allowed"] is False


class _FakeTeamRepo:
    member = None
    pending = None

    def __init__(self, _session, _org_id) -> None:
        pass

    async def find_member_by_email(self, _email):
        return type(self).member

    async def find_pending_invitation_by_email(self, _email):
        return type(self).pending


def _invite(**over):
    base = dict(
        id=uuid.uuid4(),
        organization_id=ORG,
        email="new@example.com",
        role=MemberRole.viewer,
        status=InvitationStatus.pending,
        expires_at=_now() + timedelta(days=7),
        invited_by_user_id=uuid.uuid4(),
        token="digest",
        accepted_at=None,
        accepted_user_id=None,
    )
    base.update(over)
    return SimpleNamespace(**base)


async def test_create_invitation_refused_when_seats_full(monkeypatch) -> None:
    _FakeTeamRepo.member = None
    _FakeTeamRepo.pending = None
    monkeypatch.setattr(team_service, "TeamRepository", _FakeTeamRepo)

    async def _full(_session, _org_id, **_kw):
        raise HTTPException(status_code=402, detail="Plan limit reached")

    monkeypatch.setattr(team_service.usage_metering, "enforce_seat_quota", _full)
    session = FakeSession()
    with pytest.raises(HTTPException) as exc:
        await team_service.create_invitation(
            session,
            organization_id=ORG,
            invited_by_user_id=uuid.uuid4(),
            email="new@example.com",
            role="member",
        )
    assert exc.value.status_code == 402
    assert session.added == []


async def test_create_invitation_refresh_of_valid_invite_not_recharged(
    monkeypatch,
) -> None:
    invite = _invite()
    _FakeTeamRepo.member = None
    _FakeTeamRepo.pending = invite
    monkeypatch.setattr(team_service, "TeamRepository", _FakeTeamRepo)
    calls: list = []

    async def _enforce(*args, **kwargs):
        calls.append((args, kwargs))

    monkeypatch.setattr(team_service.usage_metering, "enforce_seat_quota", _enforce)
    refreshed, raw = await team_service.create_invitation(
        FakeSession(),
        organization_id=ORG,
        invited_by_user_id=uuid.uuid4(),
        email="new@example.com",
        role="admin",
    )
    assert refreshed is invite
    assert raw and invite.token != "digest"  # fresh link minted
    assert calls == []  # already holds its seat


async def test_create_invitation_expired_invite_rechecked(monkeypatch) -> None:
    invite = _invite(expires_at=_now() - timedelta(days=1))
    _FakeTeamRepo.member = None
    _FakeTeamRepo.pending = invite
    monkeypatch.setattr(team_service, "TeamRepository", _FakeTeamRepo)
    calls: list = []

    async def _enforce(_session, _org_id, **kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(team_service.usage_metering, "enforce_seat_quota", _enforce)
    await team_service.create_invitation(
        FakeSession(),
        organization_id=ORG,
        invited_by_user_id=uuid.uuid4(),
        email="new@example.com",
        role="member",
    )
    assert calls == [{"exclude_invitation_id": invite.id}]


class _FakeMemberRepo:
    existing = None
    ensured = None

    def __init__(self, _session) -> None:
        pass

    async def find(self, *, organization_id, user_id):
        return type(self).existing

    async def ensure_membership(self, **kwargs):
        member = type(self).existing or SimpleNamespace(
            role=kwargs["role"],
            status=MemberStatus.active,
            deleted_at=None,
            joined_at=None,
        )
        type(self).ensured = member
        return member


def _patch_accept(monkeypatch, invite, *, enforce=None) -> None:
    async def _by_token(_session, _token):
        return invite

    monkeypatch.setattr(
        team_service.TeamRepository, "get_invitation_by_token", staticmethod(_by_token)
    )
    monkeypatch.setattr(team_service, "OrganizationMemberRepository", _FakeMemberRepo)
    if enforce is not None:
        monkeypatch.setattr(team_service.usage_metering, "enforce_seat_quota", enforce)


async def test_accept_invitation_refuses_active_member_role_overwrite(
    monkeypatch,
) -> None:
    invite = _invite(role=MemberRole.viewer)
    existing = SimpleNamespace(
        role=MemberRole.admin, status=MemberStatus.active, deleted_at=None
    )
    _FakeMemberRepo.existing = existing
    _FakeMemberRepo.ensured = None
    calls: list = []

    async def _enforce(*args, **kwargs):
        calls.append(kwargs)

    _patch_accept(monkeypatch, invite, enforce=_enforce)
    user = SimpleNamespace(id=uuid.uuid4(), email="new@example.com")
    with pytest.raises(HTTPException) as exc:
        await team_service.accept_invitation(FakeSession(), token="raw", user=user)
    assert exc.value.status_code == 409
    assert existing.role is MemberRole.admin  # untouched
    assert _FakeMemberRepo.ensured is None
    assert invite.status is InvitationStatus.pending
    assert calls == []


async def test_accept_invitation_rechecks_seat_quota(monkeypatch) -> None:
    invite = _invite()
    _FakeMemberRepo.existing = None
    _FakeMemberRepo.ensured = None
    calls: list = []

    async def _full(_session, _org_id, **kwargs):
        calls.append(kwargs)
        raise HTTPException(status_code=402, detail="Plan limit reached")

    _patch_accept(monkeypatch, invite, enforce=_full)
    user = SimpleNamespace(id=uuid.uuid4(), email="new@example.com")
    with pytest.raises(HTTPException) as exc:
        await team_service.accept_invitation(FakeSession(), token="raw", user=user)
    assert exc.value.status_code == 402
    assert calls == [{"exclude_invitation_id": invite.id}]
    assert _FakeMemberRepo.ensured is None
    assert invite.status is InvitationStatus.pending


async def test_accept_invitation_removed_member_rejoins(monkeypatch) -> None:
    invite = _invite(role=MemberRole.member)
    existing = SimpleNamespace(
        role=MemberRole.viewer,
        status=MemberStatus.removed,
        deleted_at=_now(),
        joined_at=_now(),
    )
    _FakeMemberRepo.existing = existing

    async def _ok(_session, _org_id, **_kwargs):
        return None

    _patch_accept(monkeypatch, invite, enforce=_ok)
    user = SimpleNamespace(id=uuid.uuid4(), email="new@example.com")
    org, role = await team_service.accept_invitation(
        FakeSession(), token="raw", user=user
    )
    assert role is MemberRole.member
    assert existing.status is MemberStatus.active
    assert existing.deleted_at is None
    assert invite.status is InvitationStatus.accepted
    assert org.name == "Acme"


# ── 2) metering period rollover / clamp / unknown metric ────────────────────


async def test_unknown_metric_raises_in_enforce_reserve_and_settle() -> None:
    with pytest.raises(ValueError, match="Unknown quota metric"):
        await metering.enforce_quota(FakeSession(), ORG, "usr_typo")
    with pytest.raises(ValueError, match="Unknown metered metric"):
        await conftest.REAL_RESERVE_METERED(FakeSession(), ORG, "ai_message_typo", 1)
    with pytest.raises(ValueError, match="Unknown metered metric"):
        await conftest.REAL_SETTLE_METERED(
            FakeSession(), ORG, "ai_message_typo", reserved=1, actual=0
        )


async def test_record_usage_clamps_at_zero_and_uses_stored_period() -> None:
    session = FakeSession(results=[_Result(scalar=0)])
    total = await metering.record_usage(
        session, ORG, "ai_messages", -5, period="2020-01-01"
    )
    assert total == 0
    params = _params(session.statements[0])
    assert params["period"] == "2020-01-01"  # stored bucket, not today
    assert params["value"] == 0  # insert value clamped
    sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "greatest" in sql.lower()  # update clamped too


async def test_record_usage_rejects_wrong_granularity_period() -> None:
    with pytest.raises(ValueError, match="granularity"):
        await metering.record_usage(
            FakeSession(), ORG, "ai_tokens", 1, period="2020-01-01"
        )


async def test_reserve_metered_lands_in_supplied_period(monkeypatch) -> None:
    _patch_plan(monkeypatch, {"ai_tokens_per_month": 100}, module=reservations)
    session = FakeSession(results=[_Result(first=(10,))])
    ok = await conftest.REAL_RESERVE_METERED(
        session, ORG, "ai_tokens", 10, period="2020-01"
    )
    assert ok is True
    assert _params(session.statements[0])["period"] == "2020-01"


async def test_settle_metered_settles_into_stored_period(monkeypatch) -> None:
    seen: list = []

    async def _record(_session, _org, metric, amount=1, *, period=None):
        seen.append((metric, amount, period))
        return 0

    monkeypatch.setattr(reservations, "record_usage", _record)
    await conftest.REAL_SETTLE_METERED(
        FakeSession(),
        ORG,
        "ai_messages",
        reserved=10,
        actual=4,
        period="2020-01-01",
    )
    assert seen == [("ai_messages", -6, "2020-01-01")]


async def test_ai_reservation_periods_captured_and_settled(monkeypatch) -> None:
    reserved_periods: dict = {}
    settled_periods: dict = {}

    async def _reserve(_session, _org, metric, amount, *, period=None):
        reserved_periods[metric] = period
        return True

    async def _reserve_tokens(_session, _org, amount, *, periods=None):
        reserved_periods.update(periods or {})
        return True

    async def _settle(_session, _org, metric, reserved, actual, *, period=None):
        settled_periods[metric] = period

    async def _settle_tokens(_session, _org, reserved, actual, *, periods=None):
        settled_periods.update(periods or {})

    monkeypatch.setattr(ai_reservations, "reserve_metered", _reserve)
    monkeypatch.setattr(ai_reservations, "reserve_ai_tokens", _reserve_tokens)
    monkeypatch.setattr(ai_reservations, "settle_metered", _settle)
    monkeypatch.setattr(ai_reservations, "settle_ai_tokens", _settle_tokens)

    reservation = await ai_reservations.reserve_ai_call(
        FakeSession(),
        ORG,
        model="google/gemini-2.5-flash",
        prompt_tokens=10,
        max_output_tokens=10,
    )
    assert reservation is not None
    assert set(reservation.periods) == {
        "ai_messages",
        "ai_tokens_daily",
        "ai_tokens",
        "ai_cost_micro_usd_daily",
        "ai_cost_micro_usd",
    }
    # Every reservation was pinned to the stored bucket.
    assert reserved_periods == reservation.periods
    assert len(reservation.periods["ai_messages"]) == len("2026-12-21")
    assert len(reservation.periods["ai_tokens"]) == len("2026-12")

    # Simulate rollover: settlement must still use the stored buckets.
    await ai_reservations.refund_ai_call(FakeSession(), reservation)
    assert settled_periods == reservation.periods


# ── 3) OTP consume digest re-check ───────────────────────────────────────────


async def test_login_code_superseded_before_consume_is_refused(monkeypatch) -> None:
    from app.core.config import settings
    from app.schemas.auth import VerifyLoginOtpRequest
    from app.services import auth_service
    from app.services.auth_service import email_code as auth_email_code

    monkeypatch.setattr(settings, "jwt_secret_key", "x" * 64)
    email = f"superseded-{uuid.uuid4().hex[:8]}@example.com"
    auth_service._cache().set(
        auth_service._code_key(email),
        {"digest": auth_service._hash_code(email, "246810"), "name": "Race"},
        ttl_seconds=300,
    )

    class _ExistingUsers:
        def __init__(self, session):
            pass

        async def get_by_email(self, _email):
            return SimpleNamespace(
                auth_subject="sub-race",
                email=email,
                status=SimpleNamespace(value="active"),
            )

    monkeypatch.setattr(auth_email_code, "UserRepository", _ExistingUsers)
    # A newer code was requested between compare and consume: the atomic
    # take returns the new record, whose digest does not match.
    newer = {"digest": auth_service._hash_code(email, "135790"), "name": "Race"}
    monkeypatch.setattr(auth_service._cache(), "consume", lambda key: newer)
    with pytest.raises(HTTPException) as exc:
        await auth_service.verify_email_code(
            None, VerifyLoginOtpRequest(email=email, code="246810")
        )
    assert exc.value.status_code == 400


async def test_email_change_code_superseded_before_consume_is_refused(
    monkeypatch,
) -> None:
    from app.core.config import settings
    from app.services import auth_service
    from app.services.auth_service import email_change

    monkeypatch.setattr(settings, "jwt_secret_key", "x" * 64)
    subject = f"sub-{uuid.uuid4().hex[:8]}"
    user = SimpleNamespace(
        id=uuid.uuid4(),
        auth_subject=subject,
        email="old@example.com",
        status=SimpleNamespace(value="active"),
    )

    class _Users:
        def __init__(self, session):
            pass

        async def get_by_auth_subject(self, _subject):
            return user

        async def get_by_email(self, _email):
            return None

    monkeypatch.setattr(email_change, "UserRepository", _Users)
    auth_service._cache().set(
        email_change._email_change_key(subject),
        {
            "digest": auth_service._hash_email_change_code(
                subject, "new@example.com", "246810"
            ),
            "new_email": "new@example.com",
        },
        ttl_seconds=300,
    )
    newer = {
        "digest": auth_service._hash_email_change_code(
            subject, "other@example.com", "135790"
        ),
        "new_email": "other@example.com",
    }
    monkeypatch.setattr(auth_service._cache(), "consume", lambda key: newer)
    with pytest.raises(HTTPException) as exc:
        await email_change.verify_email_change(
            FakeSession(), auth_subject=subject, code="246810"
        )
    assert exc.value.status_code == 400
    assert user.email == "old@example.com"  # unchanged


# ── 4) /api/auth/me honesty ──────────────────────────────────────────────────


async def test_me_without_profile_is_404_not_fabricated(monkeypatch) -> None:
    from app.api.auth import routes

    async def _no_profile(_session, _user_id):
        return None

    monkeypatch.setattr(routes.user_service, "get_user_profile", _no_profile)
    with pytest.raises(HTTPException) as exc:
        await routes.me(
            claims={"sub": "sub-1", "email": "a@example.com", "name": "Ada"},
            session=FakeSession(),
        )
    assert exc.value.status_code == 404


# ── 5) error leakage ─────────────────────────────────────────────────────────


async def test_stripe_webhook_signature_error_is_generic(monkeypatch) -> None:
    from app.api.billing import routes

    monkeypatch.setattr(routes.billing_service, "stripe_enabled", lambda: True)
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test")

    class _Webhook:
        @staticmethod
        def construct_event(payload, sig, secret):
            raise ValueError("signature mismatch: expected v1=deadbeef internal")

    monkeypatch.setitem(sys.modules, "stripe", SimpleNamespace(Webhook=_Webhook))

    class _Request:
        headers = {"stripe-signature": "t=1,v1=bad"}

        async def body(self):
            return b"{}"

    with pytest.raises(HTTPException) as exc:
        await routes.stripe_webhook(request=_Request(), session=FakeSession())
    assert exc.value.status_code == 400
    assert exc.value.detail == "Invalid webhook."
    assert "deadbeef" not in str(exc.value.detail)


async def test_identity_value_error_is_generic(monkeypatch) -> None:
    from app.api.auth import routes

    class _BrokenIdentity:
        def __init__(self, session):
            pass

        async def upsert_identity(self, **kwargs):
            raise ValueError("duplicate key users_email_key a@example.com")

    monkeypatch.setattr(routes, "IdentityService", _BrokenIdentity)
    with pytest.raises(HTTPException) as exc:
        await routes.identity(
            claims={"sub": "sub-1", "email": "a@example.com"},
            session=FakeSession(),
        )
    assert exc.value.status_code == 409
    assert "users_email_key" not in str(exc.value.detail)
    assert "a@example.com" not in str(exc.value.detail)


async def test_identity_disabled_account_is_403(monkeypatch) -> None:
    from app.api.auth import routes
    from app.services.identity_service import IdentityAccountDisabledError

    class _DisabledIdentity:
        def __init__(self, session):
            pass

        async def upsert_identity(self, **kwargs):
            raise IdentityAccountDisabledError("This account has been disabled.")

    monkeypatch.setattr(routes, "IdentityService", _DisabledIdentity)
    with pytest.raises(HTTPException) as exc:
        await routes.identity(
            claims={"sub": "sub-1", "email": "a@example.com"},
            session=FakeSession(),
        )
    assert exc.value.status_code == 403
    assert exc.value.detail == "This account has been disabled."


# ── 6) org-scoped repository + dead dispatch ─────────────────────────────────


def _org_repo(session, org_id):
    from app.database.models.agent import Agent
    from app.database.repositories.org_scoped import OrgScopedRepository
    from app.middleware.org_context import OrgContext

    class _Repo(OrgScopedRepository[Agent]):
        model = Agent

    ctx = OrgContext(
        user_id=uuid.uuid4(),
        auth_subject="sub",
        organization_id=org_id,
        membership_role="owner",
    )
    return _Repo(session=session, ctx=ctx)


async def test_org_scoped_get_and_list_are_scoped() -> None:
    from app.database.models.agent import Agent

    session = FakeSession(scalars=[None])
    repo = _org_repo(session, ORG)
    assert await repo.get(uuid.uuid4()) is None
    sql = str(session.scalar_statements[0].compile(dialect=postgresql.dialect()))
    assert "organization_id" in sql

    class _ScalarsSession(FakeSession):
        async def scalars(self, stmt):
            self.scalar_statements.append(stmt)
            return SimpleNamespace(all=lambda: [])

    session2 = _ScalarsSession()
    repo2 = _org_repo(session2, ORG)
    assert list(await repo2.list()) == []
    sql2 = str(session2.scalar_statements[0].compile(dialect=postgresql.dialect()))
    assert "organization_id" in sql2
    assert Agent is not None


async def test_org_scoped_delete_refuses_cross_org_row() -> None:
    session = FakeSession()
    repo = _org_repo(session, ORG)
    rogue = SimpleNamespace(organization_id=uuid.uuid4(), deleted_at=None)
    with pytest.raises(PermissionError):
        await repo.delete(rogue)
    with pytest.raises(PermissionError):
        await repo.hard_delete(rogue)
    with pytest.raises(PermissionError):
        await repo.add(rogue, flush=False)
    assert rogue.deleted_at is None
    assert session.deleted == []


async def test_org_scoped_delete_own_row_soft_deletes() -> None:
    session = FakeSession()
    repo = _org_repo(session, ORG)
    own = SimpleNamespace(organization_id=ORG, deleted_at=None)
    await repo.delete(own)
    assert own.deleted_at is not None


def test_webhook_dispatch_dead_entry_point_removed() -> None:
    from app.services import webhook_service

    assert not hasattr(webhook_service, "dispatch")


# ── 7) DB pool sizing ────────────────────────────────────────────────────────


def test_pool_settings_small_defaults(monkeypatch) -> None:
    from app.database.session import pool_settings

    for key in (
        "DB_POOL_SIZE",
        "DB_MAX_OVERFLOW",
        "DB_POOL_TIMEOUT_SECONDS",
        "DB_POOL_RECYCLE_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)
    assert pool_settings() == {
        "pool_size": 2,
        "max_overflow": 3,
        "pool_timeout": 10,
        "pool_recycle": 1800,
    }


def test_pool_settings_env_override_and_invalid_fallback(monkeypatch) -> None:
    from app.database.session import pool_settings

    monkeypatch.setenv("DB_POOL_SIZE", "4")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "0")
    monkeypatch.setenv("DB_POOL_TIMEOUT_SECONDS", "junk")
    monkeypatch.setenv("DB_POOL_RECYCLE_SECONDS", "5")  # below minimum
    settings = pool_settings()
    assert settings["pool_size"] == 4
    assert settings["max_overflow"] == 0
    assert settings["pool_timeout"] == 10
    assert settings["pool_recycle"] == 1800
