"""Marketplace/super-admin/collaboration split: ownership + route pins."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.collaboration import (
    comments,
    directory,
    follows,
    inbox,
    sharing,
    tasks,
    teams,
)
from app.api.collaboration import routes as collaboration_routes
from app.api.marketplace import helpers as marketplace_helpers
from app.api.marketplace import installations, listings, reviews
from app.api.marketplace import routes as marketplace_routes
from app.api.marketplace import schemas as marketplace_schemas
from app.api.super_admin import (
    controls,
    copilot,
    customers,
    dashboard,
    intelligence,
    operations,
    voice_latency,
)
from app.api.super_admin import helpers as super_admin_helpers
from app.api.super_admin import routes as super_admin_routes

EXPECTED_MARKETPLACE_ROUTES = [
    ({"GET"}, "/api/marketplace/categories", "list_categories"),
    ({"GET"}, "/api/marketplace/listings", "list_listings"),
    ({"GET"}, "/api/marketplace/listings/{slug}", "get_listing"),
    ({"GET"}, "/api/marketplace/installations", "list_installations"),
    ({"POST"}, "/api/marketplace/listings/{slug}/install", "install_listing"),
    (
        {"DELETE"},
        "/api/marketplace/installations/{installation_id}",
        "uninstall_listing",
    ),
    ({"GET"}, "/api/marketplace/listings/{slug}/reviews", "list_reviews"),
    ({"PUT"}, "/api/marketplace/listings/{slug}/reviews", "upsert_review"),
    ({"DELETE"}, "/api/marketplace/listings/{slug}/reviews", "delete_review"),
]

EXPECTED_SUPER_ADMIN_ROUTES = [
    ({"GET"}, "/api/super-admin/me", "whoami"),
    ({"GET"}, "/api/super-admin/overview", "get_overview"),
    ({"GET"}, "/api/super-admin/activity", "get_activity"),
    ({"GET"}, "/api/super-admin/customers", "get_customers"),
    ({"GET"}, "/api/super-admin/customers/{org_id}", "get_customer_detail"),
    ({"GET"}, "/api/super-admin/users", "get_users"),
    ({"GET"}, "/api/super-admin/users/{user_id}", "get_platform_user_detail"),
    ({"GET"}, "/api/super-admin/administrators", "get_administrators"),
    (
        {"POST"},
        "/api/super-admin/users/{user_id}/suspend",
        "post_platform_user_suspend",
    ),
    (
        {"POST"},
        "/api/super-admin/users/{user_id}/reactivate",
        "post_platform_user_reactivate",
    ),
    (
        {"POST"},
        "/api/super-admin/users/{user_id}/sign-out",
        "post_platform_user_sign_out",
    ),
    ({"POST"}, "/api/super-admin/users/{user_id}/role", "post_platform_user_role"),
    ({"GET"}, "/api/super-admin/contact-submissions", "get_contact_submissions"),
    (
        {"POST"},
        "/api/super-admin/contact-submissions/{ticket_id}/start",
        "post_support_ticket_start",
    ),
    (
        {"POST"},
        "/api/super-admin/contact-submissions/{ticket_id}/resolve",
        "post_support_ticket_resolve",
    ),
    (
        {"POST"},
        "/api/super-admin/contact-submissions/{ticket_id}/reopen",
        "post_support_ticket_reopen",
    ),
    (
        {"POST"},
        "/api/super-admin/contact-submissions/{ticket_id}/assign",
        "post_support_ticket_assign",
    ),
    (
        {"GET"},
        "/api/super-admin/contact-submissions/{ticket_id}/replies",
        "get_support_ticket_replies",
    ),
    (
        {"POST"},
        "/api/super-admin/contact-submissions/{ticket_id}/replies",
        "post_support_ticket_reply",
    ),
    ({"GET"}, "/api/super-admin/conversations", "get_conversations"),
    ({"GET"}, "/api/super-admin/audit-logs", "get_audit_logs"),
    ({"GET"}, "/api/super-admin/billing", "get_billing"),
    ({"GET"}, "/api/super-admin/invoices", "get_invoices"),
    ({"GET"}, "/api/super-admin/invoices/export.csv", "get_invoices_export"),
    (
        {"GET"},
        "/api/super-admin/invoices/{invoice_id}",
        "get_invoice_detail",
    ),
    (
        {"GET"},
        "/api/super-admin/analytics/cohorts",
        "get_analytics_cohorts",
    ),
    ({"GET"}, "/api/super-admin/automation/runs", "get_automation_runs"),
    (
        {"GET"},
        "/api/super-admin/automation/runs/{run_id}",
        "get_automation_run_detail",
    ),
    ({"GET"}, "/api/super-admin/usage", "get_usage"),
    ({"GET"}, "/api/super-admin/security", "get_security"),
    (
        {"GET"},
        "/api/super-admin/security/events/{event_id}",
        "get_security_event_detail",
    ),
    (
        {"POST"},
        "/api/super-admin/security/events/{event_id}/acknowledge",
        "post_security_event_acknowledge",
    ),
    (
        {"POST"},
        "/api/super-admin/security/events/{event_id}/resolve",
        "post_security_event_resolve",
    ),
    ({"GET"}, "/api/super-admin/infrastructure", "get_infrastructure"),
    ({"GET"}, "/api/super-admin/releases", "get_releases"),
    ({"GET"}, "/api/super-admin/legal", "get_legal"),
    ({"GET"}, "/api/super-admin/legal/{document}", "get_legal_document"),
    ({"GET"}, "/api/super-admin/retention", "get_retention"),
    ({"GET"}, "/api/super-admin/privacy-requests", "get_privacy_requests"),
    ({"POST"}, "/api/super-admin/privacy-requests", "post_privacy_request"),
    (
        {"POST"},
        "/api/super-admin/privacy-requests/{request_id}/start-verification",
        "post_privacy_request_start_verification",
    ),
    (
        {"POST"},
        "/api/super-admin/privacy-requests/{request_id}/mark-verified",
        "post_privacy_request_mark_verified",
    ),
    (
        {"POST"},
        "/api/super-admin/privacy-requests/{request_id}/complete",
        "post_privacy_request_complete",
    ),
    (
        {"POST"},
        "/api/super-admin/privacy-requests/{request_id}/reject",
        "post_privacy_request_reject",
    ),
    (
        {"POST"},
        "/api/super-admin/privacy-requests/{request_id}/reopen",
        "post_privacy_request_reopen",
    ),
    (
        {"POST"},
        "/api/super-admin/privacy-requests/{request_id}/assign",
        "post_privacy_request_assign",
    ),
    ({"GET"}, "/api/super-admin/slo", "get_slo"),
    ({"GET"}, "/api/super-admin/console-health", "get_console_health"),
    ({"GET"}, "/api/super-admin/backup-status", "get_backup_status"),
    ({"POST"}, "/api/super-admin/backup-status", "post_backup_status_admin"),
    ({"GET"}, "/api/super-admin/alerts", "get_alerts"),
    (
        {"POST"},
        "/api/super-admin/alerts/evaluate-error-rate",
        "post_evaluate_error_rate",
    ),
    (
        {"POST"},
        "/api/super-admin/alerts/evaluate-latency",
        "post_evaluate_latency",
    ),
    (
        {"POST"},
        "/api/super-admin/alerts/evaluate-stale-signals",
        "post_evaluate_stale_signals",
    ),
    ({"POST"}, "/api/super-admin/alerts/evaluate-all", "post_evaluate_all_alerts"),
    ({"GET"}, "/api/super-admin/feature-flags", "get_feature_flags"),
    ({"PATCH"}, "/api/super-admin/feature-flags/{key}", "patch_feature_flag"),
    ({"GET"}, "/api/super-admin/products", "get_products"),
    ({"GET"}, "/api/super-admin/entitlements/overview", "get_entitlements_overview"),
    ({"GET"}, "/api/super-admin/authz-metrics", "get_authz_metrics"),
    ({"PATCH"}, "/api/super-admin/products/{key}", "patch_product"),
    (
        {"GET"},
        "/api/super-admin/customers/{organization_id}/entitlements",
        "get_customer_entitlements",
    ),
    (
        {"PATCH"},
        "/api/super-admin/customers/{organization_id}/entitlements/{product_key}",
        "patch_customer_entitlement",
    ),
    ({"GET"}, "/api/super-admin/secrets", "get_secrets"),
    ({"GET"}, "/api/super-admin/resources/{kind}", "get_resource"),
    ({"GET"}, "/api/super-admin/cost-optimization", "get_cost_optimization"),
    ({"GET"}, "/api/super-admin/quality", "get_quality"),
    ({"GET"}, "/api/super-admin/self-improvement", "get_self_improvement"),
    ({"GET"}, "/api/super-admin/benchmarking", "get_benchmarking"),
    ({"GET"}, "/api/super-admin/health-monitor", "get_health_monitor"),
    ({"GET"}, "/api/super-admin/fraud", "get_fraud"),
    ({"GET"}, "/api/super-admin/compliance", "get_compliance"),
    ({"GET"}, "/api/super-admin/tenant-isolation", "get_tenant_isolation"),
    ({"GET"}, "/api/super-admin/search", "universal_search"),
    ({"POST"}, "/api/super-admin/copilot", "ora_copilot"),
    ({"GET"}, "/api/super-admin/reports/{period}", "generate_report"),
    ({"GET"}, "/api/super-admin/voice/latency", "get_voice_latency"),
]

EXPECTED_COLLABORATION_ROUTES = [
    ({"GET"}, "/api/collab/meta", "collab_meta"),
    ({"GET"}, "/api/collab/members", "list_org_members"),
    ({"GET"}, "/api/collab/workspace", "workspace_overview"),
    ({"GET"}, "/api/teams", "list_teams"),
    ({"POST"}, "/api/teams", "create_team"),
    ({"GET"}, "/api/teams/{team_id}", "get_team"),
    ({"PUT"}, "/api/teams/{team_id}", "update_team"),
    ({"DELETE"}, "/api/teams/{team_id}", "delete_team"),
    ({"POST"}, "/api/teams/{team_id}/members", "add_team_member"),
    ({"DELETE"}, "/api/teams/{team_id}/members/{member_id}", "remove_team_member"),
    ({"POST"}, "/api/collab/share", "share_resource"),
    ({"DELETE"}, "/api/collab/share/{grant_id}", "unshare_resource"),
    ({"GET"}, "/api/collab/permissions", "list_permissions"),
    ({"GET"}, "/api/collab/comments", "list_comments"),
    ({"POST"}, "/api/collab/comments", "create_comment"),
    ({"POST"}, "/api/collab/comments/{comment_id}/resolve", "resolve_comment"),
    ({"GET"}, "/api/collab/reactions", "list_reactions"),
    ({"POST"}, "/api/collab/reactions", "toggle_reaction"),
    ({"GET"}, "/api/notifications", "list_notifications"),
    ({"PUT"}, "/api/notifications/{notif_id}/read", "mark_notification_read"),
    ({"POST"}, "/api/notifications/read-all", "mark_all_read"),
    ({"GET"}, "/api/activity", "list_activity"),
    ({"GET"}, "/api/tasks", "list_tasks"),
    ({"POST"}, "/api/tasks", "create_task"),
    ({"PUT"}, "/api/tasks/{task_id}", "update_task"),
    ({"GET"}, "/api/follow", "list_follows"),
    ({"POST"}, "/api/follow", "follow_resource"),
    ({"DELETE"}, "/api/follow", "unfollow_resource"),
]


def _inventory(*modules) -> list:
    return [
        (set(route.methods or []) - {"HEAD"}, route.path, route.endpoint.__name__)
        for module in modules
        for route in module.router.routes
        if hasattr(route, "path")
    ]


def _openapi_paths(router) -> set:
    app = FastAPI()
    app.include_router(router)
    return set(TestClient(app).get("/openapi.json").json()["paths"])


def test_marketplace_endpoint_ownership() -> None:
    assert listings.list_listings.__module__ == "app.api.marketplace.listings"
    assert installations.install_listing.__module__ == (
        "app.api.marketplace.installations"
    )
    assert reviews.upsert_review.__module__ == "app.api.marketplace.reviews"
    assert marketplace_helpers._integration_states.__module__ == (
        "app.api.marketplace.helpers"
    )
    assert marketplace_schemas.ReviewCreate.__module__ == (
        "app.api.marketplace.schemas"
    )
    # Re-exports keep old imports working.
    assert marketplace_routes.install_listing is installations.install_listing
    assert marketplace_routes.list_reviews is reviews.list_reviews
    assert marketplace_routes.ReviewCreate is marketplace_schemas.ReviewCreate
    assert marketplace_routes._author_name is marketplace_helpers._author_name
    assert (
        marketplace_routes._integration_states
        is marketplace_helpers._integration_states
    )


def test_marketplace_route_inventory_and_order_unchanged() -> None:
    assert _inventory(listings, installations, reviews) == EXPECTED_MARKETPLACE_ROUTES
    # Aggregator must not double the /api/marketplace prefix.
    assert _openapi_paths(marketplace_routes.router) == {
        path for _, path, _ in EXPECTED_MARKETPLACE_ROUTES
    }


def test_super_admin_endpoint_ownership() -> None:
    assert dashboard.whoami.__module__ == "app.api.super_admin.dashboard"
    assert customers.get_users.__module__ == "app.api.super_admin.customers"
    assert operations.get_billing.__module__ == "app.api.super_admin.operations"
    assert controls.patch_product.__module__ == "app.api.super_admin.controls"
    assert intelligence.get_fraud.__module__ == "app.api.super_admin.intelligence"
    assert copilot.ora_copilot.__module__ == "app.api.super_admin.copilot"
    assert voice_latency.get_voice_latency.__module__ == (
        "app.api.super_admin.voice_latency"
    )
    assert super_admin_helpers._audit.__module__ == "app.api.super_admin.helpers"
    # Re-exports keep old imports working.
    assert super_admin_routes.whoami is dashboard.whoami
    assert super_admin_routes.patch_product is controls.patch_product
    assert super_admin_routes.ProductPatch is controls.ProductPatch
    assert super_admin_routes.ora_copilot is copilot.ora_copilot
    assert super_admin_routes.get_voice_latency is voice_latency.get_voice_latency
    assert super_admin_routes._audit is super_admin_helpers._audit


def test_super_admin_route_inventory_and_order_unchanged() -> None:
    assert (
        _inventory(
            dashboard,
            customers,
            operations,
            controls,
            intelligence,
            copilot,
            voice_latency,
        )
        == EXPECTED_SUPER_ADMIN_ROUTES
    )
    # Aggregator must not double the /api/super-admin prefix. The one
    # non-super-admin path is the token-authenticated host recording
    # endpoint for backup status.
    assert _openapi_paths(super_admin_routes.router) == {
        path for _, path, _ in EXPECTED_SUPER_ADMIN_ROUTES
    } | {"/api/internal/backup-status"}


def test_collaboration_endpoint_ownership() -> None:
    assert directory.collab_meta.__module__ == "app.api.collaboration.directory"
    assert teams.create_team.__module__ == "app.api.collaboration.teams"
    assert sharing.share_resource.__module__ == "app.api.collaboration.sharing"
    assert comments.create_comment.__module__ == "app.api.collaboration.comments"
    assert inbox.mark_all_read.__module__ == "app.api.collaboration.inbox"
    assert tasks.create_task.__module__ == "app.api.collaboration.tasks"
    assert follows.follow_resource.__module__ == "app.api.collaboration.follows"
    # Re-exports keep old imports working.
    assert collaboration_routes.share_resource is sharing.share_resource
    assert collaboration_routes.create_team is teams.create_team
    assert collaboration_routes.list_tasks is tasks.list_tasks


def test_collaboration_route_inventory_and_order_unchanged() -> None:
    assert (
        _inventory(directory, teams, sharing, comments, inbox, tasks, follows)
        == EXPECTED_COLLABORATION_ROUTES
    )
    # Paths are absolute; the aggregator must not add any prefix.
    assert _openapi_paths(collaboration_routes.router) == {
        path for _, path, _ in EXPECTED_COLLABORATION_ROUTES
    }
