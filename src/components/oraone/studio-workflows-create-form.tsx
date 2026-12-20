import type { Dispatch, FormEvent, SetStateAction } from "react";
import { Button } from "@/components/ui/button";
import { STEP_KIND_LABEL } from "@/lib/workflow-status";
import { ErrorNotice } from "./studio-ui";
import {
  CHANNELS,
  CONDITION_OPS,
  FIELD_CLASS,
  SCHEDULE_OPTIONS,
  STEP_KINDS,
  TRIGGER_CHOICES,
  type ConditionOp,
  type DraftStep,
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
