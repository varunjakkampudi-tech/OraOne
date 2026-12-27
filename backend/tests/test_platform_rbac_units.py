"""Unit tests for platform-role changes (``app.services.platform_rbac``).

Complements ``test_platform_rbac.py`` (policy spot checks) with the full
actor/target/new-role matrix and the audited ``change_platform_role``
service path, using a stub session and a captured audit sink.
"""

from __future__ import annotations

import itertools
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.database.models.user import UserRole
from app.services import platform_rbac
from app.services.platform_rbac import (
    PLATFORM_ROLES,
    can_change_platform_role,
    change_platform_role,
    parse_platform_role,
)


def test_platform_roles_are_the_user_role_values():
    assert PLATFORM_ROLES == ("super_admin", "admin", "manager", "user")


def _expected_allowed(actor, target, new_role) -> bool:
    # Independent restatement of the policy: super_admin can never be a
    # target or an assigned role; super admins assign admin/manager/user;
    # admins assign manager/user to non-admin targets; nobody else acts.
    if target is UserRole.super_admin or new_role is UserRole.super_admin:
        return False
    if actor is UserRole.super_admin:
        return new_role in {UserRole.admin, UserRole.manager, UserRole.user}
    if actor is UserRole.admin:
        return new_role in {UserRole.manager, UserRole.user} and target not in {
            UserRole.super_admin,
            UserRole.admin,
        }
    return False


@pytest.mark.parametrize(
    ("actor", "target", "new_role"),
    list(itertools.product(UserRole, repeat=3)),
)
def test_can_change_platform_role_full_matrix(actor, target, new_role):
    assert can_change_platform_role(actor, target, new_role) is _expected_allowed(
        actor, target, new_role
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("super_admin", UserRole.super_admin),
        ("admin", UserRole.admin),
        (" Manager ", UserRole.manager),
        ("USER", UserRole.user),
    ],
)
def test_parse_platform_role_accepts_known_roles(value, expected):
    assert parse_platform_role(value) is expected


@pytest.mark.parametrize("value", ["owner", "viewer", "", "  ", "admins", None, 7])
def test_parse_platform_role_rejects_unknown_values(value):
    with pytest.raises(HTTPException) as exc:
        parse_platform_role(value)  # type: ignore[arg-type]
    assert exc.value.status_code == 400
    assert exc.value.detail == "Unknown platform role."


# ---------------------------------------------------------------------------
# change_platform_role
# ---------------------------------------------------------------------------


class _FakeSession:
    def __init__(self, target) -> None:
        self.target = target
        self.flushes = 0
        self.requested: list = []

    async def get(self, model, key):
        self.requested.append((model, key))
        if self.target is not None and key == self.target.id:
            return self.target
        return None

    async def flush(self) -> None:
        self.flushes += 1


def _person(role):
    return SimpleNamespace(
        id=uuid.uuid4(),
        role=role,
        auth_subject=f"subject-{role.value}-{uuid.uuid4().hex[:8]}",
    )


@pytest.fixture
def audit_calls(monkeypatch):
    calls: list[tuple[tuple, dict]] = []
    monkeypatch.setattr(
        platform_rbac, "audit", lambda *args, **kwargs: calls.append((args, kwargs))
    )
    return calls


async def test_super_admin_promotes_user_to_admin_with_audit(audit_calls):
    actor = _person(UserRole.super_admin)
    target = _person(UserRole.user)
    session = _FakeSession(target)

    result = await change_platform_role(
        session, actor=actor, target_user_id=target.id, new_role="admin"
    )

    assert result is target
    assert target.role is UserRole.admin
    assert session.flushes == 1
    assert len(audit_calls) == 1
    args, kwargs = audit_calls[0]
    assert args == ("platform.user.role_changed",)
    assert kwargs["resource"] == "user"
    assert kwargs["organization_id"] == ""
    assert kwargs["user_id"] == str(actor.id)
    assert kwargs["resource_id"] == str(target.id)
    assert kwargs["before"] == {"role": "user"}
    assert kwargs["after"] == {"role": "admin"}
    assert kwargs["meta"] == {
        "actor_auth_subject": actor.auth_subject,
        "target_auth_subject": target.auth_subject,
    }


async def test_admin_promotes_user_to_manager(audit_calls):
    actor = _person(UserRole.admin)
    target = _person(UserRole.user)
    session = _FakeSession(target)

    await change_platform_role(
        session, actor=actor, target_user_id=target.id, new_role=" Manager "
    )

    assert target.role is UserRole.manager
    assert session.flushes == 1
    assert len(audit_calls) == 1


async def test_unknown_target_is_404_without_side_effects(audit_calls):
    actor = _person(UserRole.super_admin)
    session = _FakeSession(None)

    with pytest.raises(HTTPException) as exc:
        await change_platform_role(
            session, actor=actor, target_user_id=uuid.uuid4(), new_role="admin"
        )

    assert exc.value.status_code == 404
    assert session.flushes == 0
    assert audit_calls == []


async def test_self_role_change_is_refused(audit_calls):
    actor = _person(UserRole.super_admin)
    session = _FakeSession(actor)

    with pytest.raises(HTTPException) as exc:
        await change_platform_role(
            session, actor=actor, target_user_id=actor.id, new_role="user"
        )

    assert exc.value.status_code == 400
    assert actor.role is UserRole.super_admin
    assert session.flushes == 0
    assert audit_calls == []


@pytest.mark.parametrize(
    ("actor_role", "target_role", "new_role"),
    [
        (UserRole.admin, UserRole.user, "admin"),
        (UserRole.admin, UserRole.admin, "user"),
        (UserRole.admin, UserRole.super_admin, "user"),
        (UserRole.super_admin, UserRole.super_admin, "user"),
        (UserRole.super_admin, UserRole.user, "super_admin"),
        (UserRole.manager, UserRole.user, "manager"),
        (UserRole.user, UserRole.user, "manager"),
    ],
)
async def test_forbidden_role_changes_are_403_and_unchanged(
    audit_calls, actor_role, target_role, new_role
):
    actor = _person(actor_role)
    target = _person(target_role)
    session = _FakeSession(target)

    with pytest.raises(HTTPException) as exc:
        await change_platform_role(
            session, actor=actor, target_user_id=target.id, new_role=new_role
        )

    assert exc.value.status_code == 403
    assert target.role is target_role
    assert session.flushes == 0
    assert audit_calls == []


async def test_unknown_new_role_is_400_and_unchanged(audit_calls):
    actor = _person(UserRole.super_admin)
    target = _person(UserRole.user)
    session = _FakeSession(target)

    with pytest.raises(HTTPException) as exc:
        await change_platform_role(
            session, actor=actor, target_user_id=target.id, new_role="owner"
        )

    assert exc.value.status_code == 400
    assert target.role is UserRole.user
    assert session.flushes == 0
    assert audit_calls == []


async def test_noop_role_change_writes_no_audit_event(audit_calls):
    # Re-assigning the role the target already holds is not a change;
    # recording a "role_changed" audit event for it would falsify the log.
    actor = _person(UserRole.super_admin)
    target = _person(UserRole.manager)
    session = _FakeSession(target)

    result = await change_platform_role(
        session, actor=actor, target_user_id=target.id, new_role="manager"
    )

    assert result is target
    assert target.role is UserRole.manager
    assert session.flushes == 0
    assert audit_calls == []


async def test_forbidden_noop_role_change_is_still_403(audit_calls):
    # The no-op shortcut must not bypass authorisation: an admin may not
    # "re-assign" another admin's existing role.
    actor = _person(UserRole.admin)
    target = _person(UserRole.admin)
    session = _FakeSession(target)

    with pytest.raises(HTTPException) as exc:
        await change_platform_role(
            session, actor=actor, target_user_id=target.id, new_role="admin"
        )

    assert exc.value.status_code == 403
    assert audit_calls == []
