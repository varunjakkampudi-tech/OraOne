"""Owner-notification recipients: only active users, no duplicate mailboxes."""

from __future__ import annotations

import uuid

import pytest

from app.services.notifications import org_admin_recipients

ORG_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")


class FakeRows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class FakeSession:
    def __init__(self, rows):
        self._rows = rows
        self.statement = None

    async def execute(self, stmt):
        self.statement = stmt
        return FakeRows(self._rows)


@pytest.mark.asyncio
async def test_recipients_exclude_inactive_users_in_query() -> None:
    session = FakeSession([("owner@example.com",)])
    result = await org_admin_recipients(session, ORG_ID)
    assert result == ["owner@example.com"]
    sql = str(session.statement)
    # Suspended/deleted accounts keep membership rows; the query itself
    # must filter the user row, not just the membership.
    assert "users.status" in sql
    assert "users.deleted_at IS NULL" in sql
    assert "organization_members.deleted_at IS NULL" in sql


@pytest.mark.asyncio
async def test_recipients_deduped_case_insensitively() -> None:
    session = FakeSession(
        [
            ("Owner@Example.com",),
            ("owner@example.com",),
            (" admin@example.com ",),
            ("",),
        ]
    )
    result = await org_admin_recipients(session, ORG_ID)
    assert [address.lower() for address in result] == [
        "admin@example.com",
        "owner@example.com",
    ]
