import { useEffect, useState, type FormEvent } from "react";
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
import { GrowthPage } from "./studio-growth-ui";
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
import { WorkflowCreateForm, WorkflowDetailSection } from "./studio-workflows-sections";

export function WorkflowsPage() {
  const workspace = useStudioWorkspace();
  const [workflows, setWorkflows] = useState<Workflow[] | null>(null);
  const [total, setTotal] = useState(0);
  const [listError, setListError] = useState("");
  const [listKey, setListKey] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [detail, setDetail] = useState<WorkflowDetail | null>(null);
  const [detailError, setDetailError] = useState("");
  const [runs, setRuns] = useState<WorkflowRun[] | null>(null);
  const [runsError, setRunsError] = useState("");
  const [detailKey, setDetailKey] = useState(0);

  const [openRunId, setOpenRunId] = useState<string | null>(null);
  const [runDetail, setRunDetail] = useState<WorkflowRunDetail | null>(null);
  const [runDetailError, setRunDetailError] = useState("");
  const [runKey, setRunKey] = useState(0);

  const [pending, setPending] = useState<PendingAction>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");

  const [creating, setCreating] = useState(false);
  const [draftName, setDraftName] = useState("");
  const [trigger, setTrigger] = useState<TriggerChoice>("manual");
  const [every, setEvery] = useState("");
  const [drafts, setDrafts] = useState<DraftStep[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");

  // Workflow list.
  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    listWorkflows(workspace.id)
      .then((res) => {
        if (cancelled) return;
        setWorkflows(Array.isArray(res.items) ? res.items : []);
        setTotal(typeof res.total === "number" ? res.total : 0);
        setListError("");
      })
      .catch((err) => {
        if (!cancelled) setListError(messageOf(err, "Couldn't load your workflows."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, listKey]);

  // A different selection must not show the previous workflow while loading.
  // Adjust during render; a detailKey refresh keeps the current detail and
  // any open run on screen instead of blanking them.
  const [detailFor, setDetailFor] = useState(selectedId);
  if (detailFor !== selectedId) {
    setDetailFor(selectedId);
    setDetail(null);
    setDetailError("");
    setRuns(null);
    setRunsError("");
    setPending(null);
    setActionError("");
    setOpenRunId(null);
  }

  // Selected workflow and its run history.
  useEffect(() => {
    if (!workspace.id || !selectedId) return;
    let cancelled = false;
    getWorkflow(workspace.id, selectedId)
      .then((row) => {
        if (cancelled) return;
        setDetail(row);
        setDetailError("");
      })
      .catch((err) => {
        if (!cancelled) setDetailError(messageOf(err, "Couldn't load this workflow."));
      });
    listWorkflowRuns(workspace.id, selectedId)
      .then((res) => {
        if (cancelled) return;
        setRuns(Array.isArray(res.items) ? res.items : []);
        setRunsError("");
      })
      .catch((err) => {
        if (!cancelled) setRunsError(messageOf(err, "Couldn't load this workflow's runs."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, selectedId, detailKey]);

  // A different open run must not show the previous run's steps.
  const [runDetailFor, setRunDetailFor] = useState(openRunId);
  if (runDetailFor !== openRunId) {
    setRunDetailFor(openRunId);
    setRunDetail(null);
    setRunDetailError("");
  }

  // Steps of one open run.
  useEffect(() => {
    if (!workspace.id || !openRunId) return;
    let cancelled = false;
    getWorkflowRun(workspace.id, openRunId)
      .then((row) => {
        if (cancelled) return;
        setRunDetail(row);
        setRunDetailError("");
      })
      .catch((err) => {
        if (!cancelled) setRunDetailError(messageOf(err, "Couldn't load this run's steps."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, openRunId, runKey]);

  async function changeEnabled(enable: boolean) {
    if (!workspace.id || !detail) return;
    setBusy(true);
    setActionError("");
    try {
      const updated = await setWorkflowEnabled(workspace.id, detail.id, enable);
      setDetail(updated);
      setWorkflows(
        (rows) => rows?.map((w) => (w.id === updated.id ? toSummary(updated) : w)) ?? rows,
      );
      setPending(null);
    } catch (err) {
      setActionError(
        messageOf(
          err,
          enable
            ? "Couldn't turn this workflow on. Its status was not changed."
            : "Couldn't turn this workflow off. Its status was not changed.",
        ),
      );
    } finally {
      setBusy(false);
    }
  }

  async function removeWorkflow() {
    if (!workspace.id || !detail) return;
    setBusy(true);
    setActionError("");
    try {
      await deleteWorkflow(workspace.id, detail.id);
      const removedId = detail.id;
      setWorkflows((rows) => rows?.filter((w) => w.id !== removedId) ?? rows);
      setTotal((count) => Math.max(0, count - 1));
      setSelectedId(null);
      setDetail(null);
      setPending(null);
    } catch (err) {
      setActionError(messageOf(err, "Couldn't delete this workflow. It was not deleted."));
    } finally {
      setBusy(false);
    }
  }

  function patchDraft(id: number, patch: Partial<DraftStep>) {
    setDrafts((list) => list.map((d) => (d.id === id ? { ...d, ...patch } : d)));
  }

  function addDraft(kind: StepKind) {
    setDrafts((list) => [...list, newDraft(kind)]);
  }

  function removeDraft(id: number) {
    setDrafts((list) => list.filter((d) => d.id !== id));
  }

  function resetForm() {
    setDraftName("");
    setTrigger("manual");
    setEvery("");
    setDrafts([]);
    setFormError("");
  }

  async function submitWorkflow(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace.id) return;
    const name = draftName.trim();
    const problems: string[] = [];
    if (!name) problems.push("Give the workflow a name.");
    if (drafts.length === 0) problems.push("Add at least one step.");

    const steps: WorkflowStepInput[] = [];
    for (const draft of drafts) {
      const built = buildStep(draft);
      if ("error" in built) problems.push(built.error);
      else steps.push(built.step);
    }

    const built = buildTrigger(trigger, every);
    if ("error" in built) problems.push(built.error);

    if (problems.length > 0 || "error" in built) {
      setFormError(problems.join(" "));
      return;
    }

    const input: CreateWorkflowInput = {
      name,
      trigger_type: built.trigger_type,
      trigger_config: built.trigger_config,
      steps,
    };
    setSubmitting(true);
    setFormError("");
    try {
      const created = await createWorkflow(workspace.id, input);
      setWorkflows((rows) => [toSummary(created), ...(rows ?? [])]);
      setTotal((count) => count + 1);
      resetForm();
      setCreating(false);
      setSelectedId(created.id);
    } catch (err) {
      setFormError(messageOf(err, "Couldn't create the workflow. Nothing was saved."));
    } finally {
      setSubmitting(false);
    }
  }

  // "Live" only when the workflow query returned data.
  const live = workflows !== null && listError === "";
  const selectedSummary = workflows?.find((w) => w.id === selectedId) ?? null;
  const detailIsOn = detail?.status === "active";
  const detailStatusKnown =
    detail !== null && ["active", "paused", "draft"].includes(detail.status);

  return (
    <StudioFrame>
      <GrowthPage>
        <PageHeader
          title="Workflows"
          description="Simple automations in plain words: when something happens, OraOne does the next step for you — like alerting you about a new lead or asking for a review after a visit."
          live={live}
          action={
            workspace.id ? (
              <Button
                variant="outline"
                aria-expanded={creating}
                onClick={() => {
                  setCreating((open) => !open);
                  setFormError("");
                }}
              >
                {creating ? "Close new workflow form" : "New workflow"}
              </Button>
            ) : undefined
          }
        />

        <ProductGuide
          whatItDoes="A workflow is a list of steps that run in order each time its trigger fires. Steps can wait, send a message, create a task or check a condition. Each run records what every step did and why."
          needs={[
            "A workspace. New workflows are saved as drafts and do nothing until you turn them on.",
            "Messaging set up for the channel a Send a message step uses. A step that cannot send records the reason.",
            "Messages still respect consent and calling hours: a contact who has not said yes is not messaged, and no message goes out between 21:00 and 08:00 in the contact's time zone.",
          ]}
          terms={[
            { term: "On", meaning: "The workflow runs when its trigger fires." },
            {
              term: "Off",
              meaning: "The workflow does not run. Its steps and run history are kept.",
            },
            { term: "Draft", meaning: "Saved but not turned on yet." },
            {
              term: "Skipped step",
              meaning:
                "The step chose not to act, for example because consent does not allow a message.",
            },
            {
              term: "Failed step",
              meaning: "The step could not do its work. The reason is shown.",
            },
          ]}
          termsHeading="Key terms"
        />

        {workspace.error && (
          <div className="mt-6">
            <Notice kind="error">{workspace.error}</Notice>
          </div>
        )}
        {workspace.loaded && !workspace.id && !workspace.error && (
          <p className="mt-6 text-muted-foreground">
            Create a workspace to start building workflows.
          </p>
        )}

        {creating && workspace.id && (
          <WorkflowCreateForm
            draftName={draftName}
            setDraftName={setDraftName}
            trigger={trigger}
            setTrigger={setTrigger}
            every={every}
            setEvery={setEvery}
            drafts={drafts}
            patchDraft={patchDraft}
            addDraft={addDraft}
            removeDraft={removeDraft}
            submitting={submitting}
            formError={formError}
            submitWorkflow={submitWorkflow}
            setCreating={setCreating}
            resetForm={resetForm}
          />
        )}

        {listError && (
          <div className="mt-4">
            <ErrorNotice
              message={listError}
              onRetry={workspace.id ? () => setListKey((k) => k + 1) : undefined}
            />
          </div>
        )}

        <div className="mt-5 grid gap-5">
          <section aria-labelledby="workflows-heading">
            <h2 id="workflows-heading" className="text-lg font-semibold">
              Your workflows
            </h2>
            <div className="mt-3">
              {workflows === null && !listError && workspace.id ? (
                <ListSkeleton rows={3} label="Loading workflows…" />
              ) : workflows && workflows.length === 0 ? (
                <EmptyState
                  title="No workflows yet."
                  action={
                    workspace.id && !creating ? (
                      <Button variant="outline" onClick={() => setCreating(true)}>
                        New workflow
                      </Button>
                    ) : undefined
                  }
                >
                  A workflow chains steps such as waiting, sending a message or creating a task.
                </EmptyState>
              ) : workflows ? (
                <>
                  <ul className="grid gap-2" aria-label="Workflows">
                    {workflows.map((workflow) => {
                      const selected = workflow.id === selectedId;
                      return (
                        <li key={workflow.id}>
                          <button
                            type="button"
                            aria-pressed={selected}
                            onClick={() => setSelectedId(workflow.id)}
                            className={`flex w-full items-center justify-between gap-3 rounded-xl border px-4 py-3 text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${selected ? "border-primary bg-accent" : "border-border bg-card"}`}
                          >
                            <span className="min-w-0">
                              <span className="block truncate font-medium">{workflow.name}</span>
                              <span className="mt-1 block text-sm text-muted-foreground">
                                {triggerLabel(workflow.trigger_type, workflow.trigger_config)}
                                {" · "}
                                {workflow.last_run_at
                                  ? `Last run ${when(workflow.last_run_at)}`
                                  : "Never run"}
                              </span>
                            </span>
                            <span className="shrink-0 rounded-full bg-muted px-2.5 py-0.5 text-sm">
                              {workflowStatusLabel(workflow.status)}
                            </span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                  {total > workflows.length && (
                    <p className="mt-3 text-sm text-muted-foreground">
                      Showing the newest {workflows.length} of {total} workflows.
                    </p>
                  )}
                </>
              ) : null}
            </div>
          </section>

          {selectedId && (
            <WorkflowDetailSection
              trigger={trigger}
              detail={detail}
              detailError={detailError}
              selectedSummary={selectedSummary}
              detailIsOn={detailIsOn}
              detailStatusKnown={detailStatusKnown}
              pending={pending}
              setPending={setPending}
              busy={busy}
              actionError={actionError}
              changeEnabled={changeEnabled}
              removeWorkflow={removeWorkflow}
              runs={runs}
              runsError={runsError}
              openRunId={openRunId}
              setOpenRunId={setOpenRunId}
              runDetail={runDetail}
              runDetailError={runDetailError}
              setRunKey={setRunKey}
              setDetailKey={setDetailKey}
            />
          )}
        </div>
      </GrowthPage>
    </StudioFrame>
  );
}
