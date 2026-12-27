"""Unit tests for the external API key scope registry.

Scopes are the only gate on what an issued API key may call, so the
registry invariants matter: every scope maps to a real internal
permission, write-like scopes never map to a read-only permission, and
normalisation drops anything unknown instead of passing it through.
"""

from __future__ import annotations

import pytest

from app.core.api_scopes import ALL_SCOPES, API_SCOPES, normalize_scopes
from app.core.api_scopes import scope_catalogue
from app.core.permissions import Permission

_PERMISSION_VALUES = {
    value
    for name, value in vars(Permission).items()
    if not name.startswith("_") and isinstance(value, str)
}


def test_registry_shape_and_labels():
    assert ALL_SCOPES == tuple(API_SCOPES.keys())
    assert len(ALL_SCOPES) == len(set(ALL_SCOPES))
    labels = [meta["label"] for meta in API_SCOPES.values()]
    assert all(label.strip() for label in labels)
    assert len(labels) == len(set(labels))


def test_every_scope_maps_to_a_real_permission():
    for scope, meta in API_SCOPES.items():
        assert meta["permission"] in _PERMISSION_VALUES, scope
        resource, _, action = scope.partition(":")
        assert resource and action, scope


@pytest.mark.parametrize(
    "scope",
    [s for s in ALL_SCOPES if s.endswith((":write", ":manage", ":execute"))],
)
def test_write_like_scopes_never_map_to_read_permission(scope):
    permission = API_SCOPES[scope]["permission"]
    assert not permission.endswith(".read"), scope


def test_known_scope_mappings():
    assert API_SCOPES["agents:read"]["permission"] == Permission.AGENTS_READ
    assert API_SCOPES["agents:write"]["permission"] == Permission.AGENTS_WRITE
    assert API_SCOPES["workflows:execute"]["permission"] == (
        Permission.WORKFLOW_EXECUTE
    )
    assert API_SCOPES["webhooks:manage"]["permission"] == Permission.APIKEYS_MANAGE
    assert API_SCOPES["usage:read"]["permission"] == Permission.BILLING_READ


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        ([], []),
        (["chat:read"], ["chat:read"]),
        # Registry order wins over request order; duplicates collapse.
        (
            ["usage:read", "chat:read", "usage:read"],
            ["chat:read", "usage:read"],
        ),
        # Unknown, mis-cased and padded scopes are dropped, not honoured.
        (["bogus", "CHAT:READ", " chat:read", "chat:read "], []),
        (["admin:all", "agents:read"], ["agents:read"]),
        (list(reversed(ALL_SCOPES)), list(ALL_SCOPES)),
    ],
)
def test_normalize_scopes(requested, expected):
    assert normalize_scopes(requested) == expected


def test_normalize_scopes_does_not_mutate_input():
    requested = ["usage:read", "chat:read"]
    normalize_scopes(requested)
    assert requested == ["usage:read", "chat:read"]


def test_scope_catalogue_is_public_shape_in_registry_order():
    catalogue = scope_catalogue()
    assert [entry["scope"] for entry in catalogue] == list(ALL_SCOPES)
    for entry in catalogue:
        # The backing permission is internal and must not leak to clients.
        assert set(entry) == {"scope", "label"}
        assert entry["label"] == API_SCOPES[entry["scope"]]["label"]
