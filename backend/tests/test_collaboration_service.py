"""Unit tests for the collaboration service package.

Drives every module (teams, sharing, comments, notifications, activity,
tasks, follows, overview) with a queued fake session — no database —
covering empty, populated and not-found paths.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

from app.services import collaboration_service as collab
from app.services.collaboration_service import common

ORG = uuid.uuid4()
USER = uuid.uuid4()
OTHER = uuid.uuid4()
NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)


class FakeResult:
    def __init__(self, rows=None, scalars=None):
        self._rows = rows or []
        self._scalars = scalars or []

    def all(self):
        return self._rows

    def scalars(self):
        return self

    # scalars().all() path
    def _scalar_rows(self):
        return self._scalars


class _ScalarsResult(FakeResult):
    def all(self):
        return self._scalars


class FakeSession:
    """Queued scalar/execute answers; records adds, deletes and commits."""

    def __init__(self, scalars=None, results=None):
        self._scalars = list(scalars or [])
        self._results = list(results or [])
        self.added = []
        self.deleted = []
        self.commits = 0

    async def scalar(self, stmt):
        return self._scalars.pop(0) if self._scalars else None

    async def execute(self, stmt):
        if not self._results:
            return _ScalarsResult()
        item = self._results.pop(0)
        if isinstance(item, FakeResult):
            return item
        return _ScalarsResult(scalars=item)

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            try:
                obj.id = uuid.uuid4()
            except Exception:
                pass
        self.added.append(obj)

    async def flush(self):
        for obj in self.added:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()

    async def commit(self):
        self.commits += 1

    async def refresh(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if getattr(obj, "created_at", None) is None:
            try:
                obj.created_at = NOW
            except Exception:
                pass

    async def delete(self, obj):
        self.deleted.append(obj)


def _team(name="Sales"):
    return SimpleNamespace(
        id=uuid.uuid4(),
        name=name,
        description="d",
        color="indigo",
        icon="users",
        created_at=NOW,
        deleted_at=None,
    )


# --------------------------------------------------------------------------- #
# common
# --------------------------------------------------------------------------- #
async def test_user_directory():
    assert common._utcnow().tzinfo is not None
    assert await common._user_directory(FakeSession(), []) == {}
    rows = FakeResult(
        rows=[
            (USER, "Asha Rao", "asha@example.com", None),
            (OTHER, None, "ravi@example.com", "a.png"),
            (uuid.uuid4(), None, None, None),
        ]
    )
    out = await common._user_directory(FakeSession(results=[rows]), [USER, OTHER, None])
    assert out[str(USER)]["name"] == "Asha Rao"
    assert out[str(OTHER)]["name"] == "ravi"
    assert list(out.values())[2]["name"] == "Member"


# --------------------------------------------------------------------------- #
# teams
# --------------------------------------------------------------------------- #
async def test_list_teams_empty_and_populated():
    assert await collab.list_teams(FakeSession(results=[[], []]), ORG) == []
    team = _team()
    session = FakeSession(results=[[team], FakeResult(rows=[(team.id, 3)])])
    out = await collab.list_teams(session, ORG)
    assert out[0]["name"] == "Sales" and out[0]["member_count"] == 3


async def test_create_get_update_delete_team():
    session = FakeSession()
    team = await collab.create_team(session, ORG, USER, name="Support")
    assert team.name == "Support" and session.commits == 1
    assert len(session.added) == 2  # team + lead membership

    member = SimpleNamespace(id=uuid.uuid4(), user_id=USER, role="lead", joined_at=NOW)
    directory = FakeResult(rows=[(USER, "Asha", "asha@example.com", None)])
    got = await collab.get_team(
        FakeSession(scalars=[team], results=[[member], directory]), ORG, team.id
    )
    assert got["members"][0]["user"]["name"] == "Asha"
    assert await collab.get_team(FakeSession(scalars=[None]), ORG, uuid.uuid4()) is None

    fake = _team()
    updated = await collab.update_team(
        FakeSession(scalars=[fake]), ORG, fake.id, name="Renamed", color=None
    )
    assert updated.name == "Renamed" and updated.color == "indigo"
    assert await collab.update_team(FakeSession(scalars=[None]), ORG, fake.id) is None

    assert await collab.delete_team(FakeSession(scalars=[fake]), ORG, fake.id) is True
    assert fake.deleted_at is not None
    assert await collab.delete_team(FakeSession(scalars=[None]), ORG, fake.id) is False


async def test_team_members():
    team = _team()
    # team missing
    assert (
        await collab.add_team_member(FakeSession(scalars=[None]), ORG, team.id, USER)
        is None
    )
    # existing member: role updated
    existing = SimpleNamespace(id=uuid.uuid4(), role="viewer")
    out = await collab.add_team_member(
        FakeSession(scalars=[team, existing]), ORG, team.id, USER, role="editor"
    )
    assert out.role == "editor"
    # new member
    session = FakeSession(scalars=[team, None])
    out = await collab.add_team_member(session, ORG, team.id, OTHER)
    assert out.user_id == OTHER and session.added

    member = SimpleNamespace(id=uuid.uuid4())
    session = FakeSession(scalars=[member])
    assert await collab.remove_team_member(session, ORG, team.id, member.id) is True
    assert session.deleted == [member]
    assert (
        await collab.remove_team_member(
            FakeSession(scalars=[None]), ORG, team.id, member.id
        )
        is False
    )

    ids = [uuid.uuid4(), uuid.uuid4()]
    assert await collab._team_ids_for_user(FakeSession(results=[ids]), USER) == [
        str(i) for i in ids
    ]


# --------------------------------------------------------------------------- #
# sharing
# --------------------------------------------------------------------------- #
async def test_share_and_unshare():
    session = FakeSession(scalars=[None])
    grant = await collab.share_resource(
        session,
        ORG,
        USER,
        resource_type="agent",
        resource_id="a1",
        principal_type="organization",
        principal_id="ignored",
        permission="viewer",
    )
    assert grant.principal_id is None and session.added == [grant]

    existing = SimpleNamespace(permission="viewer", granted_by_user_id=None)
    out = await collab.share_resource(
        FakeSession(scalars=[existing]),
        ORG,
        USER,
        resource_type="agent",
        resource_id="a1",
        principal_type="user",
        principal_id=str(OTHER),
        permission="editor",
    )
    assert out.permission == "editor" and out.granted_by_user_id == USER

    session = FakeSession(scalars=[grant])
    assert await collab.unshare_resource(session, ORG, grant.id) is True
    assert (
        await collab.unshare_resource(FakeSession(scalars=[None]), ORG, grant.id)
        is False
    )


async def test_list_permissions_and_effective():
    team_id = uuid.uuid4()
    grants = [
        SimpleNamespace(
            id=uuid.uuid4(),
            resource_type="agent",
            resource_id="a1",
            principal_type="organization",
            principal_id=None,
            permission="viewer",
            created_at=NOW,
        ),
        SimpleNamespace(
            id=uuid.uuid4(),
            resource_type="agent",
            resource_id="a1",
            principal_type="user",
            principal_id=str(OTHER),
            permission="editor",
            created_at=NOW,
        ),
        SimpleNamespace(
            id=uuid.uuid4(),
            resource_type="agent",
            resource_id="a1",
            principal_type="team",
            principal_id=str(team_id),
            permission="commenter",
            created_at=NOW,
        ),
    ]
    directory = FakeResult(rows=[(OTHER, "Ravi", "ravi@example.com", None)])
    team_names = FakeResult(rows=[(team_id, "Sales")])
    out = await collab.list_permissions(
        FakeSession(results=[grants, directory, team_names]), ORG, "agent", "a1"
    )
    labels = [g["principal_label"] for g in out]
    assert labels == ["Entire organization", "Ravi", "Sales"]

    # highest permission wins; team membership included
    session = FakeSession(results=[[team_id], ["viewer", "editor", "commenter"]])
    assert (
        await collab.effective_permission(session, ORG, USER, "agent", "a1") == "editor"
    )
    session = FakeSession(results=[[], []])
    assert await collab.effective_permission(session, ORG, USER, "agent", "a1") is None


# --------------------------------------------------------------------------- #
# comments + reactions
# --------------------------------------------------------------------------- #
async def test_list_comments_threading():
    root_id, reply_id = uuid.uuid4(), uuid.uuid4()
    root = SimpleNamespace(
        id=root_id,
        parent_comment_id=None,
        user_id=USER,
        body="hi",
        resolved=False,
        mentions=[],
        created_at=NOW,
    )
    reply = SimpleNamespace(
        id=reply_id,
        parent_comment_id=root_id,
        user_id=OTHER,
        body="re",
        resolved=True,
        mentions=None,
        created_at=NOW,
    )
    orphan = SimpleNamespace(
        id=uuid.uuid4(),
        parent_comment_id=uuid.uuid4(),
        user_id=USER,
        body="orphan",
        resolved=False,
        mentions=[],
        created_at=NOW,
    )
    directory = FakeResult(rows=[(USER, "Asha", "asha@example.com", None)])
    out = await collab.list_comments(
        FakeSession(results=[[root, reply, orphan], directory]), ORG, "agent", "a1"
    )
    assert len(out) == 2
    assert out[0]["replies"][0]["body"] == "re"
    assert out[0]["user"]["name"] == "Asha"


async def test_create_comment_mentions_and_followers():
    directory = FakeResult(rows=[(USER, "Asha", "asha@example.com", None)])
    follower = uuid.uuid4()
    session = FakeSession(results=[directory, [follower, OTHER]])
    comment = await collab.create_comment(
        session,
        ORG,
        USER,
        resource_type="agent",
        resource_id="a1",
        body="please review",
        mention_user_ids=[str(OTHER), str(USER), "not-a-uuid"],
    )
    assert comment.body == "please review"
    # comment + mention + mention-notification + follower-notification + activity
    assert len(session.added) == 5
    assert session.commits == 1


async def test_resolve_and_reactions():
    comment = SimpleNamespace(id=uuid.uuid4(), resolved=False)
    out = await collab.resolve_comment(
        FakeSession(scalars=[comment]), ORG, comment.id, True
    )
    assert out.resolved is True
    assert (
        await collab.resolve_comment(FakeSession(scalars=[None]), ORG, comment.id, True)
        is None
    )

    counts = FakeResult(rows=[("👍", 2), ("🎉", 1)])
    out = await collab.toggle_reaction(
        FakeSession(scalars=[None], results=[counts]),
        ORG,
        USER,
        resource_type="agent",
        resource_id="a1",
        emoji="👍",
    )
    assert out == {"active": True, "reactions": {"👍": 2, "🎉": 1}}

    existing = SimpleNamespace(id=uuid.uuid4())
    session = FakeSession(scalars=[existing], results=[FakeResult(rows=[])])
    out = await collab.toggle_reaction(
        session, ORG, USER, resource_type="agent", resource_id="a1", emoji="👍"
    )
    assert out["active"] is False and session.deleted == [existing]
    assert await collab.list_reactions(
        FakeSession(results=[counts]), ORG, "agent", "a1"
    ) == {
        "👍": 2,
        "🎉": 1,
    }


# --------------------------------------------------------------------------- #
# notifications + activity
# --------------------------------------------------------------------------- #
async def test_notifications():
    session = FakeSession()
    notif = await collab.notify(session, ORG, OTHER, type="mention", title="Hi")
    assert notif.title == "Hi" and session.commits == 1
    session = FakeSession()
    await collab.notify(session, ORG, OTHER, type="mention", title="Hi", commit=False)
    assert session.commits == 0

    row = SimpleNamespace(
        id=uuid.uuid4(),
        type="mention",
        title="Hi",
        body="b",
        link="/app",
        actor_user_id=USER,
        resource_type="agent",
        resource_id="a1",
        read_at=None,
        created_at=NOW,
    )
    directory = FakeResult(rows=[(USER, "Asha", "asha@example.com", None)])
    out = await collab.list_notifications(
        FakeSession(scalars=[1], results=[[row], directory]),
        ORG,
        OTHER,
        unread_only=True,
    )
    assert out["unread_count"] == 1
    assert out["notifications"][0]["actor"]["name"] == "Asha"
    assert out["notifications"][0]["read"] is False

    assert await collab.unread_count(FakeSession(scalars=[4]), ORG, USER) == 4
    assert await collab.unread_count(FakeSession(scalars=[None]), ORG, USER) == 0

    unread = SimpleNamespace(id=uuid.uuid4(), read_at=None)
    assert await collab.mark_notification_read(
        FakeSession(scalars=[unread]), ORG, USER, unread.id
    )
    assert unread.read_at is not None
    already = SimpleNamespace(id=uuid.uuid4(), read_at=NOW)
    session = FakeSession(scalars=[already])
    assert await collab.mark_notification_read(session, ORG, USER, already.id)
    assert session.commits == 0
    assert not await collab.mark_notification_read(
        FakeSession(scalars=[None]), ORG, USER, unread.id
    )

    rows = [SimpleNamespace(read_at=None), SimpleNamespace(read_at=None)]
    assert await collab.mark_all_read(FakeSession(results=[rows]), ORG, USER) == 2
    assert all(r.read_at is not None for r in rows)


async def test_activity():
    session = FakeSession()
    event = await collab.log_activity(
        session, ORG, USER, action="commented", summary="Asha commented"
    )
    assert event.action == "commented" and session.commits == 1
    session = FakeSession()
    await collab.log_activity(session, ORG, None, action="x", summary="y", commit=False)
    assert session.commits == 0

    row = SimpleNamespace(
        id=uuid.uuid4(),
        action="commented",
        summary="s",
        resource_type="agent",
        resource_id="a1",
        user_id=USER,
        meta=None,
        created_at=NOW,
    )
    directory = FakeResult(rows=[(USER, "Asha", "asha@example.com", None)])
    out = await collab.list_activity(
        FakeSession(results=[[row], directory]),
        ORG,
        resource_type="agent",
        resource_id="a1",
    )
    assert out[0]["actor"]["name"] == "Asha" and out[0]["meta"] == {}


# --------------------------------------------------------------------------- #
# tasks + follows + overview
# --------------------------------------------------------------------------- #
async def test_tasks():
    session = FakeSession(
        results=[FakeResult(rows=[(USER, "Asha", "a@example.com", None)])]
    )
    task = await collab.create_task(
        session, ORG, USER, title="Follow up", assignee_user_id=OTHER
    )
    assert task.title == "Follow up"
    assert len(session.added) == 2  # task + assignment notification

    session = FakeSession()
    await collab.create_task(session, ORG, USER, title="Self", assignee_user_id=USER)
    assert len(session.added) == 1

    row = SimpleNamespace(
        id=uuid.uuid4(),
        title="T",
        description=None,
        status="open",
        assignee_user_id=OTHER,
        created_by_user_id=USER,
        resource_type=None,
        resource_id=None,
        due_at=None,
        completed_at=None,
        created_at=NOW,
    )
    directory = FakeResult(rows=[(OTHER, "Ravi", "r@example.com", None)])
    out = await collab.list_tasks(
        FakeSession(results=[[row], directory]),
        ORG,
        assignee_user_id=OTHER,
        status="open",
    )
    assert out[0]["assignee"]["name"] == "Ravi"

    fake = SimpleNamespace(
        id=uuid.uuid4(),
        title="old",
        description=None,
        assignee_user_id=None,
        status="open",
        completed_at=None,
    )
    out = await collab.update_task(
        FakeSession(scalars=[fake]),
        ORG,
        fake.id,
        title="new",
        description="d",
        assignee_user_id=OTHER,
        status="done",
    )
    assert out.title == "new" and out.completed_at is not None
    out = await collab.update_task(
        FakeSession(scalars=[fake]), ORG, fake.id, status="open"
    )
    assert out.completed_at is None
    assert await collab.update_task(FakeSession(scalars=[None]), ORG, fake.id) is None


async def test_follows():
    existing = SimpleNamespace(id=uuid.uuid4())
    session = FakeSession(scalars=[existing])
    assert await collab.follow_resource(
        session, ORG, USER, resource_type="agent", resource_id="a1"
    )
    assert session.added == []
    session = FakeSession(scalars=[None])
    assert await collab.follow_resource(
        session, ORG, USER, resource_type="agent", resource_id="a1"
    )
    assert len(session.added) == 1

    session = FakeSession(results=[[]])
    assert await collab.unfollow_resource(
        session, ORG, USER, resource_type="agent", resource_id="a1"
    )
    assert session.commits == 1

    row = SimpleNamespace(
        id=uuid.uuid4(), resource_type="agent", resource_id="a1", created_at=NOW
    )
    out = await collab.list_follows(FakeSession(results=[[row]]), ORG, USER)
    assert out[0]["resource_id"] == "a1"
    ids = [uuid.uuid4()]
    assert (
        await collab._follower_user_ids(FakeSession(results=[ids]), "agent", "a1")
        == ids
    )


async def test_workspace_overview():
    session = FakeSession(scalars=[2, 3, 5, 4, 1, 7], results=[[]])
    out = await collab.workspace_overview(session, ORG, USER)
    assert out["totals"] == {
        "teams": 2,
        "shared_resources": 3,
        "comments": 5,
        "open_tasks": 4,
        "my_open_tasks": 1,
        "unread_notifications": 7,
    }
    assert out["recent_activity"] == []
