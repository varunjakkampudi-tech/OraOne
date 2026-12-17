import { useEffect, useState, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { LockKeyhole } from "lucide-react";
import { ApiError, messageOf } from "@/lib/api/client";
import {
  getAdminBilling,
  getAdminEntitlementsOverview,
  getAdminInfrastructure,
  getAdminOrganization,
  getAdminOverview,
  getAdminSecurity,
  getAdminUsage,
  listAdminAuditLogs,
  listAdminGlobalFlags,
  listAdminOrganizations,
  listAdminProducts,
} from "@/lib/api/admin";
import { listAdminErrors } from "@/lib/api/admin-logs";

// Live admin panels for the verified console. Each panel reads one real
// platform-admin endpoint and shows exactly what it returned: a loading
// state, the server's error, or an honest empty state. Nothing here
// invents records, and pages with no backend endpoint say so instead of
// rendering sample data (see AdminNeedsSetup).

type LoadState<T> =
  { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; data: T };

function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []): LoadState<T> {
  const [state, setState] = useState<LoadState<T>>({ kind: "loading" });
  useEffect(() => {
    let active = true;
    setState({ kind: "loading" });
    load()
      .then((data) => {
        if (active) setState({ kind: "ready", data });
      })
      .catch((error: unknown) => {
        if (!active) return;
        const message =
          error instanceof ApiError && error.status === 403
            ? "The server refused this request: this account does not have platform administrator access to it."
            : error instanceof ApiError && error.status === 401
              ? "Your session ended. Sign in again to continue."
              : messageOf(error, "This data could not be loaded. Try again shortly.");
        setState({ kind: "error", message });
      });
    return () => {
      active = false;
    };
  }, deps);
  return state;
}

function Panel<T>({
  title,
  summary,
  state,
  children,
}: {
  title: string;
  summary: string;
  state: LoadState<T>;
  children: (data: T) => ReactNode;
}) {
  return (
    <section className="admin-section" aria-busy={state.kind === "loading"}>
      <h2>{title}</h2>
      <p className="admin-table-summary">{summary}</p>
      {state.kind === "loading" && (
        <p className="text-sm text-muted-foreground">Loading from the platform API…</p>
      )}
      {state.kind === "error" && (
        <p role="alert" className="text-sm text-destructive">
          {state.message}
        </p>
      )}
      {state.kind === "ready" && children(state.data)}
    </section>
  );
}

function Empty({ title, text }: { title: string; text: string }) {
  return (
    <div className="admin-empty">
      <LockKeyhole />
      <h3>{title}</h3>
      <p>{text}</p>
    </div>
  );
}

/** Honest state for admin pages the backend has no endpoint for yet. */
export function AdminNeedsSetup({
  title,
  text,
  linkTo,
  linkLabel,
}: {
  title: string;
  text: string;
  linkTo?: string;
  linkLabel?: string;
}) {
  return (
    <section className="admin-section">
      <h2>{title}</h2>
      <Empty title="Not connected yet" text={text} />
      {linkTo && linkLabel ? (
        <p>
          <Link to={linkTo}>{linkLabel}</Link>
        </p>
      ) : null}
    </section>
  );
}

function when(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "—";
}

function num(value: number): string {
  return value.toLocaleString();
}

type Row = { id: string; cells: ReactNode[] };

function Table({
  columns,
  rows,
  emptyText,
}: {
  columns: string[];
  rows: Row[];
  emptyText: string;
}) {
  if (rows.length === 0) return <Empty title="No records" text={emptyText} />;
  return (
    <div className="admin-table-scroll" tabIndex={0} aria-label="Records table">
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c} scope="col">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              {r.cells.map((cell, i) => (
                <td key={i} data-label={columns[i]}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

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
            Platform health: {d.health.status} · API error rate {d.reliability.error_rate}% over{" "}
            {num(d.reliability.api_requests_24h)} requests in 24 hours · Storage {d.storage.gb} GB ·
            Generated {when(d.generated_at)}.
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
  const state = useLoad(() => listAdminOrganizations());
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
  const state = useLoad(() => getAdminOrganization(organizationId), [organizationId]);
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
  const state = useLoad(() => listAdminAuditLogs());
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

export function AdminLiveSecurity() {
  const state = useLoad(getAdminSecurity);
  return (
    <Panel
      title="Security operations"
      summary="Recorded security events. Platform roles (super_admin, admin, manager, user) are separate from organization roles and are enforced by the server on every request."
      state={state}
    >
      {(d) => (
        <>
          <p className="text-sm text-muted-foreground">
            Security score {d.security_score}/100, derived from recorded event severities.
          </p>
          <Table
            columns={["Event", "Severity", "Organization", "Time"]}
            emptyText="No security events have been recorded."
            rows={d.recent.map((r) => ({
              id: r.id,
              cells: [
                r.title ?? r.event_type ?? "—",
                r.severity ?? "—",
                r.organization_name ?? "Platform",
                when(r.created_at),
              ],
            }))}
          />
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
                <span>{s.name}</span>
                <span className={`status-pill ${s.status === "operational" ? "" : "planned"}`}>
                  {s.status}
                </span>
              </div>
            ))}
          </div>
          <p className="text-sm text-muted-foreground">
            {d.summary.operational} of {d.summary.total} services reported operational. {d.note}
          </p>
        </>
      )}
    </Panel>
  );
}

export function AdminLiveMonitoring() {
  const state = useLoad(getAdminOverview);
  return (
    <Panel
      title="Monitoring"
      summary="Request and error rates from the platform API. There is no separate metrics or alerting service connected yet."
      state={state}
    >
      {(d) => (
        <div className="admin-metrics">
          {[
            {
              title: "API requests (24h)",
              value: num(d.reliability.api_requests_24h),
              text: `${d.live.api_requests_per_sec}/sec in the last minute`,
            },
            {
              title: "Error rate",
              value: `${d.reliability.error_rate}%`,
              text: "Server errors in 24 hours",
            },
            {
              title: "Success rate",
              value: `${d.reliability.success_rate}%`,
              text: "Requests without a server error",
            },
            {
              title: "Platform health",
              value: d.health.status,
              text: `Generated ${when(d.generated_at)}`,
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
      )}
    </Panel>
  );
}

export function AdminLiveErrors() {
  const state = useLoad(() => listAdminErrors("limit=50&offset=0"));
  return (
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
  );
}

export function AdminLiveProducts() {
  const state = useLoad(listAdminProducts);
  return (
    <Panel
      title="Product registry"
      summary="Products as stored in the platform registry. This page is read-only; registry changes are not offered here."
      state={state}
    >
      {(rows) => (
        <Table
          columns={["Product", "Status", "Visibility", "Default access", "Version"]}
          emptyText="The product registry is empty."
          rows={rows.map((p) => ({
            id: p.id,
            cells: [
              p.display_name ?? p.name,
              p.status,
              p.visibility,
              p.default_enabled ? "Enabled by default" : "Off by default",
              p.version ?? "—",
            ],
          }))}
        />
      )}
    </Panel>
  );
}

export function AdminLiveEntitlements() {
  const state = useLoad(getAdminEntitlementsOverview);
  return (
    <Panel
      title="Entitlements"
      summary="Effective product access across every organization, as resolved by the server. Per-organization changes are not offered on this page."
      state={state}
    >
      {(d) => (
        <Table
          columns={["Product", "Status", "Enabled organizations", "Disabled", "Overrides"]}
          emptyText="No products exist in the registry yet."
          rows={d.products.map((p) => ({
            id: p.key,
            cells: [
              p.name,
              p.status,
              `${num(p.enabled_orgs)} of ${num(p.total_orgs)}`,
              num(p.disabled_orgs),
              num(p.overrides),
            ],
          }))}
        />
      )}
    </Panel>
  );
}

export function AdminLiveFeatureFlags() {
  const state = useLoad(listAdminGlobalFlags);
  return (
    <Panel
      title="Feature flags"
      summary="Global platform flags as stored on the server. This page is read-only; per-organization and beta cohort flags are managed on the Beta flags page (super-admin only)."
      state={state}
    >
      {(rows) => (
        <Table
          columns={["Flag", "State", "Rollout", "Environment"]}
          emptyText="No global feature flags exist yet."
          rows={rows.map((f) => ({
            id: f.key,
            cells: [
              f.label,
              f.enabled ? "Enabled" : "Disabled",
              `${f.rollout_percentage}%`,
              f.environment,
            ],
          }))}
        />
      )}
    </Panel>
  );
}
