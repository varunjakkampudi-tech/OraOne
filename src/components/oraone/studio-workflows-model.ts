import {
  type Workflow,
  type WorkflowDetail,
  type WorkflowStep,
  type WorkflowStepInput,
} from "@/lib/api/workflows";
import { STEP_KIND_LABEL, stepLabel } from "@/lib/workflow-status";
import { when } from "@/lib/studio-helpers";

export const FIELD_CLASS =
  "rounded-md border border-input bg-background px-3 py-2 text-base sm:text-sm";

export type TriggerChoice = "manual" | "schedule" | "lead.created" | "message.received";

export const TRIGGER_CHOICES: ReadonlyArray<{ value: TriggerChoice; label: string; hint: string }> =
  [
    {
      value: "manual",
      label: "Started by hand",
      hint: "Runs only when someone starts it. Starting a run is not available on this screen yet.",
    },
    {
      value: "schedule",
      label: "On a schedule",
      hint: "Runs again at the interval you choose.",
    },
    { value: "lead.created", label: "When a lead is created", hint: "Runs for each new lead." },
    {
      value: "message.received",
      label: "When a message is received",
      hint: "Runs for each new incoming message.",
    },
  ];

export const SCHEDULE_OPTIONS = [
  { value: "hourly", label: "Every hour" },
  { value: "daily", label: "Every day" },
  { value: "weekly", label: "Every week" },
  { value: "monthly", label: "Every month" },
] as const;

export const STEP_KINDS = ["wait", "send_message", "create_task", "condition"] as const;
export type StepKind = (typeof STEP_KINDS)[number];

export type WaitUnit = "minutes" | "hours" | "days";
export const UNIT_SECONDS: Record<WaitUnit, number> = { minutes: 60, hours: 3600, days: 86400 };
export const MAX_WAIT_SECONDS = 30 * 86400;

export type ConditionOp = "contains" | "not_contains" | "eq" | "ne" | "gt" | "lt" | "nonempty";
export const CONDITION_OPS: ReadonlyArray<{
  value: ConditionOp;
  label: string;
  needsRight: boolean;
}> = [
  { value: "contains", label: "contains", needsRight: true },
  { value: "not_contains", label: "does not contain", needsRight: true },
  { value: "eq", label: "is equal to", needsRight: true },
  { value: "ne", label: "is not equal to", needsRight: true },
  { value: "gt", label: "is greater than", needsRight: true },
  { value: "lt", label: "is less than", needsRight: true },
  { value: "nonempty", label: "is not empty", needsRight: false },
];

// The four channels the send step can use (backend/app/services/workflow_senders.py).
export const CHANNELS = [
  { value: "email", label: "Email" },
  { value: "sms", label: "Text message (SMS)" },
  { value: "whatsapp", label: "WhatsApp (coming soon)" },
  { value: "instagram", label: "Instagram (coming soon)" },
] as const;

// One flat draft per step so every field can be edited without type juggling.
export type DraftStep = {
  id: number;
  kind: StepKind;
  amount: string;
  unit: WaitUnit;
  channel: string;
  message: string;
  title: string;
  description: string;
  left: string;
  op: ConditionOp;
  right: string;
};

let draftCounter = 0;

export function newDraft(kind: StepKind): DraftStep {
  draftCounter += 1;
  return {
    id: draftCounter,
    kind,
    amount: "1",
    unit: "hours",
    channel: "",
    message: "",
    title: "",
    description: "",
    left: "",
    op: "contains",
    right: "",
  };
}

/** Turns one draft into the step the API accepts, or says what is missing. */
export function buildStep(draft: DraftStep): { step: WorkflowStepInput } | { error: string } {
  const name = STEP_KIND_LABEL[draft.kind] ?? draft.kind;
  switch (draft.kind) {
    case "wait": {
      const amount = Number(draft.amount.trim());
      if (!Number.isInteger(amount) || amount < 1) {
        return { error: `${name}: enter a whole number of ${draft.unit}, 1 or more.` };
      }
      if (amount * UNIT_SECONDS[draft.unit] > MAX_WAIT_SECONDS) {
        return { error: `${name}: a wait can be at most 30 days.` };
      }
      return { step: { type: "wait", name, config: { [draft.unit]: amount } } };
    }
    case "send_message": {
      const message = draft.message.trim();
      if (!draft.channel) return { error: `${name}: choose a channel.` };
      if (!message) return { error: `${name}: write the message to send.` };
      return { step: { type: "send_message", name, config: { channel: draft.channel, message } } };
    }
    case "create_task": {
      const title = draft.title.trim();
      if (!title) return { error: `${name}: give the task a title.` };
      const description = draft.description.trim();
      return {
        step: {
          type: "create_task",
          name,
          config: description ? { title, description } : { title },
        },
      };
    }
    case "condition": {
      const left = draft.left.trim();
      const right = draft.right.trim();
      const needsRight = CONDITION_OPS.find((o) => o.value === draft.op)?.needsRight ?? true;
      if (!left) return { error: `${name}: enter the value to check.` };
      if (needsRight && !right) return { error: `${name}: enter the value to compare with.` };
      return {
        step: {
          type: "condition",
          name,
          config: { left, op: draft.op, right: needsRight ? right : "", stop_on_false: true },
        },
      };
    }
  }
}

export function buildTrigger(
  choice: TriggerChoice,
  every: string,
): { trigger_type: string; trigger_config: Record<string, unknown> } | { error: string } {
  switch (choice) {
    case "manual":
      return { trigger_type: "manual", trigger_config: {} };
    case "schedule":
      return every
        ? { trigger_type: "schedule", trigger_config: { every } }
        : { error: "Choose how often the workflow runs on its schedule." };
    case "lead.created":
      return { trigger_type: "event", trigger_config: { event: "lead.created" } };
    case "message.received":
      return { trigger_type: "event", trigger_config: { event: "message.received" } };
  }
}

/**
 * Run steps do not carry their config, so the kind comes from the workflow step they were
 * copied from (matched by step_id). Falls back to the step name the author gave it.
 */
export function runStepLabel(
  step: { step_id: string | null; type: string; name: string },
  definitionSteps: WorkflowStep[],
): string {
  const definition = definitionSteps.find((s) => s.id === step.step_id);
  return definition ? stepLabel(definition.type, definition.config) : step.name;
}

/** Keeps the summary fields of a detail response for the list. */
export function toSummary(detail: WorkflowDetail): Workflow {
  const { steps: _steps, ...summary } = detail;
  return summary;
}

export type PendingAction = "enable" | "delete" | null;
