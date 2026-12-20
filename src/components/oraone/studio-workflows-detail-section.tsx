import type { Dispatch, SetStateAction } from "react";
import { Button } from "@/components/ui/button";
import type { Workflow, WorkflowDetail, WorkflowRun, WorkflowRunDetail } from "@/lib/api/workflows";
import {
  runStatusLabel,
  stepLabel,
  stepReason,
  stepStatusLabel,
  triggerLabel,
  workflowStatusLabel,
} from "@/lib/workflow-status";
import { when } from "@/lib/studio-helpers";
import { EmptyState, ErrorNotice, ListSkeleton, Loading, Notice } from "./studio-ui";
import { runStepLabel, type PendingAction, type TriggerChoice } from "./studio-workflows-model";

export type WorkflowDetailSectionProps = {
  trigger: TriggerChoice;
  detail: WorkflowDetail | null;
  detailError: string;
  selectedSummary: Workflow | null;
  detailIsOn: boolean;
  detailStatusKnown: boolean;
  pending: PendingAction;
  setPending: Dispatch<SetStateAction<PendingAction>>;
  busy: boolean;
  actionError: string;
  changeEnabled: (enable: boolean) => Promise<void>;
  removeWorkflow: () => Promise<void>;
  runs: WorkflowRun[] | null;
  runsError: string;
  openRunId: string | null;
  setOpenRunId: Dispatch<SetStateAction<string | null>>;
  runDetail: WorkflowRunDetail | null;
  runDetailError: string;
  setRunKey: Dispatch<SetStateAction<number>>;
  setDetailKey: Dispatch<SetStateAction<number>>;
};

export function WorkflowDetailSection({
  trigger,
  detail,
  detailError,
  selectedSummary,
  detailIsOn,
  detailStatusKnown,
  pending,
  setPending,
  busy,
  actionError,
  changeEnabled,
  removeWorkflow,
  runs,
  runsError,
  openRunId,
  setOpenRunId,
  runDetail,
  runDetailError,
  setRunKey,
  setDetailKey,
}: WorkflowDetailSectionProps) {
  return (
    <section aria-labelledby="workflow-detail-heading" className="grid gap-5">
      {detailError && (
        <ErrorNotice message={detailError} onRetry={() => setDetailKey((k) => k + 1)} />
      )}
      {!detail && !detailError && <Loading label="Loading workflow…" />}

      {detail && (
        <>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 id="workflow-detail-heading" className="break-words text-lg font-semibold">
                {detail.name || selectedSummary?.name || "Workflow"}
              </h2>
              <p className="mt-1 text-muted-foreground">
                {triggerLabel(detail.trigger_type, detail.trigger_config)}
              </p>
            </div>
            <span className="rounded-full bg-muted px-2.5 py-0.5 text-sm">
              {workflowStatusLabel(detail.status)}
            </span>
          </div>

          <dl className="grid grid-cols-3 gap-3 text-sm" aria-label="Workflow totals">
            <div className="rounded-lg border border-border bg-card p-3 shadow-sm">
              <dt className="text-muted-foreground">Runs</dt>
              <dd className="mt-1 text-lg font-semibold">{detail.run_count}</dd>
            </div>
            <div className="rounded-lg border border-border bg-card p-3 shadow-sm">
              <dt className="text-muted-foreground">Successful</dt>
              <dd className="mt-1 text-lg font-semibold">{detail.success_count}</dd>
            </div>
            <div className="rounded-lg border border-border bg-card p-3 shadow-sm">
              <dt className="text-muted-foreground">Last run</dt>
              <dd className="mt-1 text-sm font-medium">
                {detail.last_run_at ? when(detail.last_run_at) : "Never"}
              </dd>
            </div>
          </dl>

          <div>
            <h3 className="text-base font-semibold">Steps</h3>
            {detail.steps.length === 0 ? (
              <p className="mt-2 text-sm text-muted-foreground">This workflow has no steps.</p>
            ) : (
              <ol className="mt-3 grid gap-2 text-sm">
                {detail.steps.map((step, index) => (
                  <li
                    key={step.id}
                    className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 shadow-sm"
                  >
                    <span className="text-muted-foreground">{index + 1}.</span>
                    <span className="font-medium">{stepLabel(step.type, step.config)}</span>
                  </li>
                ))}
              </ol>
            )}
          </div>

          <div className="grid gap-3 rounded-xl border border-border bg-card p-4 text-sm shadow-sm">
            <h3 className="text-base font-semibold">Turn on or off</h3>
            {!detailStatusKnown && (
              <Notice>This workflow's status is not one this screen can show.</Notice>
            )}
            {detailStatusKnown && detailIsOn && pending === null && (
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-muted-foreground">On. It runs when its trigger fires.</span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => changeEnabled(false)}
                >
                  {busy ? "Saving…" : "Turn off"}
                </Button>
              </div>
            )}
            {detailStatusKnown && !detailIsOn && pending === null && (
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-muted-foreground">
                  {detail.status === "draft"
                    ? "Draft. It does not run until you turn it on."
                    : "Off. It does not run until you turn it on."}
                </span>
                <Button size="sm" disabled={busy} onClick={() => setPending("enable")}>
                  Turn on
                </Button>
              </div>
            )}
            {pending === "enable" && (
              <div className="flex flex-wrap items-center gap-3">
                <span className="w-full text-muted-foreground sm:w-auto">
                  Turn on this workflow? Once it is on, it runs with its trigger:{" "}
                  {triggerLabel(detail.trigger_type, detail.trigger_config)}. Messages still respect
                  consent and calling hours.
                </span>
                <Button size="sm" disabled={busy} onClick={() => changeEnabled(true)}>
                  {busy ? "Saving…" : "Confirm turn on"}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => setPending(null)}
                >
                  Cancel
                </Button>
              </div>
            )}
            {actionError && pending !== "delete" && <ErrorNotice message={actionError} />}
          </div>

          <div className="grid gap-3 rounded-xl border border-border bg-card p-4 text-sm shadow-sm">
            <h3 className="text-base font-semibold">Delete</h3>
            {pending !== "delete" ? (
              <div>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => setPending("delete")}
                >
                  Delete workflow
                </Button>
              </div>
            ) : (
              <div className="grid gap-3">
                <p className="text-muted-foreground">
                  Delete “{detail.name}”? It stops running and is removed from this list. Its run
                  history is no longer shown in OraOne, and this cannot be undone.
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button variant="destructive" size="sm" disabled={busy} onClick={removeWorkflow}>
                    {busy ? "Deleting…" : "Confirm delete"}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    onClick={() => setPending(null)}
                  >
                    Cancel
                  </Button>
                </div>
                {actionError && <ErrorNotice message={actionError} />}
              </div>
            )}
          </div>

          <div>
            <h3 className="text-base font-semibold">Run history</h3>
            <div className="mt-3">
              {runsError && (
                <ErrorNotice message={runsError} onRetry={() => setDetailKey((k) => k + 1)} />
              )}
              {!runs && !runsError && <ListSkeleton rows={2} label="Loading runs…" />}
              {runs && runs.length === 0 && (
                <EmptyState title="No runs yet.">
                  Each time this workflow runs, the run and what each step did appear here.
                </EmptyState>
              )}
              {runs && runs.length > 0 && (
                <ul className="grid gap-2" aria-label="Workflow runs">
                  {runs.map((run) => {
                    const open = openRunId === run.id;
                    return (
                      <li
                        key={run.id}
                        className="grid gap-2 rounded-xl border border-border bg-card px-4 py-3 text-sm shadow-sm"
                      >
                        <button
                          type="button"
                          aria-expanded={open}
                          onClick={() => setOpenRunId(open ? null : run.id)}
                          className="flex w-full flex-wrap items-center justify-between gap-2 rounded-md text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                        >
                          <span className="font-medium">{runStatusLabel(run.status)}</span>
                          <time className="text-muted-foreground" dateTime={run.created_at}>
                            {when(run.started_at ?? run.created_at)}
                          </time>
                        </button>
                        <p className="text-muted-foreground">
                          {run.steps_completed} of {run.steps_total} steps completed
                        </p>
                        {run.error_message && (
                          <p className="text-destructive">{run.error_message}</p>
                        )}

                        {open && (
                          <div className="grid gap-2 border-t border-border pt-3">
                            {runDetailError && (
                              <ErrorNotice
                                message={runDetailError}
                                onRetry={() => setRunKey((k) => k + 1)}
                              />
                            )}
                            {!runDetailError && (runDetail === null || runDetail.id !== run.id) && (
                              <Loading label="Loading steps…" />
                            )}
                            {runDetail && runDetail.id === run.id && (
                              <ol className="grid gap-2" aria-label="Steps in this run">
                                {runDetail.run_steps.map((step) => (
                                  <li
                                    key={step.id}
                                    className="grid gap-1 rounded-lg bg-muted px-3 py-2"
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <span className="font-medium">
                                        {runStepLabel(step, detail.steps)}
                                      </span>
                                      <span className="text-muted-foreground">
                                        {stepStatusLabel(step.status)}
                                      </span>
                                    </div>
                                    <p className="text-muted-foreground">
                                      Reason: {stepReason(step)}
                                    </p>
                                  </li>
                                ))}
                                {runDetail.run_steps.length === 0 && (
                                  <li className="text-muted-foreground">
                                    No steps were recorded for this run.
                                  </li>
                                )}
                              </ol>
                            )}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
