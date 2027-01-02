import { useCallback, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  getAdminAutomationRun,
  getAdminAutomationRuns,
  type AdminAutomationRun,
  type AdminAutomationRunDetail,
} from "@/lib/api/admin-automation";
import { adminErrorMessage, num, useLoad, when } from "./admin-live-helpers";
import { Panel, Table } from "./admin-live-shared";

// Per-run drill-down below the Automation summary. Read-only: recorded
// runs and their step timeline, with no run/step payloads (customer
// content stays with the owning organization) and no pause control —
// pausing a customer workflow from admin is not offered. An unreadable
// workflow store arrives as available: false and is shown as such,
// never as an empty run list.

const STATUS_CHOICES = [
  { value: "", label: "All statuses" },
  { value: "queued", label: "Queued" },
  { value: "running", label: "Running" },
  { value: "awaiting_approval", label: "Awaiting approval" },
  { value: "completed", label: "Completed" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
] as const;

function durationText(seconds: number | null): string {
  if (seconds === null) return "Not recorded";
  if (seconds < 60) return `${seconds} seconds`;
  return `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} sec`;
}

function runLabel(run: AdminAutomationRun): string {
  return run.workflow_deleted ? `${run.workflow_name} (workflow deleted)` : run.workflow_name;
}

type DetailState =
  | { kind: "idle" }
  | { kind: "loading"; runId: string }
  | { kind: "ready"; detail: AdminAutomationRunDetail }
  | { kind: "error"; runId: string; message: string };

function RunDetail({ detail }: { detail: AdminAutomationRunDetail }) {
  const { run } = detail;
  return (
    <div className="grid gap-2">
      <h3>Run detail — {runLabel(run)}</h3>
      <p className="text-sm text-muted-foreground">
        {run.organization_name ?? "Organization name unavailable"} · status {run.status} · trigger{" "}
        {run.trigger} · created {when(run.created_at)} · started {when(run.started_at)} · finished{" "}
        {when(run.finished_at)} · duration {durationText(run.duration_seconds)} ·{" "}
        {num(run.steps_completed)} of {num(run.steps_total)} steps completed.
      </p>
      {run.error_message ? (
        <p role="alert" className="text-sm text-destructive">
          Recorded run error: {run.error_message}
        </p>
      ) : null}
      <Table
        columns={["Step", "Type", "Status", "Started", "Duration", "Error"]}
        emptyText="No step records were recorded for this run."
        rows={detail.steps.map((step) => ({
          id: step.id,
          cells: [
            `${step.order_index + 1}. ${step.name}`,
            step.type.replaceAll("_", " "),
            step.status.replaceAll("_", " "),
            when(step.started_at),
            durationText(step.duration_seconds),
            step.error_message ?? "—",
          ],
        }))}
      />
      {detail.steps_truncated ? (
        <p className="text-sm text-muted-foreground">
          Showing the first {num(detail.steps.length)} of {num(detail.steps_recorded)} recorded
          steps; the rest are not loaded here.
        </p>
      ) : null}
    </div>
  );
}

export function AdminAutomationRunsPanel() {
  const [status, setStatus] = useState("");
  const [detail, setDetail] = useState<DetailState>({ kind: "idle" });
  // Loader identity is the request key: a new callback after a filter
  // change reloads the list instead of showing the previous filter.
  const load = useCallback(() => getAdminAutomationRuns(status || undefined), [status]);
  const state = useLoad(load);

  const openRun = (runId: string) => {
    setDetail({ kind: "loading", runId });
    getAdminAutomationRun(runId)
      .then((loaded) => setDetail({ kind: "ready", detail: loaded }))
      .catch((error: unknown) =>
        setDetail({
          kind: "error",
          runId,
          message: adminErrorMessage(error, "This run could not be loaded. Try again shortly."),
        }),
      );
  };

  return (
    <Panel
      title="Workflow runs"
      summary="Recorded customer workflow runs across every organization, newest first, with a per-run step timeline. Read-only: run and step inputs, outputs and configuration are customer content and are not shown here, and pausing a customer workflow from admin is not offered."
      state={state}
    >
      {(d) => (
        <>
          {!d.available ? (
            <p role="alert" className="text-sm text-destructive">
              {d.note}
            </p>
          ) : (
            <>
              <p className="text-sm text-muted-foreground">
                {d.total === null
                  ? "Run total unavailable."
                  : `${num(d.total)} recorded run${d.total === 1 ? "" : "s"}${status ? " with this status" : ""}.`}{" "}
                {d.counts_by_status.length > 0
                  ? `Across the whole store: ${d.counts_by_status
                      .map((row) => `${row.key.replaceAll("_", " ")} ${num(row.count)}`)
                      .join(" · ")}.`
                  : "No runs have been recorded yet."}{" "}
                Generated {when(d.generated_at)}.
              </p>
              <label className="flex items-center gap-2 text-sm text-muted-foreground">
                Status
                <select
                  aria-label="Workflow run status"
                  className="rounded border bg-background px-2 py-1 text-sm text-foreground"
                  value={status}
                  onChange={(event) => {
                    setDetail({ kind: "idle" });
                    setStatus(event.target.value);
                  }}
                >
                  {STATUS_CHOICES.map((choice) => (
                    <option key={choice.value} value={choice.value}>
                      {choice.label}
                    </option>
                  ))}
                </select>
              </label>
              <Table
                columns={[
                  "Workflow",
                  "Organization",
                  "Status",
                  "Trigger",
                  "Created",
                  "Duration",
                  "Steps",
                  "Run",
                ]}
                emptyText={
                  status
                    ? "No recorded workflow runs have this status."
                    : "No workflow runs have been recorded yet."
                }
                rows={d.items.map((run) => ({
                  id: run.id,
                  cells: [
                    runLabel(run),
                    run.organization_name ?? "Unavailable",
                    run.status.replaceAll("_", " "),
                    run.trigger.replaceAll("_", " "),
                    when(run.created_at),
                    durationText(run.duration_seconds),
                    `${num(run.steps_completed)} of ${num(run.steps_total)}`,
                    <Button
                      key={run.id}
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => openRun(run.id)}
                    >
                      View run
                    </Button>,
                  ],
                }))}
              />
              <p className="text-sm text-muted-foreground">{d.note}</p>
              {detail.kind === "loading" ? (
                <p className="text-sm text-muted-foreground">Loading run detail…</p>
              ) : null}
              {detail.kind === "error" ? (
                <p role="alert" className="text-sm text-destructive">
                  {detail.message}
                </p>
              ) : null}
              {detail.kind === "ready" ? <RunDetail detail={detail.detail} /> : null}
            </>
          )}
        </>
      )}
    </Panel>
  );
}
