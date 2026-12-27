"""Conversation share links expire; the public read enforces it.

No database: the public endpoint and share toggle run against a fake
session, and the lifetime rules are exercised directly.

Pinned behaviour:

- A share link lives ``CONVERSATION_SHARE_TTL_DAYS`` days (default 30,
  clamped to 1-365, invalid values use the default) from creation.
- Enabling sharing stores the expiry; disabling clears it; enabling
  again mints a fresh link with a fresh expiry.
- The public read returns 410 once the link has expired, 404 for an
  unknown token, and the transcript (with its expiry) before that.
- Links shared before expiry existed derive it from ``shared_at`` plus
  the lifetime; a shared row with neither timestamp fails closed.
"""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.chat import conversations as conv_api
from app.api.chat import folders as folders_api
from app.core import config_overrides
from app.core.config_registry import BY_NAME, ENVIRONMENTS, GROUPS
from app.database.models.message import MessageSender
from app.middleware.org_context import OrgContext
from app.services import share_links

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
CTX = OrgContext(
    user_id=uuid.uuid4(),
    auth_subject="user-1",
    organization_id=uuid.uuid4(),
    membership_role="owner",
)


def _conv(**over):
    base = dict(
        id=uuid.uuid4(),
        title="Shared chat",
        agent_id=uuid.uuid4(),
        shared_at=NOW - timedelta(days=1),
        share_expires_at=NOW + timedelta(days=29),
        deleted_at=None,
    )
    base.update(over)
    return SimpleNamespace(**base)


class FakeSession:
    def __init__(self, scalar_queue=None, rows=None):
        self.scalar_queue = list(scalar_queue or [])
        self.rows = rows or []
        self.commits = 0

    async def scalar(self, _stmt):
        return self.scalar_queue.pop(0) if self.scalar_queue else None

    async def scalars(self, _stmt):
        rows = self.rows
        return SimpleNamespace(all=lambda: rows)

    async def commit(self):
        self.commits += 1

    async def refresh(self, _row):
        return None


# ── lifetime configuration ──────────────────────────────────────────────


def test_share_ttl_defaults_clamps_and_ignores_junk(monkeypatch):
    monkeypatch.delenv("CONVERSATION_SHARE_TTL_DAYS", raising=False)
    assert share_links.conversation_share_ttl() == timedelta(days=30)
    monkeypatch.setenv("CONVERSATION_SHARE_TTL_DAYS", "7")
    assert share_links.conversation_share_ttl() == timedelta(days=7)
    monkeypatch.setenv("CONVERSATION_SHARE_TTL_DAYS", "0")
    assert share_links.conversation_share_ttl() == timedelta(days=1)
    monkeypatch.setenv("CONVERSATION_SHARE_TTL_DAYS", "-5")
    assert share_links.conversation_share_ttl() == timedelta(days=1)
    monkeypatch.setenv("CONVERSATION_SHARE_TTL_DAYS", "9999")
    assert share_links.conversation_share_ttl() == timedelta(days=365)
    monkeypatch.setenv("CONVERSATION_SHARE_TTL_DAYS", "junk")
    assert share_links.conversation_share_ttl() == timedelta(days=30)


def test_share_ttl_is_console_managed_in_config_registry():
    """CONFIGURATION.md marks this key Console=Yes, like the widget TTL.

    It must be a plain, optional, console-managed registry entry in a
    known group for both environments, so the admin console can set it
    and stored overrides are applied instead of silently ignored.
    """
    key = BY_NAME["CONVERSATION_SHARE_TTL_DAYS"]
    assert key.kind == "plain"
    assert key.required is False
    assert key.console_managed is True
    assert key.group in GROUPS
    assert key.environments == ENVIRONMENTS
    assert "30" in key.description
    assert "1-365" in key.description


def test_console_override_wins_over_env_and_removal_restores_env(monkeypatch):
    """Console value beats the deployment env; removing it restores env.

    Overrides reach ``share_links`` through ``os.environ`` (read per
    call), and the existing clamp/default rules still bound whatever
    the console stores, so a console typo cannot make links permanent.
    """
    monkeypatch.setenv("CONVERSATION_SHARE_TTL_DAYS", "7")
    try:
        changed = config_overrides.apply_overrides(
            {"CONVERSATION_SHARE_TTL_DAYS": "14"}
        )
        assert "CONVERSATION_SHARE_TTL_DAYS" in changed
        assert share_links.conversation_share_ttl() == timedelta(days=14)

        config_overrides.apply_overrides({"CONVERSATION_SHARE_TTL_DAYS": "9999"})
        assert share_links.conversation_share_ttl() == timedelta(days=365)
        config_overrides.apply_overrides({"CONVERSATION_SHARE_TTL_DAYS": "junk"})
        assert share_links.conversation_share_ttl() == timedelta(days=30)
    finally:
        config_overrides.apply_overrides({})
    assert share_links.conversation_share_ttl() == timedelta(days=7)


def test_effective_expiry_stored_wins_legacy_derives_unknown_fails_closed(
    monkeypatch,
):
    monkeypatch.delenv("CONVERSATION_SHARE_TTL_DAYS", raising=False)
    stored = _conv()
    assert share_links.effective_share_expiry(stored) == stored.share_expires_at
    assert not share_links.share_link_expired(stored, now=NOW)
    assert share_links.share_link_expired(stored, now=stored.share_expires_at), (
        "the expiry instant itself is already expired"
    )

    legacy = _conv(share_expires_at=None, shared_at=NOW - timedelta(days=29))
    assert share_links.effective_share_expiry(legacy) == NOW + timedelta(days=1)
    assert not share_links.share_link_expired(legacy, now=NOW)

    old_legacy = _conv(share_expires_at=None, shared_at=NOW - timedelta(days=31))
    assert share_links.share_link_expired(old_legacy, now=NOW)

    unknown = _conv(share_expires_at=None, shared_at=None)
    assert share_links.effective_share_expiry(unknown) is None
    assert share_links.share_link_expired(unknown, now=NOW)

    # Naive stored timestamps are read as UTC, never as local time.
    naive = _conv(
        share_expires_at=None,
        shared_at=(NOW - timedelta(days=1)).replace(tzinfo=None),
    )
    assert share_links.effective_share_expiry(naive) == NOW + timedelta(days=29)


# ── public read ─────────────────────────────────────────────────────────


async def test_public_read_serves_fresh_link_with_expiry():
    conv = _conv()
    msg = SimpleNamespace(
        sender=MessageSender.customer, message="hello", created_at=NOW
    )
    session = FakeSession(scalar_queue=[conv, "Assistant"], rows=[msg])
    out = await folders_api.public_conversation("raw-token", session=session)
    assert out.title == "Shared chat"
    assert out.share_expires_at == conv.share_expires_at
    assert [m.content for m in out.messages] == ["hello"]


async def test_public_read_expired_link_is_410_not_transcript():
    conv = _conv(
        shared_at=NOW - timedelta(days=40),
        share_expires_at=NOW - timedelta(days=10),
    )
    session = FakeSession(scalar_queue=[conv])
    with pytest.raises(HTTPException) as exc:
        await folders_api.public_conversation("raw-token", session=session)
    assert exc.value.status_code == 410
    assert "expired" in exc.value.detail


async def test_public_read_legacy_link_expires_from_shared_at(monkeypatch):
    monkeypatch.delenv("CONVERSATION_SHARE_TTL_DAYS", raising=False)
    conv = _conv(
        share_expires_at=None, shared_at=datetime.now(timezone.utc) - timedelta(days=31)
    )
    with pytest.raises(HTTPException) as exc:
        await folders_api.public_conversation(
            "raw-token", session=FakeSession(scalar_queue=[conv])
        )
    assert exc.value.status_code == 410

    fresh_legacy = _conv(
        share_expires_at=None,
        shared_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    out = await folders_api.public_conversation(
        "raw-token", session=FakeSession(scalar_queue=[fresh_legacy, "Assistant"])
    )
    assert out.share_expires_at == fresh_legacy.shared_at + timedelta(days=30)


async def test_public_read_unknown_token_stays_404():
    with pytest.raises(HTTPException) as exc:
        await folders_api.public_conversation(
            "nope", session=FakeSession(scalar_queue=[None])
        )
    assert exc.value.status_code == 404


# ── enable / disable ────────────────────────────────────────────────────


async def test_enable_share_stores_expiry_and_disable_clears_it(monkeypatch):
    monkeypatch.delenv("CONVERSATION_SHARE_TTL_DAYS", raising=False)
    monkeypatch.setattr(conv_api, "_audit", lambda *a, **k: None)
    conv = _conv(shared_at=None, share_expires_at=None)

    async def fake_load(_session, _ctx, _cid):
        return conv

    monkeypatch.setattr(conv_api, "_load_thread", fake_load)
    before = datetime.now(timezone.utc)
    shared = await conv_api.enable_share(conv.id, ctx=CTX, session=FakeSession())
    assert shared.is_shared is True
    assert shared.share_expires_at is not None
    assert before + timedelta(days=30) <= shared.share_expires_at
    assert shared.share_expires_at <= datetime.now(timezone.utc) + timedelta(days=30)
    assert conv.share_expires_at == shared.share_expires_at

    unshared = await conv_api.disable_share(conv.id, ctx=CTX, session=FakeSession())
    assert unshared.is_shared is False
    assert conv.shared_at is None
    assert conv.share_expires_at is None


def test_migration_0083_backfills_legacy_links():
    path = BACKEND / "alembic/versions/20261223_0083_conversation_share_expiry.py"
    spec = importlib.util.spec_from_file_location("migration_0083", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == "0083_conversation_share_expiry"
    assert migration.down_revision == "0082_newsletter_double_opt_in"
    source = path.read_text()
    assert "share_expires_at" in source
    assert "shared_at + interval '30 days'" in source
