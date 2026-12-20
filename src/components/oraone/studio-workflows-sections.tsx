import type { Dispatch, FormEvent, SetStateAction } from "react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import {
  createWorkflow,
  deleteWorkflow,
  getWorkflow,
  getWorkflowRun,
  listWorkflowRuns,
  listWorkflows,
  setWorkflowEnabled,
  type CreateWorkflowInput,
  type Workflow,
  type WorkflowDetail,
  type WorkflowRun,
  type WorkflowRunDetail,
  type WorkflowStepInput,
} from "@/lib/api/workflows";
import {
  runStatusLabel,
  STEP_KIND_LABEL,
  stepLabel,
  stepReason,
  stepStatusLabel,
  triggerLabel,
  workflowStatusLabel,
} from "@/lib/workflow-status";
import { when } from "@/lib/studio-helpers";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { ProductGuide } from "./product-guide";
import { EmptyState, ErrorNotice, ListSkeleton, Loading, Notice, PageHeader } from "./studio-ui";
import {
  CHANNELS,
  CONDITION_OPS,
  FIELD_CLASS,
  MAX_WAIT_SECONDS,
  SCHEDULE_OPTIONS,
  STEP_KINDS,
  TRIGGER_CHOICES,
  UNIT_SECONDS,
  buildStep,
  buildTrigger,
  newDraft,
  runStepLabel,
  toSummary,
  type ConditionOp,
  type DraftStep,
  type PendingAction,
  type StepKind,
  type TriggerChoice,
  type WaitUnit,
} from "./studio-workflows-model";

export type WorkflowCreateFormProps = {
  draftName: string;
  setDraftName: Dispatch<SetStateAction<string>>;
  trigger: TriggerChoice;
  setTrigger: Dispatch<SetStateAction<TriggerChoice>>;
  every: string;
  setEvery: Dispatch<SetStateAction<string>>;
  drafts: DraftStep[];
  patchDraft: (id: number, patch: Partial<DraftStep>) => void;
  addDraft: (kind: StepKind) => void;
  removeDraft: (id: number) => void;
  submitting: boolean;
  formError: string;
  submitWorkflow: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  setCreating: Dispatch<SetStateAction<boolean>>;
  resetForm: () => void;
};

export function WorkflowCreateForm({
  draftName,
  setDraftName,
  trigger,
  setTrigger,
  every,
  setEvery,
  drafts,
  patchDraft,
  addDraft,
  removeDraft,
  submitting,
  formError,
  submitWorkflow,
  setCreating,
  resetForm,
}: WorkflowCreateFormProps) {
  return (
    <form
      onSubmit={submitWorkflow}
      aria-label="New workflow"
      className="mt-6 grid gap-5 rounded-xl border border-border bg-card p-4 shadow-sm"
    >
      <div className="grid gap-1 text-sm">
        <label htmlFor="workflow-name" className="font-medium">
          Workflow name
        </label>
        <input
          id="workflow-name"
          className={FIELD_CLASS}
          value={draftName}
          maxLength={200}
          onChange={(e) => setDraftName(e.target.value)}
          required
        />
      </div>

      <fieldset className="grid gap-2 text-sm">
        <legend className="font-medium">When it starts</legend>
        {TRIGGER_CHOICES.map((choice) => (
          <label
            key={choice.value}
            className="flex min-h-11 cursor-pointer items-start gap-3 rounded-lg border border-border px-3 py-2"
          >
            <input
              type="radio"
              name="workflow-trigger"
              value={choice.value}
              checked={trigger === choice.value}
              onChange={() => setTrigger(choice.value)}
              className="mt-1 size-4 shrink-0"
            />
            <span className="grid gap-0.5">
              <span className="font-medium">{choice.label}</span>
              <span className="text-muted-foreground">{choice.hint}</span>
            </span>
          </label>
        ))}
        {trigger === "schedule" && (
          <div className="grid gap-1">
            <label htmlFor="workflow-schedule" className="font-medium">
              How often
            </label>
            <select
              id="workflow-schedule"
              className={FIELD_CLASS}
              value={every}
              onChange={(e) => setEvery(e.target.value)}
            >
              <option value="">Choose an interval</option>
              {SCHEDULE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
        )}
      </fieldset>

      <fieldset className="grid gap-3 text-sm">
        <legend className="font-medium">Steps, in order</legend>
        {drafts.length === 0 && (
          <p className="text-muted-foreground">No steps yet. Add the first step below.</p>
        )}
        <ol className="grid gap-3">
          {drafts.map((draft, index) => {
            const label = STEP_KIND_LABEL[draft.kind] ?? draft.kind;
            const fieldId = (name: string) => `step-${draft.id}-${name}`;
            return (
              <li key={draft.id} className="grid gap-3 rounded-lg border border-border p-3">
                <div className="flex items-center justify-between gap-3">
                  <span className="font-medium">
                    Step {index + 1}: {label}
                  </span>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    aria-label={`Remove step ${index + 1}, ${label}`}
                    onClick={() => removeDraft(draft.id)}
                  >
                    Remove
                  </Button>
                </div>

                {draft.kind === "wait" && (
                  <div className="flex flex-wrap items-end gap-3">
                    <div className="grid gap-1">
                      <label htmlFor={fieldId("amount")} className="font-medium">
                        Wait for
                      </label>
                      <input
                        id={fieldId("amount")}
                        inputMode="numeric"
                        className={`${FIELD_CLASS} w-24`}
                        value={draft.amount}
                        onChange={(e) => patchDraft(draft.id, { amount: e.target.value })}
                      />
                    </div>
                    <div className="grid gap-1">
                      <label htmlFor={fieldId("unit")} className="font-medium">
                        Unit
                      </label>
                      <select
                        id={fieldId("unit")}
                        className={FIELD_CLASS}
                        value={draft.unit}
                        onChange={(e) => patchDraft(draft.id, { unit: e.target.value as WaitUnit })}
                      >
                        <option value="minutes">minutes</option>
                        <option value="hours">hours</option>
                        <option value="days">days</option>
                      </select>
                    </div>
                  </div>
                )}

                {draft.kind === "send_message" && (
                  <>
                    <div className="grid gap-1">
                      <label htmlFor={fieldId("channel")} className="font-medium">
                        Channel
                      </label>
                      <select
                        id={fieldId("channel")}
                        className={FIELD_CLASS}
                        value={draft.channel}
                        onChange={(e) => patchDraft(draft.id, { channel: e.target.value })}
                      >
                        <option value="">Choose a channel</option>
                        {CHANNELS.map((channel) => (
                          <option key={channel.value} value={channel.value}>
                            {channel.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="grid gap-1">
                      <label htmlFor={fieldId("message")} className="font-medium">
                        Message
                      </label>
                      <textarea
                        id={fieldId("message")}
                        rows={3}
                        maxLength={2000}
                        className={FIELD_CLASS}
                        value={draft.message}
                        onChange={(e) => patchDraft(draft.id, { message: e.target.value })}
                      />
                      <span className="text-muted-foreground">
                        Use {"{{lead.name}}"} to insert the lead's name.
                      </span>
                    </div>
                  </>
                )}

                {draft.kind === "create_task" && (
                  <>
                    <div className="grid gap-1">
                      <label htmlFor={fieldId("title")} className="font-medium">
                        Task title
                      </label>
                      <input
                        id={fieldId("title")}
                        className={FIELD_CLASS}
                        value={draft.title}
                        maxLength={200}
                        onChange={(e) => patchDraft(draft.id, { title: e.target.value })}
                      />
                    </div>
                    <div className="grid gap-1">
                      <label htmlFor={fieldId("description")} className="font-medium">
                        Description (optional)
                      </label>
                      <textarea
                        id={fieldId("description")}
                        rows={2}
                        className={FIELD_CLASS}
                        value={draft.description}
                        onChange={(e) => patchDraft(draft.id, { description: e.target.value })}
                      />
                    </div>
                  </>
                )}

                {draft.kind === "condition" && (
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="grid gap-1">
                      <label htmlFor={fieldId("left")} className="font-medium">
                        Value to check
                      </label>
                      <input
                        id={fieldId("left")}
                        className={FIELD_CLASS}
                        value={draft.left}
                        onChange={(e) => patchDraft(draft.id, { left: e.target.value })}
                      />
                    </div>
                    <div className="grid gap-1">
                      <label htmlFor={fieldId("op")} className="font-medium">
                        Condition
                      </label>
                      <select
                        id={fieldId("op")}
                        className={FIELD_CLASS}
                        value={draft.op}
                        onChange={(e) =>
                          patchDraft(draft.id, { op: e.target.value as ConditionOp })
                        }
                      >
                        {CONDITION_OPS.map((op) => (
                          <option key={op.value} value={op.value}>
                            {op.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    {CONDITION_OPS.find((o) => o.value === draft.op)?.needsRight !== false && (
                      <div className="grid gap-1">
                        <label htmlFor={fieldId("right")} className="font-medium">
                          Compared with
                        </label>
                        <input
                          id={fieldId("right")}
                          className={FIELD_CLASS}
                          value={draft.right}
                          onChange={(e) => patchDraft(draft.id, { right: e.target.value })}
                        />
                      </div>
                    )}
                    <p className="text-muted-foreground sm:col-span-3">
                      If the condition is not met, the run stops here and the remaining steps do not
                      run.
                    </p>
                  </div>
                )}
              </li>
            );
          })}
        </ol>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Add a step">
          {STEP_KINDS.map((kind) => (
            <Button
              key={kind}
              type="button"
              variant="outline"
              size="sm"
              onClick={() => addDraft(kind)}
            >
              {STEP_KIND_LABEL[kind]}
            </Button>
          ))}
        </div>
      </fieldset>

      {formError && <ErrorNotice message={formError} />}
      <p className="text-muted-foreground">
        New workflows are saved as drafts. Turn one on from its page when you are ready.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={submitting}>
          {submitting ? "Saving…" : "Create workflow"}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={submitting}
          onClick={() => {
            setCreating(false);
            resetForm();
          }}
        >
          Cancel
        </Button>
      </div>
    </form>
  );
}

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
