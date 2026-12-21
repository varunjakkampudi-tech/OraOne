import { describe, expect, it } from "vitest";
import {
  runStatusLabel,
  stepKind,
  stepLabel,
  stepReason,
  stepStatusLabel,
  triggerLabel,
  workflowStatusLabel,
} from "./workflow-status";

describe("workflow status labels", () => {
  it("labels every stored workflow, run and step status", () => {
    expect(workflowStatusLabel("active")).toBe("On");
    expect(workflowStatusLabel("paused")).toBe("Off");
    expect(workflowStatusLabel("draft")).toBe("Draft");
    expect(runStatusLabel("queued")).toBe("Queued");
    expect(runStatusLabel("awaiting_approval")).toBe("Waiting for approval");
    expect(runStatusLabel("cancelled")).toBe("Cancelled");
    expect(stepStatusLabel("pending")).toBe("Not started");
    expect(stepStatusLabel("skipped")).toBe("Skipped");
  });

  it("shows Unknown rather than guessing at unstored values", () => {
    expect(workflowStatusLabel("archived")).toBe("Unknown");
    expect(runStatusLabel("")).toBe("Unknown");
    expect(stepStatusLabel("exploded")).toBe("Unknown");
  });
});

describe("stepKind and stepLabel", () => {
  it("maps stored type/action pairs back to the authored kind", () => {
    expect(stepKind("delay", {})).toBe("wait");
    expect(stepKind("notification", { action: "send_message" })).toBe("send_message");
    expect(stepKind("transform", { action: "create_task" })).toBe("create_task");
    expect(stepKind("condition", {})).toBe("condition");
  });

  it("does not remap when the stored action differs or is not a string", () => {
    expect(stepKind("notification", { action: "send_email" })).toBe("notification");
    expect(stepKind("transform", { action: 7 })).toBe("transform");
    expect(stepKind("transform", {})).toBe("transform");
  });

  it("labels known kinds and falls back for anything else", () => {
    expect(stepLabel("delay", {})).toBe("Wait");
    expect(stepLabel("notification", { action: "send_message" })).toBe("Send a message");
    expect(stepLabel("condition", {})).toBe("Check a condition");
    expect(stepLabel("webhook", {})).toBe("Other step");
  });
});

describe("stepReason", () => {
  it("prefers the recorded error message", () => {
    expect(stepReason({ error_message: "Provider refused", output: { reason: "other" } })).toBe(
      "Provider refused",
    );
  });

  it("falls back to the reason recorded in the output", () => {
    expect(stepReason({ error_message: null, output: { reason: "Condition was false" } })).toBe(
      "Condition was false",
    );
  });

  it("never invents a reason", () => {
    expect(stepReason({ error_message: null, output: {} })).toBe("No reason was recorded.");
    expect(stepReason({ error_message: "", output: { reason: "   " } })).toBe(
      "No reason was recorded.",
    );
    expect(stepReason({ error_message: null, output: { reason: 42 } })).toBe(
      "No reason was recorded.",
    );
  });
});

describe("triggerLabel", () => {
  it("labels manual, schedule and known event triggers", () => {
    expect(triggerLabel("manual", {})).toBe("Started by hand");
    expect(triggerLabel("schedule", { every: "daily" })).toBe("Runs every day");
    expect(triggerLabel("schedule", { every: "hourly" })).toBe("Runs every hour");
    expect(triggerLabel("event", { event: "lead.created" })).toBe("When a lead is created");
    expect(triggerLabel("event", { event: "message.received" })).toBe("When a message is received");
  });

  it("stays honest about unrecognised trigger configuration", () => {
    expect(triggerLabel("schedule", { every: "fortnightly" })).toBe("Runs on a schedule");
    expect(triggerLabel("schedule", {})).toBe("Runs on a schedule");
    expect(triggerLabel("event", { event: "invoice.paid" })).toBe("Unknown trigger");
    expect(triggerLabel("webhook", {})).toBe("Unknown trigger");
  });
});
