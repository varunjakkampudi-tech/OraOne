import { useCallback, useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  evaluateAdminAlerts,
  getAdminAlerts,
  getAdminConsoleHealth,
  type AdminOperationalAlert,
} from "@/lib/api/admin";
import { ConfirmWrite, Panel, Table } from "./admin-live-shared";
import { num, useLoad, when } from "./admin-live-helpers";

// Console-health panels (monitoring, AI usage, automation, backups) all
// read the one real snapshot from GET /super-admin/console-health. Unknown
// figures arrive as null/not_configured with a note and are shown as such;
// nothing here invents a status, a cost or a backup.

function MetricCards({ items }: { items: { title: string; value: string; text: string }[] }) {
  return (
    <div className="admin-metrics">
      {items.map((m) => (
        <article key={m.title}>
          <div>
            <span>{m.title}</span>
          </div>
          <strong>{m.value}</strong>
          <p>{m.text}</p>
        </article>
      ))}
    </div>
  );
}

function workerValue(status: string): string {
  if (status === "alive") return "Alive";
  if (status === "stale") return "Stale";
  return "Never seen";
}

function workerText(w: {
  status: string;
  last_seen_age_seconds: number | null;
  stale_after_seconds: number;
}): string {
  if (w.status === "never_seen" || w.last_seen_age_seconds === null) {
    return "No heartbeat recorded yet — worker state unknown";
  }
  return w.status === "alive"
    ? `Last heartbeat ${w.last_seen_age_seconds} seconds ago`
    : `Last heartbeat ${w.last_seen_age_seconds} seconds ago (stale after ${w.stale_after_seconds})`;
}

export function AdminLiveConsoleMonitoring() {
  const state = useLoad(getAdminConsoleHealth);
  return (
    <Panel
      title="Monitoring & error rate"
      summary="Live probes and recorded server errors. The error-rate target is below 0.5% server (5xx) errors, measured from persisted hourly request buckets across all workers; with no requests recorded yet the rate is shown as no data, not zero."
      state={state}
    >
      {(d) => (
        <>
          <MetricCards
            items={[
              {
                title: "Database",
                value: d.health.database.status,
                text:
                  d.health.database.latency_ms === null
                    ? "Probe latency unavailable"
                    : `Probe ${d.health.database.latency_ms} ms`,
              },
              {
                title:
                  d.requests.source === "persisted_hourly_buckets"
                    ? "Error rate (24h, all workers)"
                    : "Error rate (this worker)",
                value:
                  d.requests.error_rate_pct === null
                    ? "No data yet"
                    : `${d.requests.error_rate_pct}%`,
                text:
                  d.requests.within_target === null
                    ? `Target below ${d.requests.error_rate_target_pct}% · ${num(d.requests.requests_observed)} requests observed`
                    : `${d.requests.within_target ? "Within" : "Above"} the ${d.requests.error_rate_target_pct}% target · ${num(d.requests.server_errors_observed)} server errors in ${num(d.requests.requests_observed)} requests`,
              },
              {
                title: "Server errors (24h)",
                value: num(d.errors.last_24h),
                text: `${num(d.errors.last_1h)} in 1 hour · ${num(d.errors.last_7d)} in 7 days`,
              },
              {
                title: "Background worker",
                value: workerValue(d.health.worker.status),
                text: workerText(d.health.worker),
              },
              {
                title: "Security events (24h)",
                value: num(d.security.events_24h),
                text: "Detail on the Security page",
              },
            ]}
          />
          <p className="text-sm text-muted-foreground">
            Request counts cover {d.requests.scope}.
            {d.requests.persisted.last_7d !== null &&
            d.requests.persisted.last_7d.error_rate_pct !== null
              ? ` Last 7 days: ${d.requests.persisted.last_7d.error_rate_pct}% (${num(d.requests.persisted.last_7d.server_errors)} server errors in ${num(d.requests.persisted.last_7d.total_requests)} requests).`
              : ""}{" "}
            Error counts come from {d.errors.source}. Generated {when(d.generated_at)}.
          </p>
          <h3>Top error routes (24h)</h3>
          <Table
            columns={["Route", "Server errors"]}
            emptyText="No server errors were recorded in the last 24 hours."
            rows={d.errors.top_routes_24h.map((r) => ({
              id: r.key,
              cells: [r.key, num(r.count)],
            }))}
          />
          <p>
            <Link to="/admin/errors">Open Errors &amp; Alerts</Link> ·{" "}
            <Link to="/admin/logs">Open the log viewer</Link>
          </p>
        </>
      )}
    </Panel>
  );
}

export function AdminLiveAiUsage() {
  const state = useLoad(getAdminConsoleHealth);
  return (
    <Panel
      title="AI usage & stored cost"
      summary="Real message and token counts across every organization. Provider keys and model settings live in the configuration console."
      state={state}
    >
      {(d) => (
        <>
          <Table
            columns={["Window", "Messages", "Tokens", "Stored cost (USD)", "Cost coverage"]}
            emptyText="No AI messages have been recorded."
            rows={(
              [
                ["Last 24 hours", d.ai.last_24h],
                ["Last 7 days", d.ai.last_7d],
                ["Last 30 days", d.ai.last_30d],
              ] as const
            ).map(([label, w]) => ({
              id: label,
              cells: [
                label,
                num(w.messages),
                num(w.tokens),
                w.stored_cost_usd === null ? "Not stored" : `$${w.stored_cost_usd}`,
                w.cost_coverage_pct === null
                  ? "No AI replies yet"
                  : `${num(w.messages_with_stored_cost)} of ${num(w.ai_replies)} AI replies (${w.cost_coverage_pct}%)`,
              ],
            }))}
          />
          <p className="text-sm text-muted-foreground">{d.ai.last_30d.cost_note}</p>
          <p>
            <Link to="/admin/config">Open configuration</Link> ·{" "}
            <Link to="/admin/usage">Open usage by workspace</Link>
          </p>
        </>
      )}
    </Panel>
  );
}

export function AdminLiveAutomation() {
  const state = useLoad(getAdminConsoleHealth);
  return (
    <Panel
      title="Automation"
      summary="Customer workflows and their runs across every organization, from the workflow store."
      state={state}
    >
      {(d) => (
        <>
          <MetricCards
            items={[
              {
                title: "Workflow runs (7d)",
                value: num(d.automation.runs_7d),
                text: "All triggers, all organizations",
              },
              {
                title: "Background worker",
                value: workerValue(d.automation.worker.status),
                text: workerText(d.automation.worker),
              },
            ]}
          />
          <p className="text-sm text-muted-foreground">{d.automation.worker.note}</p>
          <h3>Worker heartbeats</h3>
          <Table
            columns={["Worker", "Host", "PID", "Version", "State", "Last heartbeat"]}
            emptyText="No worker heartbeat has been recorded yet."
            rows={d.automation.worker.workers.map((w) => ({
              id: `${w.worker_name}-${w.hostname}-${w.pid}`,
              cells: [
                w.worker_name,
                w.hostname,
                num(w.pid),
                w.version ?? "Unknown",
                w.state,
                `${when(w.last_seen_at)} (${w.age_seconds} seconds ago)`,
              ],
            }))}
          />
          <h3>Workflows by status</h3>
          <Table
            columns={["Status", "Workflows"]}
            emptyText="No workflows exist yet."
            rows={d.automation.workflows_by_status.map((r) => ({
              id: r.key,
              cells: [r.key, num(r.count)],
            }))}
          />
          <h3>Runs in the last 24 hours by status</h3>
          <Table
            columns={["Status", "Runs"]}
            emptyText="No workflow runs in the last 24 hours."
            rows={d.automation.runs_24h_by_status.map((r) => ({
              id: r.key,
              cells: [r.key, num(r.count)],
            }))}
          />
        </>
      )}
    </Panel>
  );
}

export function AdminLiveBackups() {
  const state = useLoad(getAdminConsoleHealth);
  return (
    <Panel
      title="Backups"
      summary="Backup runs recorded by the host, plus backup-directory visibility from this process. Backups are operator-managed on the host; this page never claims a backup exists when none has been recorded or seen."
      state={state}
    >
      {(d) => (
        <>
          <MetricCards
            items={[
              { title: "Status", value: d.backup.status.replaceAll("_", " "), text: d.backup.note },
              {
                title: "Last recorded backup",
                value:
                  d.backup.last_successful_backup?.occurred_at == null
                    ? "Never recorded"
                    : when(d.backup.last_successful_backup.occurred_at),
                text:
                  d.backup.last_successful_backup == null
                    ? d.backup.recording_configured
                      ? "Recording is configured; no successful backup has been recorded yet"
                      : "Recording is not configured on the server, so host backup runs cannot be recorded"
                    : `${d.backup.last_success_age_hours} hours ago${d.backup.backup_stale ? ` — stale (over ${d.backup.stale_after_hours} hours)` : ""}${d.backup.last_successful_backup.location_label ? ` · ${d.backup.last_successful_backup.location_label}` : ""}`,
              },
              {
                title: "Last restore drill",
                value:
                  d.backup.last_successful_drill?.occurred_at == null
                    ? "Never recorded"
                    : when(d.backup.last_successful_drill.occurred_at),
                text:
                  d.backup.last_successful_drill == null
                    ? "A backup that has never been restore-drilled is unproven"
                    : `${d.backup.last_drill_age_days} days ago${d.backup.drill_stale ? ` — stale (over ${d.backup.drill_stale_after_days} days)` : ""}`,
              },
              {
                title: "Backups visible",
                value: d.backup.backup_count === null ? "Unknown" : num(d.backup.backup_count),
                text:
                  d.backup.latest_backup_at === null
                    ? "Latest backup time unknown from here"
                    : `Latest ${when(d.backup.latest_backup_at)} (${d.backup.latest_age_hours} hours ago)`,
              },
            ]}
          />
          {d.backup.warnings.length > 0 ? (
            <ul className="text-sm text-muted-foreground">
              {d.backup.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          ) : null}
          <p className="text-sm text-muted-foreground">
            Encrypted backup and restore-drill procedure: docs/operations/BACKUP-RESTORE.md in the
            repository. A backup is only proven by a restore drill on the host.
          </p>
        </>
      )}
    </Panel>
  );
}

export function AdminLiveLegal() {
  const pages = [
    { title: "Privacy Policy", path: "/privacy", text: "How personal data is handled" },
    { title: "Terms of Service", path: "/terms", text: "The customer agreement" },
    { title: "Cookie Policy", path: "/cookies", text: "Cookies and similar storage" },
    { title: "Refund Policy", path: "/refund-policy", text: "Refunds once billing exists" },
    { title: "Security", path: "/security", text: "Public security commitments" },
  ] as const;
  return (
    <section className="admin-section">
      <h2>Legal, privacy &amp; cookies</h2>
      <p className="admin-table-summary">
        The live public pages, exactly as customers see them. This console does not edit legal text;
        changes go through review and a normal release.
      </p>
      <div className="admin-summary-grid">
        {pages.map((p) => (
          <Link to={p.path} key={p.path}>
            <h3>{p.title}</h3>
            <p>{p.text}</p>
          </Link>
        ))}
      </div>
      <p className="text-sm text-muted-foreground">
        Free beta: billing is off, so the refund policy has no active payments to refund today.
        Account data export and deletion controls live in each customer&apos;s account settings.
      </p>
    </section>
  );
}

function pagingText(a: AdminOperationalAlert): string {
  switch (a.last_page_status) {
    case "sent":
      return `Paged ${when(a.last_paged_at)}${a.last_page_event ? ` (${a.last_page_event.replaceAll("_", " ")})` : ""} · ${num(a.page_count)} page${a.page_count === 1 ? "" : "s"} total`;
    case "failed":
      return `Last page failed${a.last_page_http_status ? ` (HTTP ${a.last_page_http_status})` : ""}${a.last_page_error ? `: ${a.last_page_error}` : ""}`;
    case "pending":
      return "Page delivery in progress";
    case "not_configured":
      return "Recorded only — no operator webhook is configured on the server, so nobody was paged";
    default:
      return "No page attempted yet";
  }
}

export function AdminLiveAlerts() {
  const [reloads, setReloads] = useState(0);
  // Loader identity is the request key: a new callback after evaluation
  // reloads the list from the server instead of showing stale rows.
  const load = useCallback(() => {
    void reloads; // identity change is the reload signal (see useLoad)
    return getAdminAlerts();
  }, [reloads]);
  const state = useLoad(load);
  return (
    <Panel
      title="Operational alerts"
      summary="Recorded alert conditions (error-rate breach, latency breach, stale worker, unacknowledged security events), evaluated every five minutes. Paging outcome is shown exactly as recorded; with no operator webhook configured on the server, alerts are recorded here only and nobody is paged."
      state={state}
    >
      {(d) => {
        const firing = d.alerts.filter((a) => a.status === "firing");
        return (
          <>
            <MetricCards
              items={[
                {
                  title: "Firing now",
                  value: num(firing.length),
                  text:
                    firing.length === 0
                      ? "No alert condition is firing"
                      : firing.map((a) => a.kind.replaceAll("_", " ")).join(", "),
                },
                {
                  title: "Recorded alerts",
                  value: num(d.alerts.length),
                  text: "One row per condition, reopened on recurrence",
                },
              ]}
            />
            <Table
              columns={["Alert", "Severity", "Status", "Occurrences", "Last evaluated", "Paging"]}
              emptyText="No operational alert has been recorded yet. Evaluation runs every five minutes; a condition records a row here the first time it fires."
              rows={d.alerts.map((a) => ({
                id: a.id ?? a.alert_key,
                cells: [
                  `${a.kind.replaceAll("_", " ")} — ${a.summary}`,
                  a.severity,
                  a.status,
                  num(a.occurrence_count),
                  when(a.last_evaluated_at),
                  pagingText(a),
                ],
              }))}
            />
            <ConfirmWrite
              triggerLabel="Evaluate now"
              title="Evaluate all alert conditions now?"
              description="Runs the error-rate, latency, stale-worker and unacknowledged-security evaluations immediately, including operator paging for any transition. The scheduled five-minute evaluation keeps running either way."
              confirmLabel="Evaluate now"
              onConfirm={async () => {
                await evaluateAdminAlerts();
                setReloads((n) => n + 1);
              }}
            />
          </>
        );
      }}
    </Panel>
  );
}
