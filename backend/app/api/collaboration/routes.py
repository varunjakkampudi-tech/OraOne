"""R9 — Enterprise Team Collaboration API (dashboard, session auth).

Teams, resource-level sharing (ACL), threaded comments + mentions + reactions,
notifications, activity feed, task assignment, and resource follows. All
endpoints are strictly org-scoped via ``OrgContext``.

Implementation split into ``directory``, ``teams``, ``sharing``,
``comments``, ``inbox`` (notifications/activity), ``tasks`` and ``follows``;
this module assembles the router in the original registration order and
re-exports the endpoint functions so existing imports keep working. Route
paths carry their full ``/api/...`` prefix, so neither the sub-routers nor
this aggregator adds one.
"""

from fastapi import APIRouter

from app.api.collaboration import (
    comments,
    directory,
    follows,
    inbox,
    sharing,
    tasks,
    teams,
)
from app.api.collaboration.directory import (
    collab_meta,
    list_org_members,
    workspace_overview,
)
from app.api.collaboration.teams import (
    add_team_member,
    create_team,
    delete_team,
    get_team,
    list_teams,
    remove_team_member,
    update_team,
)
from app.api.collaboration.sharing import (
    list_permissions,
    share_resource,
    unshare_resource,
)
from app.api.collaboration.comments import (
    create_comment,
    list_comments,
    list_reactions,
    resolve_comment,
    toggle_reaction,
)
from app.api.collaboration.inbox import (
    list_activity,
    list_notifications,
    mark_all_read,
    mark_notification_read,
)
from app.api.collaboration.tasks import (
    create_task,
    list_tasks,
    update_task,
)
from app.api.collaboration.follows import (
    follow_resource,
    list_follows,
    unfollow_resource,
)
from app.services import collaboration_service as collab

# No prefix here or on the sub-routers: route paths are already
# absolute (``/api/collab/...``, ``/api/teams``, ...).
router = APIRouter(tags=["collaboration"])
router.include_router(directory.router)
router.include_router(teams.router)
router.include_router(sharing.router)
router.include_router(comments.router)
router.include_router(inbox.router)
router.include_router(tasks.router)
router.include_router(follows.router)

__all__ = [
    "add_team_member",
    "collab",
    "collab_meta",
    "create_comment",
    "create_task",
    "create_team",
    "delete_team",
    "follow_resource",
    "get_team",
    "list_activity",
    "list_comments",
    "list_follows",
    "list_notifications",
    "list_org_members",
    "list_permissions",
    "list_reactions",
    "list_tasks",
    "list_teams",
    "mark_all_read",
    "mark_notification_read",
    "remove_team_member",
    "resolve_comment",
    "router",
    "share_resource",
    "toggle_reaction",
    "unfollow_resource",
    "unshare_resource",
    "update_task",
    "update_team",
    "workspace_overview",
]
