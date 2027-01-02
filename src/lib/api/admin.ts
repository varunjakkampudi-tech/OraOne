import { apiRequest } from "./client";

// Platform administration ("super-admin") API. Every endpoint below is gated
// server-side on the account's platform role being super_admin or admin
// (backend/app/api/super_admin/deps.py); the browser only displays what the
// server returns and never decides access on its own. Configuration
// (/admin/config, super_admin only), analytics, logs and beta flags have
// their own helper modules.

/** Platform roles the backend allows into the admin console. */
export function isPlatformAdminRole(platformRole: string | undefined | null): boolean {
  return platformRole === "super_admin" || platformRole === "admin";
}

export type AdminOverview = {
  customers: {
    total: number;
    active: number;
    enterprise: number;
    trial: number;
    new_signups_7d: number;
  };
  revenue: { mrr: number; arr: number; monthly_revenue: number; currency: string };
  live: {
    online_users: number;
    concurrent_chats: number;
    api_requests_per_sec: number;
    llm_tokens_24h: number;
  };
  reliability: {
    error_rate: number;
    success_rate: number;
    webhook_success: number | null;
    api_errors_24h: number;
    scope: string;
    api_requests_24h: number;
  };
  counts: Record<string, number>;
  storage: { bytes: number; gb: number };
  system: { cpu: number | null; ram: number | null; disk: number | null; source: string };
  health: { status: string; error_rate: number };
  generated_at: string;
};

export function getAdminOverview() {
  return apiRequest<AdminOverview>("/super-admin/overview");
}

export type AdminOrganization = {
  id: string;
  name: string;
  slug: string;
  plan: string | null;
  owner_email: string | null;
  members: number;
  agents: number;
  conversations: number;
  subscription_status: string | null;
  logo_url: string | null;
  created_at: string | null;
};

export type AdminOrganizationList = {
  items: AdminOrganization[];
  total: number;
  limit: number;
  offset: number;
};

export function listAdminOrganizations(limit = 100, offset = 0) {
  return apiRequest<AdminOrganizationList>(
    `/super-admin/customers?limit=${limit}&offset=${offset}`,
  );
}

export type AdminOrganizationDetail = {
  id: string;
  name: string;
  slug: string;
  plan: string | null;
  created_at: string | null;
  owner: { email: string; full_name: string | null; last_login_at: string | null } | null;
  counts: Record<string, number>;
  members: { email: string; full_name: string | null; role: string; status: string }[];
  recent_conversations: {
    id: string;
    channel: string | null;
    status: string | null;
    customer_name: string | null;
    started_at: string | null;
  }[];
  usage: { metric: string; value: number }[];
};

export function getAdminOrganization(organizationId: string) {
  return apiRequest<AdminOrganizationDetail>(
    `/super-admin/customers/${encodeURIComponent(organizationId)}`,
  );
}

export type AdminAuditEvent = {
  id: string;
  action: string | null;
  resource: string | null;
  resource_id: string | null;
  created_at: string | null;
  organization_name: string | null;
  actor_email: string | null;
};

export function listAdminAuditLogs(limit = 100) {
  return apiRequest<AdminAuditEvent[]>(`/super-admin/audit-logs?limit=${limit}`);
}

export type AdminUsage = {
  totals: { metric: string; value: number }[];
  top_organizations: { name: string; value: number }[];
};

export function getAdminUsage() {
  return apiRequest<AdminUsage>("/super-admin/usage");
}

export type AdminBilling = {
  mrr: number;
  arr: number;
  active_subscriptions: number;
  total_subscriptions: number;
  churn_rate: number;
  by_status: { status: string | null; count: number }[];
  by_plan: { plan: string | null; count: number }[];
  invoices_by_status: { status: string | null; count: number }[];
  billing_note: string;
};

export function getAdminBilling() {
  return apiRequest<AdminBilling>("/super-admin/billing");
}

/** Operator triage state of a security event (open → acknowledged → resolved). */
export type AdminSecurityEventStatus = "open" | "acknowledged" | "resolved";

export type AdminSecurityEvent = {
  id: string;
  severity: string | null;
  event_type: string | null;
  title: string | null;
  ip_address: string | null;
  created_at: string | null;
  organization_name: string | null;
  status: AdminSecurityEventStatus;
  acknowledged_at: string | null;
  resolved_at: string | null;
  resolution_note: string | null;
};

export type AdminSecurity = {
  security_score: number;
  by_severity: { severity: string | null; count: number }[];
  by_type: { type: string | null; count: number }[];
  by_status: { status: AdminSecurityEventStatus; count: number }[];
  status_filter: AdminSecurityEventStatus | null;
  recent: AdminSecurityEvent[];
};

export function getAdminSecurity(status?: AdminSecurityEventStatus) {
  return apiRequest<AdminSecurity>(
    status ? `/super-admin/security?status=${status}` : "/super-admin/security",
  );
}

/**
 * One security event in detail. Safe fields only: the server never
 * returns the event's free-form description or metadata, which are
 * detection detail that can carry payload content.
 */
export type AdminSecurityEventDetail = {
  generated_at: string;
  event: AdminSecurityEvent & {
    organization_id: string | null;
    user_id: string | null;
    user_agent: string | null;
    updated_at: string | null;
    acknowledged_by_user_id: string | null;
    resolved_by_user_id: string | null;
  };
  note: string;
};

export function getAdminSecurityEvent(eventId: string) {
  return apiRequest<AdminSecurityEventDetail>(
    `/super-admin/security/events/${encodeURIComponent(eventId)}`,
  );
}

/**
 * Acknowledge an open security event. The server re-checks the platform
 * role and the state machine; repeating the move answers
 * `changed: false` with the original acknowledgement preserved.
 */
export function acknowledgeAdminSecurityEvent(eventId: string) {
  return apiRequest<{ event: AdminSecurityEvent; changed: boolean }>(
    `/super-admin/security/events/${encodeURIComponent(eventId)}/acknowledge`,
    { method: "POST", body: {} },
  );
}

/** Resolve an acknowledged security event, with an optional operator note. */
export function resolveAdminSecurityEvent(eventId: string, note?: string) {
  return apiRequest<{ event: AdminSecurityEvent; changed: boolean }>(
    `/super-admin/security/events/${encodeURIComponent(eventId)}/resolve`,
    { method: "POST", body: note ? { note } : {} },
  );
}

// Background-worker liveness from recorded heartbeats. "never_seen"
// and "stale" are honest unknown/down states, never operational.
export type AdminWorkerStatus = {
  status: string; // alive | stale | never_seen
  note: string;
  heartbeat_interval_seconds: number;
  stale_after_seconds: number;
  alive_count: number;
  stale_count: number;
  last_seen_at: string | null;
  last_seen_age_seconds: number | null;
  workers: {
    worker_name: string;
    hostname: string;
    pid: number;
    version: string | null;
    started_at: string | null;
    last_seen_at: string;
    age_seconds: number;
    state: string; // alive | stale
    heartbeat_count: number;
  }[];
};

export type AdminInfrastructure = {
  services: {
    name: string;
    category: string;
    status: string;
    latency_ms: number | null;
    detail: string | null;
  }[];
  summary: {
    total: number;
    operational: number;
    down: number;
    probed: number;
    unknown: number;
    not_configured: number;
    stale: number;
  };
  host: { cpu: number | null; ram: number | null; disk: number | null; source: string };
  note: string;
  worker: AdminWorkerStatus;
};

export function getAdminInfrastructure() {
  return apiRequest<AdminInfrastructure>("/super-admin/infrastructure");
}

export type AdminProduct = {
  id: string;
  key: string;
  slug: string;
  name: string;
  display_name: string | null;
  description: string;
  status: string;
  visibility: string;
  version: string | null;
  default_enabled: boolean;
  updated_at: string | null;
};

export function listAdminProducts() {
  return apiRequest<AdminProduct[]>("/super-admin/products");
}

/** Fields PATCH /super-admin/products/{key} accepts (all optional). */
export type AdminProductPatch = {
  status?: string;
  visibility?: string;
  version?: string;
  release_notes?: string;
  default_enabled?: boolean;
  display_name?: string;
  description?: string;
  reason?: string;
};

/**
 * Update a product's registry state. The server re-checks the platform role
 * and validates status/visibility; it answers with before/after snapshots,
 * so callers display the returned `after`, never an assumed success.
 */
export function patchAdminProduct(key: string, patch: AdminProductPatch) {
  return apiRequest<{ before: AdminProduct; after: AdminProduct }>(
    `/super-admin/products/${encodeURIComponent(key)}`,
    { method: "PATCH", body: patch },
  );
}

export type AdminEntitlementsOverview = {
  total_orgs: number;
  products: {
    key: string;
    name: string;
    status: string;
    version: string | null;
    default_enabled: boolean;
    total_orgs: number;
    enabled_orgs: number;
    disabled_orgs: number;
    overrides: number;
    overrides_enabled: number;
    overrides_disabled: number;
  }[];
};

export function getAdminEntitlementsOverview() {
  return apiRequest<AdminEntitlementsOverview>("/super-admin/entitlements/overview");
}

/** One product's effective access for one organization, resolved server-side. */
export type AdminOrgEntitlement = AdminProduct & {
  enabled: boolean;
  has_override: boolean;
  override_enabled: boolean | null;
  maintenance: boolean;
  coming_soon: boolean;
  beta: boolean;
  preview: boolean;
  deprecated: boolean;
};

export function listAdminOrgEntitlements(organizationId: string) {
  return apiRequest<AdminOrgEntitlement[]>(
    `/super-admin/customers/${encodeURIComponent(organizationId)}/entitlements`,
  );
}

export type AdminOrgEntitlementResult = {
  organization_id: string;
  product_key: string;
  enabled: boolean;
  before: { product_key: string; enabled: boolean } | null;
  after: { product_key: string; enabled: boolean };
};

/**
 * Set an organization's explicit entitlement override for a product. The
 * server re-checks the platform role and audits before/after; effective
 * access can still be blocked by product status (e.g. maintenance), which
 * the per-organization list above reports.
 */
export function patchAdminOrgEntitlement(
  organizationId: string,
  productKey: string,
  enabled: boolean,
  reason?: string,
) {
  return apiRequest<AdminOrgEntitlementResult>(
    `/super-admin/customers/${encodeURIComponent(organizationId)}/entitlements/${encodeURIComponent(productKey)}`,
    { method: "PATCH", body: { enabled, ...(reason ? { reason } : {}) } },
  );
}

export type AdminGlobalFlag = {
  id: string | null;
  key: string;
  label: string;
  description: string;
  enabled: boolean;
  rollout_percentage: number;
  environment: string;
};

export function listAdminGlobalFlags() {
  return apiRequest<AdminGlobalFlag[]>("/super-admin/feature-flags");
}

/**
 * Update a global feature flag. The server re-checks the platform role,
 * clamps rollout to 0–100 and answers with the stored values.
 */
export function patchAdminGlobalFlag(
  key: string,
  patch: { enabled?: boolean; rollout_percentage?: number },
) {
  return apiRequest<{
    id: string;
    key: string;
    enabled: boolean;
    rollout_percentage: number;
    environment: string;
  }>(`/super-admin/feature-flags/${encodeURIComponent(key)}`, {
    method: "PATCH",
    body: patch,
  });
}

/**
 * One platform user as listed by GET /super-admin/users. Identity and
 * account-state fields only — the server never sends credential or token
 * material.
 */
export type AdminPlatformUser = {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
  status: string;
  is_email_verified: boolean;
  last_login_at: string | null;
  created_at: string | null;
};

export type AdminPlatformUserList = {
  items: AdminPlatformUser[];
  total: number;
  limit: number;
  offset: number;
};

export function listAdminUsers(limit = 50, offset = 0, query?: string) {
  const search = query?.trim() ? `&q=${encodeURIComponent(query.trim())}` : "";
  return apiRequest<AdminPlatformUserList>(
    `/super-admin/users?limit=${limit}&offset=${offset}${search}`,
  );
}

/** One workspace membership on a platform user's detail view. */
export type AdminPlatformUserMembership = {
  organization_id: string;
  organization_name: string;
  organization_slug: string;
  plan: string | null;
  subscription_status: string | null;
  member_role: string;
  member_status: string;
  is_owner: boolean;
  joined_at: string | null;
  membership_created_at: string | null;
  organization_created_at: string | null;
  usage: { metric: string; value: number }[];
};

/**
 * One platform user's detail: identity, workspace memberships and usage
 * totals. Usage is recorded per workspace, so the totals cover the
 * workspaces the account is an active member of — they are not
 * attributed to the person. The membership list caps at 100 rows;
 * `memberships_total` and the summary always cover every membership.
 */
export type AdminPlatformUserDetail = {
  user: AdminPlatformUser;
  summary: {
    workspaces: number;
    owned_workspaces: number;
    active_memberships: number;
    invited_memberships: number;
    removed_memberships: number;
    agents: number;
    conversations: number;
  };
  memberships: AdminPlatformUserMembership[];
  memberships_total: number;
  memberships_truncated: boolean;
  usage: { metric: string; value: number }[];
};

export function getAdminUser(userId: string) {
  return apiRequest<AdminPlatformUserDetail>(`/super-admin/users/${encodeURIComponent(userId)}`);
}

/**
 * Result of one per-user account control. `changed: false` is an
 * idempotent repeat; `sessions_revoked` is null when the control does
 * not touch sessions (reactivate, role change) and otherwise reports
 * whether the server actually revoked every session.
 */
export type AdminPlatformUserResult = {
  user: AdminPlatformUser;
  changed?: boolean;
  sessions_revoked?: boolean | null;
};

/**
 * Suspend an account. The server refuses the caller's own account,
 * super administrator accounts, and peer administrators for an admin
 * caller; on success it also revokes every session.
 */
export function suspendAdminUser(userId: string) {
  return apiRequest<AdminPlatformUserResult>(
    `/super-admin/users/${encodeURIComponent(userId)}/suspend`,
    { method: "POST", body: {} },
  );
}

/** Return a suspended account to active; it signs in again from scratch. */
export function reactivateAdminUser(userId: string) {
  return apiRequest<AdminPlatformUserResult>(
    `/super-admin/users/${encodeURIComponent(userId)}/reactivate`,
    { method: "POST", body: {} },
  );
}

/**
 * Revoke every session for an account without changing its status. The
 * server answers 503 when the sessions could not be revoked.
 */
export function signOutAdminUser(userId: string) {
  return apiRequest<AdminPlatformUserResult>(
    `/super-admin/users/${encodeURIComponent(userId)}/sign-out`,
    { method: "POST", body: {} },
  );
}

/**
 * Change a platform role under the server-side platform-role policy
 * (admin / manager / user only — super administrator is never granted
 * or changed from the console).
 */
export function changeAdminUserRole(userId: string, role: string) {
  return apiRequest<AdminPlatformUserResult>(
    `/super-admin/users/${encodeURIComponent(userId)}/role`,
    { method: "POST", body: { role } },
  );
}

/**
 * One platform administrator as listed by GET /super-admin/administrators.
 * Identity fields only; suspended administrators stay listed with their
 * status so existing ticket assignees still resolve to a name, while only
 * active administrators can be assigned new work.
 */
export type AdminAdministrator = {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
  status: string;
};

export type AdminAdministratorList = {
  items: AdminAdministrator[];
  total: number;
  limit: number;
  offset: number;
};

export function listAdminAdministrators(limit = 50, offset = 0, query?: string) {
  const search = query?.trim() ? `&q=${encodeURIComponent(query.trim())}` : "";
  return apiRequest<AdminAdministratorList>(
    `/super-admin/administrators?limit=${limit}&offset=${offset}${search}`,
  );
}

/**
 * Every platform administrator, paging through the directory until the
 * server-reported total is collected, so the ticket assignee picker is
 * never limited to the first page of accounts. Stops if a page comes
 * back empty, so a shrinking directory cannot loop forever.
 */
export async function listAllAdminAdministrators(): Promise<AdminAdministratorList> {
  const pageSize = 200;
  const items: AdminAdministrator[] = [];
  let total = Number.POSITIVE_INFINITY;
  while (items.length < total) {
    const page = await listAdminAdministrators(pageSize, items.length);
    total = page.total;
    if (page.items.length === 0) break;
    items.push(...page.items);
  }
  return { items, total: items.length, limit: pageSize, offset: 0 };
}

/** Ticket workflow states for a support submission (migration 0098). */
export type AdminSupportTicketStatus = "new" | "in_progress" | "resolved";

/**
 * SLA states derived server-side from the stored timestamps: work
 * should start within 24 hours of receipt and resolve within 72
 * hours. `unknown` means the timestamps cannot decide.
 */
export type AdminSupportTicketSlaState =
  "breached" | "due_soon" | "within_target" | "met" | "missed" | "unknown";

export type AdminSupportTicketSla = {
  state: AdminSupportTicketSlaState;
  /** The clock being measured: start while new, resolution afterwards. */
  target: "start" | "resolution" | null;
  target_hours: number | null;
  due_at: string | null;
  /** Hours from receipt to now (open) or to the last change (resolved). */
  age_hours: number | null;
};

/**
 * One public contact/demo/sales submission as listed by
 * GET /super-admin/contact-submissions (the rows POST /api/contact stores),
 * including its ticket workflow state. The assignee is a platform
 * administrator's user id; the server never sends a display name for it, so
 * the console resolves it against the administrator directory.
 */
export type AdminContactSubmission = {
  id: string;
  name: string;
  email: string;
  company: string | null;
  message: string;
  type: string;
  created_at: string | null;
  ticket_status: AdminSupportTicketStatus;
  assigned_to_user_id: string | null;
  assigned_at: string | null;
  status_changed_at: string | null;
  status_changed_by_user_id: string | null;
  resolution_note: string | null;
  sla: AdminSupportTicketSla;
};

export type AdminContactSubmissionList = {
  items: AdminContactSubmission[];
  /** Counts for every ticket state under the search/type filters. */
  by_status: { status: AdminSupportTicketStatus; count: number }[];
  /** Counts for every SLA state under the search/type filters. */
  by_sla: { state: AdminSupportTicketSlaState; count: number }[];
  total: number;
  limit: number;
  offset: number;
};

export function listAdminContactSubmissions(
  limit = 50,
  offset = 0,
  query?: string,
  type?: string,
  status?: AdminSupportTicketStatus,
  assignedTo?: string,
  sla?: AdminSupportTicketSlaState,
) {
  const search = query?.trim() ? `&q=${encodeURIComponent(query.trim())}` : "";
  const kind = type?.trim() ? `&type=${encodeURIComponent(type.trim())}` : "";
  const state = status ? `&status=${encodeURIComponent(status)}` : "";
  const assignee = assignedTo?.trim()
    ? `&assigned_to=${encodeURIComponent(assignedTo.trim())}`
    : "";
  const slaState = sla ? `&sla=${encodeURIComponent(sla)}` : "";
  return apiRequest<AdminContactSubmissionList>(
    `/super-admin/contact-submissions?limit=${limit}&offset=${offset}${search}${kind}${state}${assignee}${slaState}`,
  );
}

/** Result of one ticket write; `changed: false` is an idempotent repeat. */
export type AdminSupportTicketResult = {
  ticket: AdminContactSubmission;
  changed: boolean;
};

/**
 * Start work on a new ticket. The server auto-assigns the acting
 * administrator when nobody is assigned, audit-logs the move, and answers
 * 409 for a ticket that is not new (or in progress, which is idempotent).
 */
export function startAdminSupportTicket(ticketId: string) {
  return apiRequest<AdminSupportTicketResult>(
    `/super-admin/contact-submissions/${encodeURIComponent(ticketId)}/start`,
    { method: "POST", body: {} },
  );
}

/** Resolve an in-progress ticket, with an optional resolution note. */
export function resolveAdminSupportTicket(ticketId: string, note?: string) {
  return apiRequest<AdminSupportTicketResult>(
    `/super-admin/contact-submissions/${encodeURIComponent(ticketId)}/resolve`,
    { method: "POST", body: note ? { note } : {} },
  );
}

/** Reopen a resolved ticket back to in progress; clears the note. */
export function reopenAdminSupportTicket(ticketId: string) {
  return apiRequest<AdminSupportTicketResult>(
    `/super-admin/contact-submissions/${encodeURIComponent(ticketId)}/reopen`,
    { method: "POST", body: {} },
  );
}

/**
 * Assign a ticket to a platform administrator, or unassign with `null`.
 * The server verifies the assignee is an active platform administrator on
 * every call and refuses a resolved ticket with 409.
 */
export function assignAdminSupportTicket(ticketId: string, assigneeUserId: string | null) {
  return apiRequest<AdminSupportTicketResult>(
    `/super-admin/contact-submissions/${encodeURIComponent(ticketId)}/assign`,
    { method: "POST", body: { assignee_user_id: assigneeUserId } },
  );
}

/**
 * One reply draft recorded against a support ticket. Drafts are
 * records only: the platform sends nothing until a support sender
 * identity is decided (the only configured mail sender is the
 * sign-in code identity), so `delivery` is always `not_sent` and
 * sending still happens from the team mailbox.
 */
export type AdminSupportTicketReply = {
  id: string;
  ticket_id: string;
  subject: string;
  body: string;
  status: "draft";
  delivery: "not_sent";
  author_user_id: string | null;
  created_at: string | null;
  updated_at: string | null;
};

export type AdminSupportTicketReplyList = {
  items: AdminSupportTicketReply[];
  total: number;
  limit: number;
};

/** Recorded reply drafts for one ticket, newest first. */
export function listAdminSupportTicketReplies(ticketId: string, limit = 50) {
  return apiRequest<AdminSupportTicketReplyList>(
    `/super-admin/contact-submissions/${encodeURIComponent(ticketId)}/replies?limit=${limit}`,
  );
}

/**
 * Record one reply draft against a ticket. This sends nothing — the
 * server stores the draft with its author and time and answers
 * `delivery: "not_sent"`.
 */
export function createAdminSupportTicketReply(ticketId: string, subject: string, body: string) {
  return apiRequest<{ reply: AdminSupportTicketReply }>(
    `/super-admin/contact-submissions/${encodeURIComponent(ticketId)}/replies`,
    { method: "POST", body: { subject, body } },
  );
}

export type AdminConsoleHealth = {
  generated_at: string;
  health: {
    database: { status: string; latency_ms: number | null };
    worker: AdminWorkerStatus;
    host: { cpu: number | null; ram: number | null; disk: number | null; source: string };
  };
  requests: {
    // Headline figure: persisted hourly buckets when they hold data,
    // otherwise this worker's counters. `source`/`scope` say which.
    source: string;
    scope: string;
    requests_observed: number;
    by_status_class: Record<string, number>;
    server_errors_observed: number;
    error_rate_pct: number | null;
    error_rate_target_pct: number;
    within_target: boolean | null;
    avg_duration_ms: number | null;
    persisted: {
      available: boolean;
      scope: string;
      note: string;
      last_24h: {
        total_requests: number;
        server_errors: number;
        bucket_count: number;
        latest_bucket_start: string | null;
        error_rate_pct: number | null;
        within_target: boolean | null;
      } | null;
      last_7d: {
        total_requests: number;
        server_errors: number;
        bucket_count: number;
        latest_bucket_start: string | null;
        error_rate_pct: number | null;
        within_target: boolean | null;
      } | null;
    };
  };
  errors: {
    last_1h: number;
    last_24h: number;
    last_7d: number;
    top_routes_24h: { key: string; count: number }[];
    source: string;
  };
  ai: Record<
    "last_24h" | "last_7d" | "last_30d",
    {
      messages: number;
      ai_replies: number;
      tokens: number;
      stored_cost_usd: number | null;
      messages_with_stored_cost: number;
      messages_with_cost_status: number;
      messages_without_stored_cost: number;
      cost_coverage_pct: number | null;
      auxiliary_calls: number | null;
      auxiliary_cost_usd: number | null;
      auxiliary_by_purpose: { purpose: string; calls: number; cost_usd: number }[];
      total_recorded_cost_usd: number | null;
      cost_note: string;
    }
  >;
  automation: {
    workflows_by_status: { key: string; count: number }[];
    runs_24h_by_status: { key: string; count: number }[];
    runs_7d: number;
    worker: AdminWorkerStatus;
  };
  security: {
    events_24h: number;
    events_7d_by_severity: { key: string; count: number }[];
  };
  support: {
    submissions_7d_by_type: { key: string; count: number }[];
    tickets_by_status: { key: string; count: number }[];
    note: string;
  };
  billing: { invoices_by_status: { key: string; count: number }[]; note: string };
  backup: {
    status: string;
    note: string;
    backup_count: number | null;
    latest_backup_at: string | null;
    latest_age_hours: number | null;
    // Host-recorded runs (backup_status_records). "never_recorded" is
    // unknown, never a claimed success.
    record_status: string;
    recording_configured: boolean;
    warnings: string[];
    last_successful_backup: {
      occurred_at: string | null;
      size_bytes: number | null;
      location_label: string | null;
      mode: string | null;
    } | null;
    last_success_age_hours: number | null;
    backup_stale: boolean | null;
    stale_after_hours: number;
    last_successful_drill: { occurred_at: string | null } | null;
    last_drill_age_days: number | null;
    drill_stale: boolean | null;
    drill_stale_after_days: number;
  };
};

export function getAdminConsoleHealth() {
  return apiRequest<AdminConsoleHealth>("/super-admin/console-health");
}

/**
 * One recorded operational alert from GET /super-admin/alerts. The
 * last_page_* fields say what operator paging actually did: "sent",
 * "failed", "pending", or "not_configured" when no webhook URL is set
 * on the server (recorded only, nobody paged).
 */
export type AdminOperationalAlert = {
  id: string | null;
  alert_key: string;
  kind: string;
  severity: string;
  status: string; // firing | resolved
  summary: string;
  details: Record<string, unknown> | null;
  first_fired_at: string | null;
  last_evaluated_at: string | null;
  resolved_at: string | null;
  occurrence_count: number;
  last_paged_at: string | null;
  last_page_status: string | null;
  last_page_event: string | null;
  last_paged_severity: string | null;
  last_page_http_status: number | null;
  last_page_error: string | null;
  page_count: number;
};

export function getAdminAlerts() {
  return apiRequest<{ alerts: AdminOperationalAlert[]; status_filter: string | null }>(
    "/super-admin/alerts",
  );
}

/**
 * Run every alert evaluation now (error-rate breach, latency breach,
 * stale worker, unacknowledged security events, stale or failed
 * recorded backup) including operator paging for any
 * transition. Audit-logged on the server.
 */
export function evaluateAdminAlerts() {
  return apiRequest<Record<string, { decision: string }>>("/super-admin/alerts/evaluate-all", {
    method: "POST",
    body: {},
  });
}
