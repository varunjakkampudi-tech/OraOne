"""Per-user account controls (Super Admin section 3).

Suspend / reactivate / sign-out-everywhere / platform-role change for one
account from the console. The guard rails mirror the platform-role
policy: nobody acts on their own account, ``super_admin`` accounts are
never controlled from the console, and an ``admin`` cannot control a
peer administrator. Suspension revokes every session after the status
change commits; a failed revocation is reported, never hidden.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.database.models.user import UserRole, UserStatus
from app.services.platform_admin.user_controls import (
    PlatformUserControlError,
    PlatformUserNotFound,
    can_control_user,
    platform_user_dict,
    set_platform_user_status,
)

NOW = datetime(2026, 12, 30, 10, 10, tzinfo=timezone.utc)
ACTOR_ID = uuid.uuid4()


def _user(role="user", status="active", **overrides):
    fields = {
        "id": uuid.uuid4(),
        "email": f"{role}@example.test",
        "full_name": "Example Person",
        "role": UserRole(role),
        "status": UserStatus(status),
        "is_email_verified": True,
        "last_login_at": None,
        "created_at": NOW,
        "deleted_at": None,
        # Present on the row; must never reach a response or audit record.
        "password_hash": "argon2-hash-must-not-leak",
        "auth_subject": f"subject-{role}",
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


class _FakeSession:
    """In-memory session resolving locked selects and ``get`` by id."""

    def __init__(self, users=()):
        self.rows = {row.id: row for row in users}
        self.info: dict = {}
        self.commits = 0

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        for row_id, row in self.rows.items():
            if row_id in values:
                return row
        return None

    async def get(self, _model, row_id):
        return self.rows.get(row_id)

    async def commit(self):
        self.commits += 1

    async def flush(self):
        return None

    async def rollback(self):
        return None


def _context(role="super_admin", user_id=ACTOR_ID):
    from app.api.super_admin.deps import PlatformAdminContext

    return PlatformAdminContext(
        user_id=user_id,
        auth_subject="actor-subject",
        email="actor@example.test",
        full_name="Example Actor",
        role=UserRole(role),
    )


def _request():
    return SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={})


@pytest.fixture
def revoked(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(
        "app.services.token_service.revoke_all_for_user",
        lambda subject: calls.append(subject),
    )
    return calls


# --------------------------------------------------------------------------- #
# Guard rails
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("actor", "target", "allowed"),
    [
        ("super_admin", "admin", True),
        ("super_admin", "manager", True),
        ("super_admin", "user", True),
        ("super_admin", "super_admin", False),
        ("admin", "manager", True),
        ("admin", "user", True),
        ("admin", "admin", False),
        ("admin", "super_admin", False),
        ("manager", "user", False),
        ("user", "user", False),
    ],
)
def test_can_control_user_hierarchy(actor, target, allowed):
    assert can_control_user(UserRole(actor), UserRole(target)) is allowed


async def test_suspend_and_reactivate_round_trip():
    target = _user()
    session = _FakeSession([target])

    user, changed, previous = await set_platform_user_status(
        session,
        target.id,
        action="suspend",
        actor_user_id=ACTOR_ID,
        actor_role=UserRole.admin,
    )
    assert (changed, previous) == (True, "active")
    assert user.status is UserStatus.suspended
    assert session.commits == 1

    # Repeating the move is idempotent and writes nothing.
    _, changed, previous = await set_platform_user_status(
        session,
        target.id,
        action="suspend",
        actor_user_id=ACTOR_ID,
        actor_role=UserRole.admin,
    )
    assert (changed, previous) == (False, "suspended")
    assert session.commits == 1

    _, changed, _ = await set_platform_user_status(
        session,
        target.id,
        action="reactivate",
        actor_user_id=ACTOR_ID,
        actor_role=UserRole.admin,
    )
    assert changed is True
    assert target.status is UserStatus.active


async def test_controls_refuse_self_super_admin_peer_and_deleted():
    actor = _user("admin", id=ACTOR_ID)
    peer = _user("admin")
    root = _user("super_admin")
    deleted = _user(status="deleted")
    gone = _user(deleted_at=NOW)
    session = _FakeSession([actor, peer, root, deleted, gone])

    for target, actor_role, expected in [
        (actor, UserRole.admin, 403),  # own account
        (peer, UserRole.admin, 403),  # peer administrator
        (root, UserRole.super_admin, 403),  # super_admin is never controlled
        (deleted, UserRole.super_admin, 409),  # deletion is final
    ]:
        with pytest.raises(PlatformUserControlError) as exc:
            await set_platform_user_status(
                session,
                target.id,
                action="suspend",
                actor_user_id=ACTOR_ID,
                actor_role=actor_role,
            )
        assert exc.value.status_code == expected

    for missing in (gone.id, uuid.uuid4()):
        with pytest.raises(PlatformUserNotFound):
            await set_platform_user_status(
                session,
                missing,
                action="suspend",
                actor_user_id=ACTOR_ID,
                actor_role=UserRole.super_admin,
            )
    assert session.commits == 0


def test_platform_user_dict_never_carries_credential_material():
    payload = platform_user_dict(_user())
    assert set(payload) == {
        "id",
        "email",
        "full_name",
        "role",
        "status",
        "is_email_verified",
        "last_login_at",
        "created_at",
    }
    assert "must-not-leak" not in str(payload)
    assert "subject-" not in str(payload)


# --------------------------------------------------------------------------- #
# Routes: gating, audit, session revocation
# --------------------------------------------------------------------------- #
def test_user_control_routes_are_platform_admin_gated():
    from app.api.super_admin.customers import router
    from app.api.super_admin.deps import get_platform_admin

    def deps(path, method):
        matches = [
            r
            for r in router.routes
            if getattr(r, "path", "") == path and method in r.methods
        ]
        assert len(matches) == 1, (path, method)
        return [d.call for d in matches[0].dependant.dependencies]

    for action in ("suspend", "reactivate", "sign-out", "role"):
        assert get_platform_admin in deps(
            f"/api/super-admin/users/{{user_id}}/{action}", "POST"
        )


async def test_suspend_route_revokes_sessions_and_audits(revoked):
    from app.api.super_admin.customers import post_platform_user_suspend
    from app.services import audit as audit_service

    target = _user()
    audit_service._PENDING.clear()
    result = await post_platform_user_suspend(
        target.id, _request(), admin=_context(), db=_FakeSession([target])
    )
    assert result["changed"] is True
    assert result["sessions_revoked"] is True
    assert result["user"]["status"] == "suspended"
    assert revoked == ["subject-user"]

    records = list(audit_service._PENDING)
    assert len(records) == 1
    record = records[0]
    assert record["resource"] == "platform_user"
    assert record["resource_id"] == str(target.id)
    assert record["before"] == {"status": "active"}
    assert record["after"] == {"status": "suspended"}
    assert record["meta"]["user_action"] == "suspend"
    assert record["meta"]["sessions_revoked"] is True
    assert "must-not-leak" not in str(record)
    assert "subject-user" not in str(record)


async def test_suspend_route_reports_failed_revocation_honestly(monkeypatch):
    from app.api.super_admin.customers import post_platform_user_suspend

    def _fail(_subject):
        raise RuntimeError("session store unavailable")

    monkeypatch.setattr("app.services.token_service.revoke_all_for_user", _fail)
    target = _user()
    result = await post_platform_user_suspend(
        target.id, _request(), admin=_context(), db=_FakeSession([target])
    )
    # The suspension itself stands (refresh and the admin gate refuse a
    # non-active account); only the revocation claim is withheld.
    assert result["changed"] is True
    assert result["sessions_revoked"] is False
    assert target.status is UserStatus.suspended


async def test_sign_out_route_revokes_without_status_change(revoked):
    from app.api.super_admin.customers import post_platform_user_sign_out

    target = _user(status="suspended")
    result = await post_platform_user_sign_out(
        target.id, _request(), admin=_context(), db=_FakeSession([target])
    )
    assert result["sessions_revoked"] is True
    assert target.status is UserStatus.suspended
    assert revoked == ["subject-user"]


async def test_sign_out_route_answers_503_when_revocation_fails(monkeypatch):
    from app.api.super_admin.customers import post_platform_user_sign_out

    def _fail(_subject):
        raise RuntimeError("session store unavailable")

    monkeypatch.setattr("app.services.token_service.revoke_all_for_user", _fail)
    target = _user()
    with pytest.raises(HTTPException) as exc:
        await post_platform_user_sign_out(
            target.id, _request(), admin=_context(), db=_FakeSession([target])
        )
    assert exc.value.status_code == 503


async def test_role_route_uses_platform_policy_and_hides_subject():
    from app.api.super_admin.customers import (
        PlatformUserRoleIn,
        post_platform_user_role,
    )

    actor = _user("super_admin", id=ACTOR_ID, auth_subject="actor-subject")
    target = _user()
    session = _FakeSession([actor, target])
    result = await post_platform_user_role(
        target.id,
        PlatformUserRoleIn(role="manager"),
        _request(),
        admin=_context(),
        db=session,
    )
    assert result["changed"] is True
    assert result["user"]["role"] == "manager"
    assert "auth_subject" not in result["user"]
    assert "subject-" not in str(result)

    # Granting super_admin through the console is refused by the policy.
    with pytest.raises(HTTPException) as exc:
        await post_platform_user_role(
            target.id,
            PlatformUserRoleIn(role="super_admin"),
            _request(),
            admin=_context(),
            db=session,
        )
    assert exc.value.status_code == 403
    assert target.role is UserRole.manager


async def test_route_status_codes_for_refusals(revoked):
    from app.api.super_admin.customers import post_platform_user_suspend

    peer = _user("admin")
    with pytest.raises(HTTPException) as exc:
        await post_platform_user_suspend(
            peer.id,
            _request(),
            admin=_context(role="admin"),
            db=_FakeSession([peer]),
        )
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        await post_platform_user_suspend(
            uuid.uuid4(), _request(), admin=_context(), db=_FakeSession()
        )
    assert exc.value.status_code == 404
    assert revoked == []
