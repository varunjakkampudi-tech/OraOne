"""Legal versions and recorded signup consent (Super Admin sections 9-11).

The aggregation SQL runs for real against an in-memory SQLite copy of
``signup_consents`` behind the async session interface (the unit
environment has no PostgreSQL; the query uses only portable grouping,
counting and min/max). Route gating follows the security-triage
pattern, and the read must be audit-logged with aggregates only.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.models.signup_consent import SignupConsent
from app.services.platform_admin import legal as legal_service
from app.services.platform_admin.legal import legal_overview

NOW = datetime(2026, 12, 30, 22, 30, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        SignupConsent.__table__.create(engine)
        self._session = Session(engine)
        self._session.add_all(rows)
        self._session.commit()
        self.info: dict = {}

    async def execute(self, stmt):
        return self._session.execute(stmt)

    async def scalar(self, stmt):
        return self._session.scalar(stmt)


def _consent(user_id, document, version, granted, days_ago):
    return SignupConsent(
        user_id=user_id,
        document=document,
        version=version,
        granted=granted,
        recorded_at=NOW - timedelta(days=days_ago),
    )


@pytest.fixture
def _versions(monkeypatch):
    monkeypatch.setattr(legal_service.settings, "legal_terms_version", "2026-12-21")
    monkeypatch.setattr(legal_service.settings, "legal_privacy_version", "2026-12-21")
    monkeypatch.setattr(legal_service.settings, "legal_marketing_version", "2026-12-21")


async def test_overview_aggregates_recorded_consent_by_version(_versions):
    alice, bob, carol = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    session = _SqliteBackedSession(
        [
            _consent(alice, "terms", "2026-12-21", True, 2),
            _consent(bob, "terms", "2026-12-21", True, 1),
            _consent(carol, "terms", "2026-11-01", True, 40),
            _consent(alice, "privacy", "2026-12-21", True, 2),
            _consent(bob, "privacy", "2026-12-21", True, 1),
            _consent(alice, "marketing", "2026-12-21", True, 2),
            _consent(bob, "marketing", "2026-12-21", False, 1),
        ]
    )

    overview = await legal_overview(session, now=NOW)

    assert overview["generated_at"] == NOW.isoformat()
    assert overview["versions_approved"] is True
    # Carol has a terms record only; distinct accounts across documents.
    assert overview["accounts_with_consent_records"] == 3
    documents = {doc["document"]: doc for doc in overview["documents"]}
    assert list(documents) == ["terms", "privacy", "marketing"]

    terms = documents["terms"]
    assert terms["current_version"] == "2026-12-21"
    assert terms["current_version_approved"] is True
    assert terms["required_at_signup"] is True
    assert terms["recorded_accounts"] == 3
    assert terms["granted"] == 3
    assert terms["declined"] == 0
    assert terms["on_current_version"] == 2
    assert terms["on_older_versions"] == 1
    # Newest recorded version first, with first/last recorded times.
    assert [v["version"] for v in terms["versions"]] == [
        "2026-12-21",
        "2026-11-01",
    ]
    current = terms["versions"][0]
    assert current["is_current"] is True
    assert current["granted"] == 2
    assert current["first_recorded_at"] == (NOW - timedelta(days=2)).isoformat()
    assert current["last_recorded_at"] == (NOW - timedelta(days=1)).isoformat()

    marketing = documents["marketing"]
    assert marketing["required_at_signup"] is False
    assert marketing["granted"] == 1
    assert marketing["declined"] == 1

    notes = " ".join(overview["notes"])
    assert "before consent recording began" in notes
    assert "No cookie consent state is recorded" in notes


async def test_overview_with_no_records_reports_zeroes_not_inventions(_versions):
    overview = await legal_overview(_SqliteBackedSession(), now=NOW)

    assert overview["accounts_with_consent_records"] == 0
    for doc in overview["documents"]:
        assert doc["recorded_accounts"] == 0
        assert doc["granted"] == 0
        assert doc["declined"] == 0
        assert doc["versions"] == []
        # The current version stamp is still reported honestly.
        assert doc["current_version"] == "2026-12-21"


async def test_draft_or_empty_version_is_not_approved(monkeypatch):
    monkeypatch.setattr(
        legal_service.settings, "legal_terms_version", "draft-2027-01-01"
    )
    monkeypatch.setattr(legal_service.settings, "legal_privacy_version", "")
    monkeypatch.setattr(legal_service.settings, "legal_marketing_version", "2026-12-21")

    overview = await legal_overview(_SqliteBackedSession(), now=NOW)

    assert overview["versions_approved"] is False
    documents = {doc["document"]: doc for doc in overview["documents"]}
    assert documents["terms"]["current_version_approved"] is False
    assert documents["privacy"]["current_version_approved"] is False
    assert documents["marketing"]["current_version_approved"] is True


def test_legal_route_is_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    matches = [
        r
        for r in router.routes
        if getattr(r, "path", "") == "/api/super-admin/legal" and "GET" in r.methods
    ]
    assert len(matches) == 1
    calls = [d.call for d in matches[0].dependant.dependencies]
    assert get_platform_admin in calls


async def test_legal_route_audits_the_read_and_returns_aggregates_only(_versions):
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import get_legal
    from app.database.models.user import UserRole
    from app.services import audit as audit_service

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    session = _SqliteBackedSession(
        [_consent(uuid.uuid4(), "terms", "2026-12-21", True, 1)]
    )
    audit_service._PENDING.clear()

    result = await get_legal(admin=admin, db=session)

    assert result["accounts_with_consent_records"] == 1
    # Aggregates only: no account identity anywhere in the payload.
    assert "@" not in str(result)
    assert "user_id" not in str(result)
    records = list(audit_service._PENDING)
    assert len(records) == 1
    assert records[0]["action"] == "read"
    assert records[0]["resource"] == "platform_legal_overview"
    assert records[0]["user_id"] == str(ADMIN_ID)
