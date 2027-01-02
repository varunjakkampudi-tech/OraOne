import { useCallback, useState } from "react";
import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import {
  acknowledgeAdminSecurityEvent,
  getAdminBilling,
  getAdminInfrastructure,
  getAdminOrganization,
  getAdminOverview,
  getAdminSecurity,
  getAdminSecurityEvent,
  getAdminUsage,
  listAdminAuditLogs,
  listAdminOrganizations,
  resolveAdminSecurityEvent,
  type AdminSecurityEvent,
  type AdminSecurityEventDetail,
  type AdminSecurityEventStatus,
} from "@/lib/api/admin";
import { listAdminErrors } from "@/lib/api/admin-logs";
import { AdminLiveAlerts } from "./admin-live-console";
import { ConfirmWrite, Panel, Table } from "./admin-live-shared";
import { adminErrorMessage, num, useLoad, when } from "./admin-live-helpers";

// Live admin panels for the verified console. Each panel reads one real
// platform-admin endpoint and shows exactly what it returned: a loading
// state, the server's error, or an honest empty state. Nothing here
// invents records, and pages with no backend endpoint say so instead of
// rendering sample data (see AdminNeedsSetup).
//
// Writes (product registry, organization entitlements, global feature
// flags) always go through a confirmation dialog, and the panel only
// reflects a change after the server confirms it — a refused write keeps
// the dialog open with the server's message. The server re-checks the
// platform role on every request; this UI never decides access itself.

export function AdminLiveOverview() {
  const state = useLoad(getAdminOverview);
  return (
    <Panel
      title="Platform overview"
      summary="Live counts from the platform API. Revenue figures reflect subscription records only; no paid plans are offered in the current product."
      state={state}
    >
      {(d) => (
        <>
          <div className="admin-metrics">
            {[
              {
                title: "Organizations",
                value: num(d.customers.total),
                text: `${num(d.customers.new_signups_7d)} new in 7 days`,
              },
              {
                title: "Registered users",
                value: num(d.counts["users"] ?? 0),
                text: `${num(d.live.online_users)} signed in within 15 minutes`,
              },
              {
                title: "Active organizations",
                value: num(d.customers.active),
                text: "With a conversation in 30 days",
              },
              {
                title: "AI tokens (24h)",
                value: num(d.live.llm_tokens_24h),
                text: `${num(d.live.concurrent_chats)} active conversations`,
              },
            ].map((m) => (
              <article key={m.title}>
                <div>
                  <span>{m.title}</span>
                </div>
                <strong>{m.value}</strong>
                <p>{m.text}</p>
              </article>
            ))}
          </div>
          <p className="text-sm text-muted-foreground">
            Platform health: {d.health.status} · External API (/api/v1) error rate{" "}
            {d.reliability.error_rate}% over {num(d.reliability.api_requests_24h)} requests in 24
            hours · Storage {d.storage.gb} GB · Generated {when(d.generated_at)}.
          </p>
          <div className="admin-summary-grid">
            {[
              {
                title: "Organizations",
                path: "/admin/organizations",
                text: "Every customer organization",
              },
              {
                title: "Audit logs",
                path: "/admin/audit",
                text: "Privileged and platform activity",
              },
              {
                title: "Errors",
                path: "/admin/errors",
                text: "Server errors from the log service",
              },
              {
                title: "Configuration",
                path: "/admin/config",
                text: "Super-admin configuration console",
              },
            ].map((i) => (
              <Link to={i.path} key={i.path}>
                <h3>{i.title}</h3>
                <p>{i.text}</p>
              </Link>
            ))}
          </div>
        </>
      )}
    </Panel>
  );
}

export function AdminLiveOrganizations() {
  const state = useLoad(useCallback(() => listAdminOrganizations(), []));
  return (
    <Panel
      title="Organizations"
      summary="Companies and teams that use OraOne, newest first."
      state={state}
    >
      {(d) => (
        <>
          <Table
            columns={[
              "Organization",
              "Owner",
              "Members",
              "Assistants",
              "Conversations",
              "Access",
              "Created",
            ]}
            emptyText="No organizations exist yet."
            rows={d.items.map((o) => ({
              id: o.id,
              cells: [
                <Link key="n" to="/admin/organizations/$id" params={{ id: o.id }}>
                  {o.name}
                </Link>,
                o.owner_email ?? "—",
                num(o.members),
                num(o.agents),
                num(o.conversations),
                o.subscription_status ?? o.plan ?? "—",
                when(o.created_at),
              ],
            }))}
          />
          <p className="text-sm text-muted-foreground">
            Showing {d.items.length} of {num(d.total)} organizations.
          </p>
        </>
      )}
    </Panel>
  );
}

export function AdminLiveOrganizationDetail({ organizationId }: { organizationId: string }) {
  const state = useLoad(useCallback(() => getAdminOrganization(organizationId), [organizationId]));
  return (
    <Panel
      title="Organization details"
      summary="Members, counts and recent activity."
      state={state}
    >
      {(d) => (
        <>
          <div className="admin-details-grid">
            {[
              ["Organization", d.name],
              ["Slug", d.slug],
              ["Plan", d.plan ?? "—"],
              ["Owner", d.owner?.email ?? "—"],
              ["Created", when(d.created_at)],
              ["Assistants", num(d.counts["agents"] ?? 0)],
              ["Conversations", num(d.counts["conversations"] ?? 0)],
              ["Leads", num(d.counts["leads"] ?? 0)],
            ].map(([label, value]) => (
              <div key={label}>
                <span>{label}</span>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
          <h3>Members</h3>
          <Table
            columns={["Member", "Role", "Status"]}
            emptyText="This organization has no members."
            rows={d.members.map((m, i) => ({
              id: `${m.email}-${i}`,
              cells: [m.full_name ? `${m.full_name} (${m.email})` : m.email, m.role, m.status],
            }))}
          />
          <h3>Usage totals</h3>
          <Table
            columns={["Metric", "Value"]}
            emptyText="No usage has been recorded for this organization."
            rows={d.usage.map((u) => ({ id: u.metric, cells: [u.metric, num(u.value)] }))}
          />
        </>
      )}
    </Panel>
  );
}

export function AdminLiveAudit() {
  const state = useLoad(useCallback(() => listAdminAuditLogs(), []));
  return (
    <Panel
      title="Audit logs"
      summary="The most recent recorded platform and organization events."
      state={state}
    >
      {(rows) => (
        <Table
          columns={["Action", "Resource", "Actor", "Organization", "Time"]}
          emptyText="No audit events have been recorded yet."
          rows={rows.map((r) => ({
            id: r.id,
            cells: [
              r.action ?? "—",
              r.resource ?? "—",
              r.actor_email ?? "—",
              r.organization_name ?? "Platform",
              when(r.created_at),
            ],
          }))}
        />
      )}
    </Panel>
  );
}

export function AdminLiveUsage() {
  const state = useLoad(getAdminUsage);
  return (
    <Panel
      title="Usage"
      summary="Metered usage totals across every organization. No financial figures are derived here."
      state={state}
    >
      {(d) => (
        <>
          <Table
            columns={["Metric", "Total"]}
            emptyText="No usage has been metered yet."
            rows={d.totals.map((t) => ({ id: t.metric, cells: [t.metric, num(t.value)] }))}
          />
          <h3>Top organizations by metered usage</h3>
          <Table
            columns={["Organization", "Metered value"]}
            emptyText="No organization has metered usage yet."
            rows={d.top_organizations.map((o, i) => ({
              id: `${o.name}-${i}`,
              cells: [o.name, num(o.value)],
            }))}
          />
        </>
      )}
    </Panel>
  );
}

export function AdminLiveBilling() {
  const state = useLoad(getAdminBilling);
  return (
    <Panel
      title="Free access & subscriptions"
      summary="Subscription records from the platform API. Billing is off in the current product, so these counts describe access records, not collected payments."
      state={state}
    >
      {(d) => (
        <>
          <div className="admin-metrics">
            {[
              { title: "Active subscriptions", value: num(d.active_subscriptions) },
              { title: "Total subscriptions", value: num(d.total_subscriptions) },
              { title: "Canceled share", value: `${d.churn_rate}%` },
            ].map((m) => (
              <article key={m.title}>
                <div>
                  <span>{m.title}</span>
                </div>
                <strong>{m.value}</strong>
              </article>
            ))}
          </div>
          <Table
            columns={["Status", "Subscriptions"]}
            emptyText="No subscription records exist yet."
            rows={d.by_status.map((s, i) => ({
              id: `${s.status ?? "unknown"}-${i}`,
              cells: [s.status ?? "Unknown", num(s.count)],
            }))}
          />
          <Table
            columns={["Invoice status", "Invoices"]}
            emptyText="No invoices exist. Billing is off in the free beta, so none are issued."
            rows={d.invoices_by_status.map((s, i) => ({
              id: `${s.status ?? "unknown"}-${i}`,
              cells: [s.status ?? "Unknown", num(s.count)],
            }))}
          />
          <p className="text-sm text-muted-foreground">{d.billing_note}</p>
          <Table
            columns={["Plan", "Subscriptions"]}
            emptyText="No plan assignments exist yet."
            rows={d.by_plan.map((p, i) => ({
              id: `${p.plan ?? "unknown"}-${i}`,
              cells: [p.plan ?? "Unknown", num(p.count)],
            }))}
          />
        </>
      )}
    </Panel>
  );
}

const SECURITY_STATUS_LABELS: Record<AdminSecurityEventStatus, string> = {
  open: "Open",
  acknowledged: "Acknowledged",
  resolved: "Resolved",
};

/**
 * Triage action for one event: open events can be acknowledged,
 * acknowledged events resolved (with an optional note), resolved
 * events show when they closed. Every write goes through the
 * confirmation dialog and the list reloads from the server afterwards,
 * so the badge always shows the server's state.
 */
function SecurityEventTriage({
  event,
  onChanged,
}: {
  event: AdminSecurityEvent;
  onChanged: () => void;
}) {
  const [note, setNote] = useState("");
  if (event.status === "resolved") {
    return (
      <span className="text-sm text-muted-foreground">
        Resolved {when(event.resolved_at)}
        {event.resolution_note ? ` — ${event.resolution_note}` : ""}
      </span>
    );
  }
  if (event.status === "acknowledged") {
    return (
      <ConfirmWrite
        triggerLabel="Resolve"
        title="Resolve this security event?"
        description={`"${event.title ?? event.event_type ?? "Security event"}" will be marked resolved. This is recorded in the audit log and cannot be undone here; a recurrence is recorded as a new event.`}
        confirmLabel="Resolve event"
        onConfirm={async () => {
          await resolveAdminSecurityEvent(event.id, note.trim() || undefined);
          onChanged();
        }}
      >
        <label className="text-sm">
          Resolution note (optional){" "}
          <textarea
            value={note}
            maxLength={1000}
            rows={3}
            onChange={(e) => setNote(e.target.value)}
            placeholder="What was checked or fixed"
          />
        </label>
      </ConfirmWrite>
    );
  }
  return (
    <ConfirmWrite
      triggerLabel="Acknowledge"
      title="Acknowledge this security event?"
      description={`"${event.title ?? event.event_type ?? "Security event"}" will be marked acknowledged by your account. This is recorded in the audit log.`}
      confirmLabel="Acknowledge event"
      onConfirm={async () => {
        await acknowledgeAdminSecurityEvent(event.id);
        onChanged();
      }}
    />
  );
}

type SecurityDetailState =
  | { kind: "idle" }
  | { kind: "loading"; eventId: string }
  | { kind: "ready"; detail: AdminSecurityEventDetail }
  | { kind: "error"; eventId: string; message: string };

/**
 * Per-event detail below the list. Read-only and payload-free: the
 * server returns allow-listed safe fields only, never the event's
 * free-form description or metadata.
 */
function SecurityEventDetail({ detail }: { detail: AdminSecurityEventDetail }) {
  const { event } = detail;
  const recorded = (value: string | null) => value ?? "Not recorded";
  return (
    <div className="grid gap-2">
      <h3>Event detail — {event.title ?? event.event_type ?? "Security event"}</h3>
      <div className="admin-details-grid">
        {[
          ["Event type", recorded(event.event_type)],
          ["Severity", recorded(event.severity)],
          ["Triage status", SECURITY_STATUS_LABELS[event.status]],
          ["Organization", event.organization_name ?? "Platform"],
          ["Organization ID", recorded(event.organization_id)],
          ["Recorded user ID", recorded(event.user_id)],
          ["IP address", recorded(event.ip_address)],
          ["Recorded", when(event.created_at)],
          ["Last updated", when(event.updated_at)],
          ["Acknowledged", when(event.acknowledged_at)],
          ["Acknowledged by user ID", recorded(event.acknowledged_by_user_id)],
          ["Resolved", when(event.resolved_at)],
          ["Resolved by user ID", recorded(event.resolved_by_user_id)],
          ["Resolution note", recorded(event.resolution_note)],
          ["Event ID", event.id],
        ].map(([label, value]) => (
          <div key={label}>
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
        ))}
      </div>
      <p className="text-sm text-muted-foreground">
        User agent: {recorded(event.user_agent)} · Detail generated {when(detail.generated_at)}.
      </p>
      <p className="text-sm text-muted-foreground">{detail.note}</p>
    </div>
  );
}

export function AdminLiveSecurity() {
  const [statusFilter, setStatusFilter] = useState<"" | AdminSecurityEventStatus>("");
  const [refresh, setRefresh] = useState(0);
  const [detail, setDetail] = useState<SecurityDetailState>({ kind: "idle" });
  const state = useLoad(
    useCallback(() => {
      // `refresh` is the reload key after a confirmed triage write.
      void refresh;
      return getAdminSecurity(statusFilter || undefined);
    }, [statusFilter, refresh]),
  );

  const openEvent = (eventId: string) => {
    setDetail({ kind: "loading", eventId });
    getAdminSecurityEvent(eventId)
      .then((loaded) => setDetail({ kind: "ready", detail: loaded }))
      .catch((error: unknown) =>
        setDetail({
          kind: "error",
          eventId,
          message: adminErrorMessage(
            error,
            "This security event could not be loaded. Try again shortly.",
          ),
        }),
      );
  };

  return (
    <Panel
      title="Security operations"
      summary="Recorded security events with operator triage: open events are acknowledged, then resolved, and each event can be opened for its recorded detail. Platform roles (super_admin, admin, manager, user) are separate from organization roles and are enforced by the server on every request."
      state={state}
    >
      {(d) => (
        <>
          <p className="text-sm text-muted-foreground">
            Security score {d.security_score}/100, derived from recorded event severities.{" "}
            {d.by_status
              .map((row) => `${num(row.count)} ${SECURITY_STATUS_LABELS[row.status].toLowerCase()}`)
              .join(" · ")}
            .
          </p>
          <div className="admin-filter">
            <label>
              Triage status{" "}
              <select
                value={statusFilter}
                onChange={(e) => {
                  setDetail({ kind: "idle" });
                  setStatusFilter(e.target.value as "" | AdminSecurityEventStatus);
                }}
              >
                <option value="">All statuses</option>
                {(Object.keys(SECURITY_STATUS_LABELS) as AdminSecurityEventStatus[]).map(
                  (status) => (
                    <option key={status} value={status}>
                      {SECURITY_STATUS_LABELS[status]}
                    </option>
                  ),
                )}
              </select>
            </label>
          </div>
          <Table
            columns={["Event", "Severity", "Organization", "Status", "Time", "Detail", "Triage"]}
            emptyText={
              statusFilter
                ? `No ${SECURITY_STATUS_LABELS[statusFilter].toLowerCase()} security events.`
                : "No security events have been recorded."
            }
            rows={d.recent.map((r) => ({
              id: r.id,
              cells: [
                r.title ?? r.event_type ?? "—",
                r.severity ?? "—",
                r.organization_name ?? "Platform",
                <span
                  key="status"
                  className={`status-pill ${r.status === "resolved" ? "" : "planned"}`}
                >
                  {SECURITY_STATUS_LABELS[r.status]}
                </span>,
                when(r.created_at),
                <Button
                  key="detail"
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => openEvent(r.id)}
                >
                  View event
                </Button>,
                <SecurityEventTriage
                  key="triage"
                  event={r}
                  onChanged={() => {
                    setDetail({ kind: "idle" });
                    setRefresh((value) => value + 1);
                  }}
                />,
              ],
            }))}
          />
          {detail.kind === "loading" ? (
            <p className="text-sm text-muted-foreground">Loading event detail…</p>
          ) : null}
          {detail.kind === "error" ? (
            <p role="alert" className="text-sm text-destructive">
              {detail.message}
            </p>
          ) : null}
          {detail.kind === "ready" ? <SecurityEventDetail detail={detail.detail} /> : null}
        </>
      )}
    </Panel>
  );
}

export function AdminLiveInfrastructure() {
  const state = useLoad(getAdminInfrastructure);
  return (
    <Panel
      title="Infrastructure"
      summary="Service states reported by the platform API."
      state={state}
    >
      {(d) => (
        <>
          <div className="admin-service-list">
            {d.services.map((s) => (
              <div key={s.name}>
                <span>
                  {s.name}
                  {s.detail ? (
                    <span className="text-sm text-muted-foreground"> — {s.detail}</span>
                  ) : null}
                </span>
                <span className={`status-pill ${s.status === "operational" ? "" : "planned"}`}>
                  {s.status}
                </span>
              </div>
            ))}
          </div>
          <p className="text-sm text-muted-foreground">
            {d.summary.operational} of {d.summary.probed} probed services operational ·{" "}
            {d.summary.unknown} unknown · {d.summary.not_configured} not configured
            {d.summary.stale > 0 ? ` · ${d.summary.stale} stale` : ""}. {d.note}
          </p>
        </>
      )}
    </Panel>
  );
}

export function AdminLiveErrors() {
  const state = useLoad(useCallback(() => listAdminErrors("limit=50&offset=0"), []));
  return (
    <>
      <Panel
        title="Error logs"
        summary="Recent server errors from the redacted log service. Full detail and downloads are on the Logs page."
        state={state}
      >
        {(d) => (
          <>
            <Table
              columns={["Error", "Route", "Status", "Duration", "Time"]}
              emptyText="No server errors were recorded in the default range."
              rows={d.items.map((e) => ({
                id: e.id,
                cells: [
                  e.exception_type ?? e.message ?? "Server error",
                  `${e.method} ${e.route}`,
                  num(e.status_code),
                  `${num(e.duration_ms)} ms`,
                  when(e.occurred_at),
                ],
              }))}
            />
            <p>
              <Link to="/admin/logs">Open the log viewer</Link>
            </p>
          </>
        )}
      </Panel>
      <AdminLiveAlerts />
    </>
  );
}

// Facade: panels that live in sibling modules keep their public names
// here so existing imports (admin.tsx, routes, tests) are unchanged.
export { AdminNeedsSetup } from "./admin-live-shared";
export {
  AdminLiveEntitlements,
  AdminLiveFeatureFlags,
  AdminLiveProducts,
} from "./admin-live-registry";
export { AdminLiveSupport, AdminLiveUsers } from "./admin-live-directory";
export {
  AdminLiveAlerts,
  AdminLiveAiUsage,
  AdminLiveAutomation,
  AdminLiveBackups,
  AdminLiveConsoleMonitoring,
  AdminLiveLegal,
  AdminLiveSlo,
} from "./admin-live-console";
