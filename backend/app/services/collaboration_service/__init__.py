"""R9 — Collaboration service.

Org-scoped business logic for teams, resource-level sharing (ACL), threaded
comments + mentions + reactions, notifications, the activity feed, task
assignment, and resource follows. Every function takes an explicit
``organization_id`` and never trusts client-supplied tenant data.

Implementation lives in this package's modules; this package re-exports
every name the former single module exposed so existing imports keep working.
"""

from __future__ import annotations

from app.services.collaboration_service.common import (
    _utcnow,
    _user_directory,
)
from app.services.collaboration_service.teams import (
    list_teams,
    create_team,
    get_team,
    update_team,
    delete_team,
    add_team_member,
    remove_team_member,
    _team_ids_for_user,
)
from app.services.collaboration_service.sharing import (
    share_resource,
    unshare_resource,
    list_permissions,
    effective_permission,
)
from app.services.collaboration_service.comments import (
    list_comments,
    create_comment,
    resolve_comment,
    toggle_reaction,
    list_reactions,
)
from app.services.collaboration_service.notifications import (
    notify,
    list_notifications,
    unread_count,
    mark_notification_read,
    mark_all_read,
)
from app.services.collaboration_service.activity import (
    log_activity,
    list_activity,
)
from app.services.collaboration_service.tasks import (
    create_task,
    list_tasks,
    update_task,
)
from app.services.collaboration_service.follows import (
    follow_resource,
    unfollow_resource,
    list_follows,
    _follower_user_ids,
)
from app.services.collaboration_service.overview import (
    workspace_overview,
)

__all__ = [
    "_utcnow",
    "_user_directory",
    "list_teams",
    "create_team",
    "get_team",
    "update_team",
    "delete_team",
    "add_team_member",
    "remove_team_member",
    "_team_ids_for_user",
    "share_resource",
    "unshare_resource",
    "list_permissions",
    "effective_permission",
    "list_comments",
    "create_comment",
    "resolve_comment",
    "toggle_reaction",
    "list_reactions",
    "notify",
    "list_notifications",
    "unread_count",
    "mark_notification_read",
    "mark_all_read",
    "log_activity",
    "list_activity",
    "create_task",
    "list_tasks",
    "update_task",
    "follow_resource",
    "unfollow_resource",
    "list_follows",
    "_follower_user_ids",
    "workspace_overview",
]
