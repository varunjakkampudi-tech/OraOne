import { describe, expect, it } from "vitest";
import { buildStep, buildTrigger, newDraft } from "./studio-workflows-model";

describe("workflow model", () => {
  it("builds a valid wait step and rejects over-long waits", () => {
    const draft = { ...newDraft("wait"), amount: "2", unit: "hours" as const };
    expect(buildStep(draft)).toEqual({
      step: { type: "wait", name: expect.any(String), config: { hours: 2 } },
    });
    expect(buildStep({ ...draft, amount: "31", unit: "days" })).toHaveProperty("error");
    expect(buildStep({ ...draft, amount: "0" })).toHaveProperty("error");
  });
  it("requires channel and message for send_message", () => {
    const draft = newDraft("send_message");
    expect(buildStep(draft)).toHaveProperty("error");
    expect(buildStep({ ...draft, channel: "whatsapp", message: " Hi " })).toMatchObject({
      step: { config: { channel: "whatsapp", message: "Hi" } },
    });
  });
  it("builds triggers and requires a schedule interval", () => {
    expect(buildTrigger("manual", "")).toEqual({ trigger_type: "manual", trigger_config: {} });
    expect(buildTrigger("schedule", "")).toHaveProperty("error");
    expect(buildTrigger("lead.created", "")).toEqual({
      trigger_type: "event",
      trigger_config: { event: "lead.created" },
    });
  });
});
