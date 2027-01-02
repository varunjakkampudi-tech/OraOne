"""Super Admin Control Center API (platform-scoped).

Every endpoint is gated by :func:`get_platform_admin` (platform role
``super_admin`` or ``admin``, re-checked server-side on every request) and
therefore reads across all tenants. Sensitive reads are audited; writes are
the product, entitlement and feature-flag PATCH endpoints and the
security-event acknowledge/resolve endpoints below. Secrets are
exposed **masked and read-only** — plaintext never leaves the server.

Implementation split into ``helpers`` (audit), ``dashboard``, ``customers``
(customers/users/support inbox), ``operations``, ``controls`` (feature
flags/products/entitlements/secrets/resources), ``intelligence`` and
``copilot`` (search/copilot/reports); this module assembles the router in
the original registration order and re-exports the endpoint functions and
schemas so existing imports keep working.
"""

from fastapi import APIRouter

from app.api.super_admin import (
    controls,
    copilot,
    customers,
    dashboard,
    intelligence,
    operations,
    voice_latency,
)
from app.api.super_admin.helpers import _audit
from app.api.super_admin.dashboard import (
    get_activity,
    get_overview,
    whoami,
)
from app.api.super_admin.customers import (
    get_administrators,
    get_contact_submissions,
    get_customer_detail,
    get_customers,
    get_users,
)
from app.api.super_admin.operations import (
    get_analytics_cohorts,
    get_audit_logs,
    get_backup_status,
    get_billing,
    get_console_health,
    get_conversations,
    get_infrastructure,
    get_releases,
    get_security,
    get_usage,
    post_security_event_acknowledge,
    post_security_event_resolve,
)
from app.api.super_admin.controls import (
    FeatureFlagPatch,
    get_authz_metrics,
    get_customer_entitlements,
    get_entitlements_overview,
    get_feature_flags,
    get_products,
    get_resource,
    get_secrets,
    OrgEntitlementPatch,
    patch_customer_entitlement,
    patch_feature_flag,
    patch_product,
    ProductPatch,
)
from app.api.super_admin.intelligence import (
    get_benchmarking,
    get_compliance,
    get_cost_optimization,
    get_fraud,
    get_health_monitor,
    get_quality,
    get_self_improvement,
    get_tenant_isolation,
)
from app.api.super_admin.copilot import (
    CopilotAsk,
    generate_report,
    ora_copilot,
    universal_search,
)
from app.api.super_admin.voice_latency import get_voice_latency
from app.services import entitlements as ent
from app.services import platform_admin as svc
from app.services import platform_assistant as assistant
from app.services import platform_intelligence as intel

# No prefix here: the sub-routers carry ``/api/super-admin`` and this
# FastAPI version applies an including router's prefix to included
# routes, which would double it.
router = APIRouter(tags=["super-admin"])
router.include_router(dashboard.router)
router.include_router(customers.router)
router.include_router(operations.router)
router.include_router(operations.internal_router)
router.include_router(controls.router)
router.include_router(intelligence.router)
router.include_router(copilot.router)
router.include_router(voice_latency.router)

__all__ = [
    "_audit",
    "assistant",
    "CopilotAsk",
    "ent",
    "FeatureFlagPatch",
    "generate_report",
    "get_activity",
    "get_analytics_cohorts",
    "get_administrators",
    "get_audit_logs",
    "get_backup_status",
    "get_authz_metrics",
    "get_benchmarking",
    "get_billing",
    "get_console_health",
    "get_compliance",
    "get_contact_submissions",
    "get_conversations",
    "get_cost_optimization",
    "get_customer_detail",
    "get_customer_entitlements",
    "get_customers",
    "get_entitlements_overview",
    "get_feature_flags",
    "get_fraud",
    "get_health_monitor",
    "get_infrastructure",
    "get_overview",
    "get_products",
    "get_quality",
    "get_releases",
    "get_resource",
    "get_secrets",
    "get_security",
    "get_self_improvement",
    "get_tenant_isolation",
    "get_usage",
    "get_voice_latency",
    "get_users",
    "intel",
    "ora_copilot",
    "OrgEntitlementPatch",
    "patch_customer_entitlement",
    "patch_feature_flag",
    "patch_product",
    "post_security_event_acknowledge",
    "post_security_event_resolve",
    "ProductPatch",
    "router",
    "svc",
    "universal_search",
    "whoami",
]
