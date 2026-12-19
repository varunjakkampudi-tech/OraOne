"""Scoped service stamps on catalogue seeding + feature-flag resolution.

``plans``/``products`` are service-write-only and cohort flag overrides are
service-only under RLS stage 3, so those paths stamp a reason-logged
service context — and must restore the caller's tenant pin afterwards so
bypass never leaks into the rest of the request.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from app.database.rls import SESSION_INFO_KEY, RLSContext, stamp_org_context
from app.services import billing_service, entitlements, feature_flags

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
USER = uuid.UUID("22222222-2222-4222-8222-222222222222")


class FakeSession:
    def __init__(self) -> None:
        self.info: dict = {}
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

    async def execute(self, stmt, params=None):
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))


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

    monkeypatch.setattr(entitlements, "_seed_missing_products_inner", inner)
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
