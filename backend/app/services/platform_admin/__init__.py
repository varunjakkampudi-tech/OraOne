"""Platform-admin analytics & operations service (Super Admin Control Center).

Every function here reads/writes **across all tenants** — it is only ever
reached through the :func:`app.api.super_admin.deps.get_platform_admin`
dependency, except ``record_backup_status``, which the host backup
scripts also reach through the token-authenticated internal endpoint
(fail-closed when no recording token is configured). Functions are defensive: a missing table or unexpected row shape
degrades to a safe empty/zero result rather than 500-ing the whole console.

Where a metric can be derived from real data (counts, recent-window rates) it
is. Host-level metrics (CPU/RAM/disk) use ``psutil`` when installed and are
otherwise reported as ``None`` so the UI can show "—" instead of a fake value.

The implementation lives in this package's modules (common, overview,
customers, records, billing, operations, flags, secrets, resources); this
package re-exports its names so existing imports keep working.
"""

from __future__ import annotations

from app.services.platform_admin.backup_records import (
    backup_record_summary,
    recent_backup_records,
    record_backup_status,
)
from app.services.platform_admin.billing import (
    InvoiceUnavailable,
    billing,
    export_invoices_csv,
    get_invoice_detail,
    list_invoices,
    usage,
)
from app.services.platform_admin.automation_runs import (
    AutomationRunUnavailable,
    get_automation_run,
    list_automation_runs,
)
from app.services.platform_admin.cohorts import cohort_analytics
from app.services.platform_admin.console import console_health
from app.services.platform_admin.common import (
    _HAS_PSUTIL,
    _count,
    _enum_val,
    _host_metrics,
    _mrr_cents,
    _now,
    _platform_health,
    log,
    psutil,
)
from app.services.platform_admin.customers import customer_detail, customers
from app.services.platform_admin.flags import (
    _DEFAULT_FLAGS,
    list_feature_flags,
    set_feature_flag,
)
from app.services.platform_admin.operations import (
    SecurityEventNotFound,
    SecurityEventTransitionError,
    SecurityEventUnavailable,
    acknowledge_security_event,
    get_security_event_detail,
    infrastructure,
    releases,
    resolve_security_event,
    security,
    security_event_dict,
)
from app.services.platform_admin.overview import (
    _ACTIVITY_LABELS,
    _label_for,
    activity,
    overview,
)
from app.services.platform_admin.records import audit_logs, conversations
from app.services.platform_admin.resources import list_resource
from app.services.platform_admin.support import (
    SLA_STATES,
    SupportTicketAssigneeError,
    SupportTicketNotFound,
    SupportTicketReplyError,
    SupportTicketTransitionError,
    assign_support_ticket,
    create_support_ticket_reply,
    list_support_ticket_replies,
    support_ticket_dict,
    support_ticket_reply_dict,
    support_ticket_sla_condition,
    transition_support_ticket,
)
from app.services.platform_admin.user_controls import (
    PlatformUserControlError,
    PlatformUserNotFound,
    can_control_user,
    controllable_platform_user,
    platform_user_detail,
    platform_user_dict,
    set_platform_user_status,
)
from app.services.platform_admin.voice_latency import (
    VoiceLatencyUnavailable,
    voice_turn_latency,
)
from app.services.platform_admin.secrets import (
    _SECRET_CATALOG,
    _mask,
    secrets_inventory,
)

__all__ = [
    "_ACTIVITY_LABELS",
    "_DEFAULT_FLAGS",
    "_HAS_PSUTIL",
    "_SECRET_CATALOG",
    "_count",
    "_enum_val",
    "_host_metrics",
    "_label_for",
    "_mask",
    "_mrr_cents",
    "_now",
    "_platform_health",
    "PlatformUserControlError",
    "PlatformUserNotFound",
    "SLA_STATES",
    "SecurityEventNotFound",
    "SecurityEventTransitionError",
    "SecurityEventUnavailable",
    "SupportTicketAssigneeError",
    "SupportTicketNotFound",
    "SupportTicketReplyError",
    "SupportTicketTransitionError",
    "AutomationRunUnavailable",
    "acknowledge_security_event",
    "activity",
    "get_automation_run",
    "get_security_event_detail",
    "list_automation_runs",
    "assign_support_ticket",
    "create_support_ticket_reply",
    "list_support_ticket_replies",
    "audit_logs",
    "backup_record_summary",
    "InvoiceUnavailable",
    "billing",
    "export_invoices_csv",
    "get_invoice_detail",
    "list_invoices",
    "can_control_user",
    "cohort_analytics",
    "controllable_platform_user",
    "console_health",
    "conversations",
    "customer_detail",
    "customers",
    "infrastructure",
    "list_feature_flags",
    "list_resource",
    "log",
    "overview",
    "platform_user_detail",
    "platform_user_dict",
    "psutil",
    "set_platform_user_status",
    "recent_backup_records",
    "record_backup_status",
    "releases",
    "resolve_security_event",
    "secrets_inventory",
    "security",
    "security_event_dict",
    "set_feature_flag",
    "support_ticket_dict",
    "support_ticket_reply_dict",
    "support_ticket_sla_condition",
    "transition_support_ticket",
    "usage",
    "VoiceLatencyUnavailable",
    "voice_turn_latency",
]
