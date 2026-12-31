"""The development seed script must never create accounts on a server.

``backend/scripts/seed_dev_users.py`` seeds the accounts the seeded-admin
end-to-end journey signs in as. These tests pin its fail-closed contract:
it refuses unless ``ENVIRONMENT`` is explicitly ``development``, it refuses
a weak supplied password, and no password is committed — each account's
password comes from its environment variable or is generated per run.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_dev_users.py"


def _load_seed_module():
    spec = importlib.util.spec_from_file_location("seed_dev_users", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


seed_dev_users = _load_seed_module()


@pytest.mark.parametrize(
    "environment",
    [None, "", "production", "staging", "test", "local", "dev"],
)
def test_seed_refuses_outside_explicit_development(monkeypatch, environment):
    """Unset (treated as production by the API) and every non-development
    value refuse before any database work happens."""
    if environment is None:
        monkeypatch.delenv("ENVIRONMENT", raising=False)
    else:
        monkeypatch.setenv("ENVIRONMENT", environment)

    called = False

    async def fake_seed():
        nonlocal called
        called = True

    monkeypatch.setattr(seed_dev_users, "seed", fake_seed)
    assert seed_dev_users.main() == 1
    assert called is False


def test_seed_runs_only_in_development(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    called = False

    async def fake_seed():
        nonlocal called
        called = True

    monkeypatch.setattr(seed_dev_users, "seed", fake_seed)
    assert seed_dev_users.main() == 0
    assert called is True


def test_weak_supplied_password_is_refused(monkeypatch):
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "short")
    with pytest.raises(SystemExit):
        seed_dev_users._resolve_password("SEED_ADMIN_PASSWORD")


def test_supplied_password_comes_from_environment(monkeypatch):
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "a-long-enough-password")
    password, generated = seed_dev_users._resolve_password("SEED_ADMIN_PASSWORD")
    assert password == "a-long-enough-password"
    assert generated is False


def test_unset_password_is_generated_per_run(monkeypatch):
    monkeypatch.delenv("SEED_ADMIN_PASSWORD", raising=False)
    first, first_generated = seed_dev_users._resolve_password("SEED_ADMIN_PASSWORD")
    second, second_generated = seed_dev_users._resolve_password("SEED_ADMIN_PASSWORD")
    assert first_generated is True
    assert second_generated is True
    assert len(first) >= 12
    assert first != second


def test_seeded_accounts_carry_no_committed_password():
    """Each entry names the environment variable its password comes from;
    the admin is a platform super admin and the other account is ordinary,
    which is what the end-to-end journey's refusal check relies on."""
    by_email = {
        email: (env_name, role)
        for email, env_name, _name, role in seed_dev_users.DEV_USERS
    }
    assert by_email["admin@oraone.in"][0] == "SEED_ADMIN_PASSWORD"
    assert by_email["admin@oraone.in"][1].value == "super_admin"
    assert by_email["dev@oraone.in"][0] == "SEED_DEV_PASSWORD"
    assert by_email["dev@oraone.in"][1].value == "user"
