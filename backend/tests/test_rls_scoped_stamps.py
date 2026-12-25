"""Scoped service stamps: catalogue seeding, flag resolution, key lookup.

``plans``/``products`` are service-write-only and cohort flag overrides are
service-only under RLS stage 3, so those paths stamp a reason-logged
service context — and must restore the caller's tenant pin afterwards so
bypass never leaks into the rest of the request.

Public widget / API-key resolution is the pre-tenant mirror image: the
lookup itself runs in a scoped service context, then the resolved
organization is stamped immediately so the rest of the request is
tenant-scoped. Unknown keys and unverified secrets leave no context.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.database.rls import (
    SESSION_INFO_KEY,
    RLSContext,
    RLSContextError,
    stamp_org_context,
)
from app.services import (
    api_key_service,
    billing_service,
    entitlements,
    feature_flags,
    widget_service,
)

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
USER = uuid.UUID("22222222-2222-4222-8222-222222222222")


class FakeSession:
    def __init__(self, scalar_result=None) -> None:
        self.info: dict = {}
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
        self.scalar_result = scalar_result
        self.scalar_ctx: RLSContext | None = None

    async def execute(self, stmt, params=None):
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))

    async def scalar(self, stmt):
        self.scalar_ctx = self.info.get(SESSION_INFO_KEY)
        return self.scalar_result


async def _tenant_session() -> FakeSession:
    session = FakeSession()
    await stamp_org_context(session, organization_id=ORG, user_id=USER)
    return session


def _assert_restored(session: FakeSession) -> None:
    assert session.info[SESSION_INFO_KEY] == RLSContext(
        organization_id=ORG, user_id=USER
    )


async def test_plan_seed_runs_in_service_context_and_restores(monkeypatch):
    seen: dict = {}

    async def inner(session):
        seen["ctx"] = session.info[SESSION_INFO_KEY]
        return 0

    monkeypatch.setattr(billing_service, "_ensure_plans_seeded", inner)
    session = await _tenant_session()
    assert await billing_service.ensure_plans_seeded(session) == 0
    assert seen["ctx"].service_bypass is True
    _assert_restored(session)


async def test_product_seed_runs_in_service_context_and_restores(monkeypatch):
    seen: dict = {}

    async def inner(session):
        seen["ctx"] = session.info[SESSION_INFO_KEY]

    from app.services.entitlements import catalog as ent_catalog

    monkeypatch.setattr(ent_catalog, "_seed_missing_products_inner", inner)
    session = await _tenant_session()
    await entitlements._seed_missing_products(session)
    assert seen["ctx"].service_bypass is True
    _assert_restored(session)


async def test_flag_resolution_runs_in_service_context_and_restores(monkeypatch):
    seen: dict = {}

    async def inner(session, email_hash, organization_id):
        seen["ctx"] = session.info[SESSION_INFO_KEY]
        return {}, {}

    monkeypatch.setattr(feature_flags, "_load_overrides_inner", inner)
    session = await _tenant_session()
    assert await feature_flags._load_overrides(session, "hash", str(ORG)) == ({}, {})
    assert seen["ctx"].service_bypass is True
    _assert_restored(session)


# ── public widget resolution ────────────────────────────────────────────


async def test_widget_lookup_in_service_context_then_org_stamped():
    widget = SimpleNamespace(organization_id=ORG)
    session = FakeSession(scalar_result=widget)
    assert await widget_service.get_widget_by_key(session, "pk_test") is widget
    assert session.scalar_ctx is not None
    assert session.scalar_ctx.service_bypass is True
    assert session.info[SESSION_INFO_KEY] == RLSContext(organization_id=ORG)


async def test_widget_unknown_key_leaves_no_context():
    session = FakeSession(scalar_result=None)
    assert await widget_service.get_widget_by_key(session, "pk_nope") is None
    assert SESSION_INFO_KEY not in session.info


async def test_widget_unknown_key_restores_caller_context():
    session = await _tenant_session()
    session.scalar_result = None
    assert await widget_service.get_widget_by_key(session, "pk_nope") is None
    _assert_restored(session)


# ── API-key resolution ──────────────────────────────────────────────────


def _api_key_row(full_key: str, prefix: str, **overrides):
    row = SimpleNamespace(
        organization_id=ORG,
        project_id=None,
        prefix=prefix,
        key_hash=hashlib.sha256(full_key.encode("utf-8")).hexdigest(),
        expires_at=None,
    )
    for key, value in overrides.items():
        setattr(row, key, value)
    return row


async def test_api_key_lookup_in_service_context_then_org_stamped():
    full_key, prefix = api_key_service.generate_key()
    row = _api_key_row(full_key, prefix)
    session = FakeSession(scalar_result=row)
    assert await api_key_service.authenticate(session, full_key) is row
    assert session.scalar_ctx is not None
    assert session.scalar_ctx.service_bypass is True
    assert session.info[SESSION_INFO_KEY] == RLSContext(organization_id=ORG)


async def test_api_key_wrong_secret_never_stamps_org():
    full_key, prefix = api_key_service.generate_key()
    other_key, _ = api_key_service.generate_key()
    # Same public prefix, wrong secret: lookup finds the row, hash fails.
    presented = f"{prefix}_{other_key.rsplit('_', 1)[1]}"
    session = FakeSession(scalar_result=_api_key_row(full_key, prefix))
    with pytest.raises(HTTPException) as exc:
        await api_key_service.authenticate(session, presented)
    assert exc.value.status_code == 401
    assert SESSION_INFO_KEY not in session.info


async def test_api_key_expired_never_stamps_org():
    full_key, prefix = api_key_service.generate_key()
    expired = datetime.now(timezone.utc) - timedelta(days=1)
    session = FakeSession(
        scalar_result=_api_key_row(full_key, prefix, expires_at=expired)
    )
    with pytest.raises(HTTPException) as exc:
        await api_key_service.authenticate(session, full_key)
    assert exc.value.status_code == 401
    assert SESSION_INFO_KEY not in session.info


async def test_api_key_unknown_prefix_leaves_no_context():
    full_key, _prefix = api_key_service.generate_key()
    session = FakeSession(scalar_result=None)
    with pytest.raises(HTTPException) as exc:
        await api_key_service.authenticate(session, full_key)
    assert exc.value.status_code == 401
    assert SESSION_INFO_KEY not in session.info


# ── stamp failure fails closed ──────────────────────────────────────────


class _StampFailingSession(FakeSession):
    async def execute(self, stmt, params=None):
        raise RuntimeError("set_config unavailable")


async def test_widget_stamp_failure_raises_rls_context_error():
    session = _StampFailingSession(scalar_result=SimpleNamespace(organization_id=ORG))
    with pytest.raises(RLSContextError):
        await widget_service.get_widget_by_key(session, "pk_test")


async def test_api_key_stamp_failure_is_503_not_unstamped():
    full_key, prefix = api_key_service.generate_key()
    session = _StampFailingSession(scalar_result=_api_key_row(full_key, prefix))
    with pytest.raises(HTTPException) as exc:
        await api_key_service.authenticate(session, full_key)
    assert exc.value.status_code == 503


class _FailAfterSession(FakeSession):
    """set_config works for the scoped lookup, then starts failing."""

    def __init__(self, scalar_result, *, fail_after: int) -> None:
        super().__init__(scalar_result=scalar_result)
        self.fail_after = fail_after
        self.executes = 0

    async def execute(self, stmt, params=None):
        self.executes += 1
        if self.executes > self.fail_after:
            raise RuntimeError("set_config unavailable")
        return await super().execute(stmt, params)


async def test_widget_org_stamp_failure_after_lookup_raises():
    # 3 set_config calls enter the scoped context, 3 clear it on exit;
    # the org stamp afterwards is the one that fails.
    session = _FailAfterSession(SimpleNamespace(organization_id=ORG), fail_after=6)
    with pytest.raises(RLSContextError):
        await widget_service.get_widget_by_key(session, "pk_test")


async def test_api_key_org_stamp_failure_after_verify_is_503():
    full_key, prefix = api_key_service.generate_key()
    session = _FailAfterSession(_api_key_row(full_key, prefix), fail_after=6)
    with pytest.raises(HTTPException) as exc:
        await api_key_service.authenticate(session, full_key)
    assert exc.value.status_code == 503


async def test_public_widget_resolve_converts_stamp_failure_to_503(monkeypatch):
    from app.api.widgets import public as widget_public

    async def boom(session, public_key):
        raise RLSContextError("no stamp")

    monkeypatch.setattr(widget_service, "get_widget_by_key", boom)
    with pytest.raises(HTTPException) as exc:
        await widget_public._resolve_widget(FakeSession(), "pk_test")
    assert exc.value.status_code == 503


async def test_project_resolution_stamp_failure_is_503_not_unstamped(monkeypatch):
    # Project resolution reads tenant rows, so get_current_project stamps
    # the tenant pin itself and must refuse (503) when stamping fails,
    # never resolve a project on an unstamped session.
    from app.middleware import project_context
    from app.middleware.org_context import OrgContext

    async def boom(session, ctx):
        raise RLSContextError("no stamp")

    monkeypatch.setattr(project_context, "apply_rls_on_session", boom)
    ctx = OrgContext(
        user_id=USER,
        auth_subject="subject-1",
        organization_id=ORG,
        membership_role="owner",
    )
    request = SimpleNamespace(state=SimpleNamespace())
    with pytest.raises(HTTPException) as exc:
        await project_context.get_current_project(
            request=request, ctx=ctx, session=FakeSession(), x_project_id=None
        )
    assert exc.value.status_code == 503
