"""Membership list pagination bounds (team + collaboration directory).

The collaboration router is not mounted in the tenant-isolation test app,
so its bounds are pinned from the endpoint signature here; the team
endpoints are exercised over HTTP in test_tenant_isolation_http.py.
"""

import inspect

from app.api.collaboration.directory import list_org_members
from app.api.team.routes import list_invitations, list_members
from app.schemas.team import InvitationListResponse, MemberListResponse


def _bounds(fn, name):
    param = inspect.signature(fn).parameters[name].default
    ge = next((m.ge for m in param.metadata if hasattr(m, "ge")), None)
    le = next((m.le for m in param.metadata if hasattr(m, "le")), None)
    return param.default, ge, le


def test_team_member_pagination_bounds():
    assert _bounds(list_members, "limit") == (100, 1, 200)
    assert _bounds(list_members, "offset") == (0, 0, None)
    assert _bounds(list_invitations, "limit") == (100, 1, 200)


def test_collab_directory_pagination_bounds():
    assert _bounds(list_org_members, "limit") == (200, 1, 500)
    assert _bounds(list_org_members, "offset") == (0, 0, None)


def test_list_responses_carry_page_metadata_with_defaults():
    assert MemberListResponse(items=[], total=0).limit == 100
    assert InvitationListResponse(items=[], total=0).offset == 0
