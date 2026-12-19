import { useCallback, useEffect, useState, type ReactNode } from "react";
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
  listAdminContactSubmissions,
  listAdminGlobalFlags,
  listAdminOrganizations,
  listAdminOrgEntitlements,
  listAdminProducts,
  listAdminUsers,
  patchAdminGlobalFlag,
  patchAdminOrgEntitlement,
  patchAdminProduct,
  type AdminGlobalFlag,
  type AdminOrgEntitlement,
  type AdminProduct,
} from "@/lib/api/admin";
import { listAdminErrors } from "@/lib/api/admin-logs";
import { Button } from "@/components/ui/button";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";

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

type LoadState<T> =
  { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; data: T };

/** Server error wording shared by loads and writes; never hides a refusal. */
function adminErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.status === 403)
    return "The server refused this request: this account does not have platform administrator access to it.";
  if (error instanceof ApiError && error.status === 401)
    return "Your session ended. Sign in again to continue.";
  return messageOf(error, fallback);
}

/**
 * Load one admin endpoint. The loader must be referentially stable
 * (a module-level function or useCallback): its identity is the request
 * key, so a new loader means "load again" and the previous result is
 * never shown for it. Tagging the result with its loader derives the
 * loading state instead of setting it synchronously inside the effect.
 */
function useLoad<T>(load: () => Promise<T>): LoadState<T> {
  const [result, setResult] = useState<{
    load: () => Promise<T>;
    state: LoadState<T>;
  } | null>(null);
  useEffect(() => {
    let active = true;
    load()
      .then((data) => {
        if (active) setResult({ load, state: { kind: "ready", data } });
      })
      .catch((error: unknown) => {
        if (!active) return;
        setResult({
          load,
          state: {
            kind: "error",
            message: adminErrorMessage(error, "This data could not be loaded. Try again shortly."),
          },
        });
      });
    return () => {
      active = false;
    };
  }, [load]);
  return result?.load === load ? result.state : { kind: "loading" };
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

/**
 * Confirmation gate for every admin write. The dialog closes only after
 * `onConfirm` resolves (the server accepted the change); a refusal keeps it
 * open and shows the server's message, so success is never assumed.
 */
function ConfirmWrite({
  triggerLabel,
  triggerDisabled,
  title,
  description,
  confirmLabel,
  onConfirm,
}: {
  triggerLabel: string;
  triggerDisabled?: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  onConfirm: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (busy) return;
        setOpen(next);
        if (next) setError(null);
      }}
    >
      <AlertDialogTrigger asChild>
        <Button type="button" size="sm" variant="outline" disabled={triggerDisabled}>
          {triggerLabel}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={busy}>Cancel</AlertDialogCancel>
          <AlertDialogAction
            disabled={busy}
            onClick={(event) => {
              // Keep the dialog open until the server answers.
              event.preventDefault();
              setBusy(true);
              setError(null);
              onConfirm()
                .then(() => setOpen(false))
                .catch((err: unknown) =>
                  setError(
                    adminErrorMessage(
                      err,
                      "The server did not confirm this change. Nothing was saved.",
                    ),
                  ),
                )
                .finally(() => setBusy(false));
            }}
          >
            {busy ? "Saving…" : confirmLabel}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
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
  const state = useLoad(useCallback(() => listAdminErrors("limit=50&offset=0"), []));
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

// Values the backend accepts (ProductStatus / ProductVisibility in
// backend/app/database/models/product.py). The server validates again and
// refuses anything else; these lists only shape the controls.
const PRODUCT_STATUSES = [
  "coming_soon",
  "preview",
  "beta",
  "ga",
  "active",
  "deprecated",
  "maintenance",
  "internal",
  "disabled",
];
const PRODUCT_VISIBILITIES = ["visible", "hidden", "internal"];

type ProductDraft = { status: string; visibility: string; default_enabled: boolean };

function productDraft(p: AdminProduct): ProductDraft {
  return { status: p.status, visibility: p.visibility, default_enabled: p.default_enabled };
}

function ProductsEditor({ initial }: { initial: AdminProduct[] }) {
  const [rows, setRows] = useState(initial);
  const [drafts, setDrafts] = useState<Record<string, ProductDraft>>(() =>
    Object.fromEntries(initial.map((p) => [p.key, productDraft(p)])),
  );
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  if (rows.length === 0) return <Empty title="No records" text="The product registry is empty." />;
  return (
    <>
      <div className="admin-filter">
        <label>
          Reason for change (optional, recorded in the audit log){" "}
          <input
            type="text"
            value={reason}
            maxLength={200}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
      </div>
      {notice && (
        <p role="status" className="text-sm">
          {notice}
        </p>
      )}
      <Table
        columns={["Product", "Status", "Visibility", "Default access", "Version", "Change"]}
        emptyText="The product registry is empty."
        rows={rows.map((p) => {
          const draft = drafts[p.key] ?? productDraft(p);
          const name = p.display_name ?? p.name;
          const changes: string[] = [];
          if (draft.status !== p.status) changes.push(`status ${p.status} → ${draft.status}`);
          if (draft.visibility !== p.visibility)
            changes.push(`visibility ${p.visibility} → ${draft.visibility}`);
          if (draft.default_enabled !== p.default_enabled)
            changes.push(
              `default access ${p.default_enabled ? "enabled" : "off"} → ${draft.default_enabled ? "enabled" : "off"}`,
            );
          const setDraft = (patch: Partial<ProductDraft>) =>
            setDrafts((d) => ({ ...d, [p.key]: { ...draft, ...patch } }));
          return {
            id: p.id,
            cells: [
              name,
              <select
                key="status"
                aria-label={`${name} status`}
                value={draft.status}
                onChange={(e) => setDraft({ status: e.target.value })}
              >
                {[...new Set([p.status, ...PRODUCT_STATUSES])].map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>,
              <select
                key="visibility"
                aria-label={`${name} visibility`}
                value={draft.visibility}
                onChange={(e) => setDraft({ visibility: e.target.value })}
              >
                {[...new Set([p.visibility, ...PRODUCT_VISIBILITIES])].map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>,
              <select
                key="default"
                aria-label={`${name} default access`}
                value={draft.default_enabled ? "enabled" : "off"}
                onChange={(e) => setDraft({ default_enabled: e.target.value === "enabled" })}
              >
                <option value="enabled">Enabled by default</option>
                <option value="off">Off by default</option>
              </select>,
              p.version ?? "—",
              <ConfirmWrite
                key="save"
                triggerLabel="Save"
                triggerDisabled={changes.length === 0}
                title={`Update ${name}?`}
                description={`This changes ${changes.join("; ")} for every organization, effective immediately. The server re-checks your platform role and records the change in the audit log.`}
                confirmLabel="Save product"
                onConfirm={async () => {
                  const result = await patchAdminProduct(p.key, {
                    ...(draft.status !== p.status ? { status: draft.status } : {}),
                    ...(draft.visibility !== p.visibility ? { visibility: draft.visibility } : {}),
                    ...(draft.default_enabled !== p.default_enabled
                      ? { default_enabled: draft.default_enabled }
                      : {}),
                    ...(reason.trim() ? { reason: reason.trim() } : {}),
                  });
                  // Show exactly what the server stored, not the draft.
                  setRows((current) =>
                    current.map((row) => (row.key === p.key ? { ...row, ...result.after } : row)),
                  );
                  setDrafts((d) => ({ ...d, [p.key]: productDraft(result.after) }));
                  setNotice(`Saved. The server confirmed ${name} is now ${result.after.status}.`);
                }}
              />,
            ],
          };
        })}
      />
    </>
  );
}

export function AdminLiveProducts() {
  const state = useLoad(listAdminProducts);
  return (
    <Panel
      title="Product registry"
      summary="Products as stored in the platform registry. Status, visibility and default access can be changed here; every change asks for confirmation and is recorded in the audit log."
      state={state}
    >
      {(rows) => <ProductsEditor initial={rows} />}
    </Panel>
  );
}

function OrgEntitlementManager() {
  const orgsState = useLoad(useCallback(() => listAdminOrganizations(100, 0), []));
  const [organizationId, setOrganizationId] = useState("");
  // Rows/error are tagged with the organization they belong to, so
  // selecting another organization derives the loading state (and never
  // shows the previous organization's rows) without resetting state
  // inside the effect.
  const [entitlements, setEntitlements] = useState<{
    organizationId: string;
    rows: AdminOrgEntitlement[] | null;
    error: string | null;
  } | null>(null);
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!organizationId) return;
    let active = true;
    listAdminOrgEntitlements(organizationId)
      .then((data) => {
        if (active) setEntitlements({ organizationId, rows: data, error: null });
      })
      .catch((error: unknown) => {
        if (active)
          setEntitlements({
            organizationId,
            rows: null,
            error: adminErrorMessage(
              error,
              "Entitlements for this organization could not be loaded.",
            ),
          });
      });
    return () => {
      active = false;
    };
  }, [organizationId]);

  const current = entitlements?.organizationId === organizationId ? entitlements : null;
  const rows = current?.rows ?? null;
  const loadError = current?.error ?? null;
  const loadingRows = organizationId !== "" && current === null;

  const orgName =
    orgsState.kind === "ready"
      ? (orgsState.data.items.find((o) => o.id === organizationId)?.name ?? "this organization")
      : "this organization";

  return (
    <>
      <h3>Per-organization access</h3>
      <p className="admin-table-summary">
        Choose an organization to see its effective product access and set an explicit override.
        Product status can still block access (for example maintenance), whatever the override says.
      </p>
      {orgsState.kind === "loading" && (
        <p className="text-sm text-muted-foreground">Loading organizations…</p>
      )}
      {orgsState.kind === "error" && (
        <p role="alert" className="text-sm text-destructive">
          {orgsState.message}
        </p>
      )}
      {orgsState.kind === "ready" && (
        <>
          <div className="admin-filter">
            <label>
              Organization{" "}
              <select
                aria-label="Organization"
                value={organizationId}
                onChange={(e) => {
                  setOrganizationId(e.target.value);
                  setNotice(null);
                }}
              >
                <option value="">Select an organization</option>
                {orgsState.data.items.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Reason for change (optional, recorded in the audit log){" "}
              <input
                type="text"
                value={reason}
                maxLength={200}
                onChange={(e) => setReason(e.target.value)}
              />
            </label>
          </div>
          {orgsState.data.total > orgsState.data.items.length && (
            <p className="text-sm text-muted-foreground">
              The selector shows the first {orgsState.data.items.length} of{" "}
              {num(orgsState.data.total)} organizations.
            </p>
          )}
        </>
      )}
      {notice && (
        <p role="status" className="text-sm">
          {notice}
        </p>
      )}
      {loadingRows && <p className="text-sm text-muted-foreground">Loading entitlements…</p>}
      {loadError && (
        <p role="alert" className="text-sm text-destructive">
          {loadError}
        </p>
      )}
      {rows && !loadingRows && (
        <Table
          columns={["Product", "Effective access", "Override", "Change"]}
          emptyText="No products exist in the registry yet."
          rows={rows.map((p) => {
            const name = p.display_name ?? p.name;
            const nextEnabled = !(p.override_enabled ?? p.enabled);
            return {
              id: p.key,
              cells: [
                name,
                p.enabled
                  ? "Enabled"
                  : `Disabled${p.maintenance ? " (maintenance)" : p.coming_soon ? " (coming soon)" : ""}`,
                p.has_override
                  ? p.override_enabled
                    ? "Enabled by override"
                    : "Disabled by override"
                  : "None — follows default",
                <ConfirmWrite
                  key="toggle"
                  triggerLabel={nextEnabled ? "Enable" : "Disable"}
                  title={`${nextEnabled ? "Enable" : "Disable"} ${name} for ${orgName}?`}
                  description={`This saves an explicit ${nextEnabled ? "enabled" : "disabled"} override for ${orgName}, effective immediately. The server re-checks your platform role and records the change in the audit log.`}
                  confirmLabel={nextEnabled ? "Enable product" : "Disable product"}
                  onConfirm={async () => {
                    const result = await patchAdminOrgEntitlement(
                      organizationId,
                      p.key,
                      nextEnabled,
                      reason.trim() || undefined,
                    );
                    try {
                      // Re-read effective access; the PATCH answer alone does
                      // not say whether product status still blocks the org.
                      setEntitlements({
                        organizationId,
                        rows: await listAdminOrgEntitlements(organizationId),
                        error: null,
                      });
                      setNotice(
                        `Saved. The server confirmed the ${name} override for ${orgName} is ${result.enabled ? "enabled" : "disabled"}.`,
                      );
                    } catch (error) {
                      setEntitlements((previous) => ({
                        organizationId,
                        error: null,
                        rows: (previous?.rows ?? []).map((row) =>
                          row.key === p.key
                            ? { ...row, has_override: true, override_enabled: result.enabled }
                            : row,
                        ),
                      }));
                      setNotice(
                        `Saved — the server confirmed the ${name} override is ${result.enabled ? "enabled" : "disabled"} — but reloading effective access failed: ${adminErrorMessage(error, "unknown error")}`,
                      );
                    }
                  }}
                />,
              ],
            };
          })}
        />
      )}
    </>
  );
}

export function AdminLiveEntitlements() {
  const state = useLoad(getAdminEntitlementsOverview);
  return (
    <Panel
      title="Entitlements"
      summary="Effective product access across every organization, as resolved by the server. Per-organization overrides can be changed below; every change asks for confirmation and is recorded in the audit log."
      state={state}
    >
      {(d) => (
        <>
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
          <OrgEntitlementManager />
        </>
      )}
    </Panel>
  );
}

type FlagDraft = { enabled: boolean; rollout: string };

function FeatureFlagsEditor({ initial }: { initial: AdminGlobalFlag[] }) {
  const [rows, setRows] = useState(initial);
  const [drafts, setDrafts] = useState<Record<string, FlagDraft>>(() =>
    Object.fromEntries(
      initial.map((f) => [f.key, { enabled: f.enabled, rollout: String(f.rollout_percentage) }]),
    ),
  );
  const [notice, setNotice] = useState<string | null>(null);

  if (rows.length === 0)
    return <Empty title="No records" text="No global feature flags exist yet." />;
  return (
    <>
      {notice && (
        <p role="status" className="text-sm">
          {notice}
        </p>
      )}
      <Table
        columns={["Flag", "State", "Rollout", "Environment", "Change"]}
        emptyText="No global feature flags exist yet."
        rows={rows.map((f) => {
          const draft = drafts[f.key] ?? {
            enabled: f.enabled,
            rollout: String(f.rollout_percentage),
          };
          const rollout = Number(draft.rollout);
          const rolloutValid =
            draft.rollout.trim() !== "" &&
            Number.isInteger(rollout) &&
            rollout >= 0 &&
            rollout <= 100;
          const changes: string[] = [];
          if (draft.enabled !== f.enabled)
            changes.push(
              `state ${f.enabled ? "enabled" : "disabled"} → ${draft.enabled ? "enabled" : "disabled"}`,
            );
          if (rolloutValid && rollout !== f.rollout_percentage)
            changes.push(`rollout ${f.rollout_percentage}% → ${rollout}%`);
          const setDraft = (patch: Partial<FlagDraft>) =>
            setDrafts((d) => ({ ...d, [f.key]: { ...draft, ...patch } }));
          return {
            id: f.key,
            cells: [
              f.label,
              <label key="state">
                <input
                  type="checkbox"
                  aria-label={`${f.label} enabled`}
                  checked={draft.enabled}
                  onChange={(e) => setDraft({ enabled: e.target.checked })}
                />{" "}
                {draft.enabled ? "Enabled" : "Disabled"}
              </label>,
              <span key="rollout">
                <input
                  type="number"
                  min={0}
                  max={100}
                  step={1}
                  aria-label={`${f.label} rollout percentage`}
                  value={draft.rollout}
                  onChange={(e) => setDraft({ rollout: e.target.value })}
                />
                %{!rolloutValid && <span className="text-destructive"> Enter 0–100.</span>}
              </span>,
              f.environment,
              <ConfirmWrite
                key="save"
                triggerLabel="Save"
                triggerDisabled={!rolloutValid || changes.length === 0}
                title={`Update ${f.label}?`}
                description={`This changes ${changes.join("; ")} for the whole platform, effective immediately. The server re-checks your platform role and records the change in the audit log.`}
                confirmLabel="Save flag"
                onConfirm={async () => {
                  const result = await patchAdminGlobalFlag(f.key, {
                    ...(draft.enabled !== f.enabled ? { enabled: draft.enabled } : {}),
                    ...(rollout !== f.rollout_percentage ? { rollout_percentage: rollout } : {}),
                  });
                  setRows((current) =>
                    current.map((row) =>
                      row.key === f.key
                        ? {
                            ...row,
                            enabled: result.enabled,
                            rollout_percentage: result.rollout_percentage,
                            environment: result.environment,
                          }
                        : row,
                    ),
                  );
                  setDrafts((d) => ({
                    ...d,
                    [f.key]: {
                      enabled: result.enabled,
                      rollout: String(result.rollout_percentage),
                    },
                  }));
                  setNotice(
                    `Saved. The server confirmed ${f.label} is ${result.enabled ? "enabled" : "disabled"} at ${result.rollout_percentage}% rollout.`,
                  );
                }}
              />,
            ],
          };
        })}
      />
    </>
  );
}

export function AdminLiveFeatureFlags() {
  const state = useLoad(listAdminGlobalFlags);
  return (
    <Panel
      title="Feature flags"
      summary="Global platform flags as stored on the server. Changes here apply platform-wide and ask for confirmation first; per-organization and beta cohort flags are managed on the Beta flags page (super-admin only)."
      state={state}
    >
      {(rows) => <FeatureFlagsEditor initial={rows} />}
    </Panel>
  );
}

const USERS_PAGE_SIZE = 50;

export function AdminLiveUsers() {
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const state = useLoad(
    useCallback(
      () => listAdminUsers(USERS_PAGE_SIZE, offset, submittedQuery || undefined),
      [offset, submittedQuery],
    ),
  );
  return (
    <Panel
      title="Platform users"
      summary="Registered accounts as stored on the server, newest first. This list is read-only — role changes and suspension are not offered here — and the server never sends credential or token material."
      state={state}
    >
      {(d) => (
        <>
          <form
            className="admin-filter"
            onSubmit={(e) => {
              e.preventDefault();
              setOffset(0);
              setSubmittedQuery(query.trim());
            }}
          >
            <label>
              Search by name or email{" "}
              <input
                type="search"
                value={query}
                maxLength={200}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <Button type="submit" size="sm" variant="outline">
              Search
            </Button>
            {submittedQuery && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => {
                  setQuery("");
                  setOffset(0);
                  setSubmittedQuery("");
                }}
              >
                Clear
              </Button>
            )}
          </form>
          <Table
            columns={[
              "User",
              "Platform role",
              "Account status",
              "Email verified",
              "Last sign-in",
              "Registered",
            ]}
            emptyText={
              submittedQuery ? "No users match this search." : "No user accounts exist yet."
            }
            rows={d.items.map((u) => ({
              id: u.id,
              cells: [
                u.full_name ? `${u.full_name} (${u.email})` : u.email,
                u.role,
                u.status,
                u.is_email_verified ? "Yes" : "No",
                when(u.last_login_at),
                when(u.created_at),
              ],
            }))}
          />
          <div className="admin-pagination">
            <p className="text-sm text-muted-foreground">
              {d.total === 0
                ? "Showing 0 users."
                : `Showing ${num(d.offset + 1)}–${num(d.offset + d.items.length)} of ${num(d.total)} users.`}
            </p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - USERS_PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset + d.items.length >= d.total}
              onClick={() => setOffset(offset + USERS_PAGE_SIZE)}
            >
              Next
            </Button>
          </div>
        </>
      )}
    </Panel>
  );
}

const SUPPORT_PAGE_SIZE = 50;
const SUPPORT_TYPES = [
  { value: "", label: "All types" },
  { value: "contact", label: "Contact" },
  { value: "demo", label: "Demo" },
  { value: "sales", label: "Sales" },
] as const;

/**
 * Support inbox: the public contact/demo/sales submissions stored by
 * POST /api/contact, newest first. Read-only — replying happens from the
 * team's mailbox (the mailto link), and no ticket state is invented here.
 */
export function AdminLiveSupport() {
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [type, setType] = useState("");
  const state = useLoad(
    useCallback(
      () =>
        listAdminContactSubmissions(
          SUPPORT_PAGE_SIZE,
          offset,
          submittedQuery || undefined,
          type || undefined,
        ),
      [offset, submittedQuery, type],
    ),
  );
  return (
    <Panel
      title="Support inbox"
      summary="Contact, demo and sales requests sent from the public site, newest first. This list is read-only: reply from the team mailbox, and nothing here marks a request as handled."
      state={state}
    >
      {(d) => (
        <>
          <form
            className="admin-filter"
            onSubmit={(e) => {
              e.preventDefault();
              setOffset(0);
              setSubmittedQuery(query.trim());
            }}
          >
            <label>
              Search name, email, company or message{" "}
              <input
                type="search"
                value={query}
                maxLength={200}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <label>
              Type{" "}
              <select
                value={type}
                onChange={(e) => {
                  setOffset(0);
                  setType(e.target.value);
                }}
              >
                {SUPPORT_TYPES.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <Button type="submit" size="sm" variant="outline">
              Search
            </Button>
            {(submittedQuery || type) && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => {
                  setQuery("");
                  setOffset(0);
                  setSubmittedQuery("");
                  setType("");
                }}
              >
                Clear
              </Button>
            )}
          </form>
          <Table
            columns={["Received", "Type", "From", "Message", "Reply"]}
            emptyText={
              submittedQuery || type
                ? "No requests match this filter."
                : "No contact, demo or sales requests have been received yet."
            }
            rows={d.items.map((s) => ({
              id: s.id,
              cells: [
                when(s.created_at),
                s.type,
                s.company ? `${s.name} (${s.email}, ${s.company})` : `${s.name} (${s.email})`,
                s.message,
                <a key="reply" href={`mailto:${s.email}`}>
                  Reply by email
                </a>,
              ],
            }))}
          />
          <div className="admin-pagination">
            <p className="text-sm text-muted-foreground">
              {d.total === 0
                ? "Showing 0 requests."
                : `Showing ${num(d.offset + 1)}–${num(d.offset + d.items.length)} of ${num(d.total)} requests.`}
            </p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - SUPPORT_PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset + d.items.length >= d.total}
              onClick={() => setOffset(offset + SUPPORT_PAGE_SIZE)}
            >
              Next
            </Button>
          </div>
        </>
      )}
    </Panel>
  );
}
