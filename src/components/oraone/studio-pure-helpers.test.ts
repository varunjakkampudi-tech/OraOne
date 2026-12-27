import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api/client";
import type { Lead } from "@/lib/api/leads";
import type { MarketingCampaign } from "@/lib/api/marketing";
import type { Agent, Project } from "@/lib/api/studio";
import type { WorkflowDetail, WorkflowStep } from "@/lib/api/workflows";
import { adminErrorMessage, num, when } from "./admin-live-helpers";
import { channelNote, isEditable, leadLabel, statusLabel } from "./studio-marketing-shared";
import { toAssistant, toWorkspace } from "./studio-shared";
import { runStepLabel, toSummary } from "./studio-workflows-model";

describe("admin live helpers", () => {
  it("never hides a 401 or 403 refusal behind the fallback", () => {
    expect(adminErrorMessage(new ApiError(403, "nope"), "fallback")).toContain(
      "does not have platform administrator access",
    );
    expect(adminErrorMessage(new ApiError(401, "nope"), "fallback")).toBe(
      "Your session ended. Sign in again to continue.",
    );
  });

  it("uses the server message for other API errors and the fallback otherwise", () => {
    expect(adminErrorMessage(new ApiError(500, "Server said this."), "fallback")).toBe(
      "Server said this.",
    );
    expect(adminErrorMessage(new Error("boom"), "fallback")).toBe("fallback");
    expect(adminErrorMessage("boom", "fallback")).toBe("fallback");
    expect(adminErrorMessage(null, "fallback")).toBe("fallback");
  });

  it("formats numbers and timestamps, with a dash for a missing time", () => {
    expect(num(0)).toBe("0");
    expect(num(1234567)).toBe((1234567).toLocaleString());
    expect(when(null)).toBe("—");
    expect(when("2026-12-27T10:00:00.000Z")).toBe(
      new Date("2026-12-27T10:00:00.000Z").toLocaleString(),
    );
  });
});

function campaign(status: MarketingCampaign["status"]): MarketingCampaign {
  return {
    id: "c1",
    project_id: "p1",
    name: "Festival offer",
    channel: "email",
    subject: null,
    body: "Hello",
    status,
    created_by: null,
    created_at: "2026-12-27T10:00:00.000Z",
    sent_count: 0,
    skipped_count: 0,
    failed_count: 0,
  };
}

function lead(partial: Partial<Lead>): Lead {
  return {
    id: "l1",
    name: null,
    email: null,
    phone: null,
    company: null,
    intent: null,
    message: null,
    source: "website",
    status: "new",
    temperature: "warm",
    score: 0,
    notes: null,
    created_at: "2026-12-27T10:00:00.000Z",
    updated_at: "2026-12-27T10:00:00.000Z",
    ...partial,
  };
}

describe("marketing shared helpers", () => {
  it("only drafts and scheduled campaigns are editable", () => {
    expect(isEditable(campaign("draft"))).toBe(true);
    expect(isEditable(campaign("scheduled"))).toBe(true);
    expect(isEditable(campaign("sending"))).toBe(false);
    expect(isEditable(campaign("completed"))).toBe(false);
    expect(isEditable(campaign("cancelled"))).toBe(false);
  });

  it("labels a lead by name, then email, then phone, then a plain fallback", () => {
    expect(leadLabel(lead({ name: "Asha", email: "a@example.com", phone: "9000000000" }))).toBe(
      "Asha",
    );
    expect(leadLabel(lead({ email: "a@example.com", phone: "9000000000" }))).toBe("a@example.com");
    expect(leadLabel(lead({ phone: "9000000000" }))).toBe("9000000000");
    expect(leadLabel(lead({}))).toBe("Unnamed lead");
    expect(leadLabel(lead({ name: "" }))).toBe("Unnamed lead");
  });

  it("shows API status values as plain words", () => {
    expect(statusLabel("draft")).toBe("Draft");
    expect(statusLabel("do_not_contact")).toBe("Do not contact");
    expect(statusLabel("follow-up--due")).toBe("Follow up due");
    expect(statusLabel("  queued  ")).toBe("Queued");
    expect(statusLabel("")).toBe("Unknown");
    expect(statusLabel("___")).toBe("Unknown");
  });

  it("states the opt-out wording each channel adds, and WhatsApp as not launched", () => {
    expect(channelNote("email")).toContain("unsubscribe link");
    expect(channelNote("email")).toContain("do-not-contact");
    expect(channelNote("sms")).toContain("Reply STOP to opt out.");
    expect(channelNote("whatsapp")).toContain("coming soon");
    expect(channelNote("whatsapp")).toContain("cannot be selected");
  });
});

function project(settings: Record<string, unknown>): Project {
  return {
    id: "p1",
    name: "Corner Store",
    slug: "corner-store",
    description: null,
    status: "active",
    is_default: true,
    settings,
    created_at: "2026-12-27T10:00:00.000Z",
    updated_at: "2026-12-27T10:00:00.000Z",
  };
}

function agent(partial: Partial<Agent>): Agent {
  return {
    id: "a1",
    organization_id: "o1",
    name: "Front desk",
    description: null,
    type: "chat",
    status: "active",
    model: "default",
    system_prompt: null,
    temperature: 0.5,
    language: "en",
    greeting: null,
    max_tokens: 512,
    ...partial,
  };
}

describe("studio shared mappers", () => {
  it("keeps a string website setting and drops anything else to null", () => {
    expect(toWorkspace(project({ website: "https://example.com" }))).toEqual({
      id: "p1",
      name: "Corner Store",
      website: "https://example.com",
    });
    expect(toWorkspace(project({})).website).toBeNull();
    expect(toWorkspace(project({ website: 42 })).website).toBeNull();
    expect(toWorkspace(project({ website: null })).website).toBeNull();
  });

  it("maps a known purpose description to itself", () => {
    const mapped = toAssistant(
      agent({ description: "Lead qualification", system_prompt: "Be brief." }),
    );
    expect(mapped.purpose).toBe("Lead qualification");
    expect(mapped.summary).toBe("Lead qualification");
    expect(mapped.instructions).toBe("Be brief.");
    expect(mapped.status).toBe("active");
  });

  it("keeps free-text descriptions as the summary instead of a bare Other", () => {
    const mapped = toAssistant(agent({ description: "  Answers menu questions  " }));
    expect(mapped.purpose).toBe("Other");
    expect(mapped.summary).toBe("Answers menu questions");
  });

  it("falls back to a plain summary and empty instructions when fields are missing", () => {
    for (const description of [null, "", "   "]) {
      const mapped = toAssistant(agent({ description }));
      expect(mapped.purpose).toBe("Other");
      expect(mapped.summary).toBe("Website assistant");
      expect(mapped.instructions).toBe("");
    }
  });
});

function definitionStep(partial: Partial<WorkflowStep>): WorkflowStep {
  return {
    id: "s1",
    workflow_id: "w1",
    order_index: 0,
    type: "delay",
    name: "Wait a day",
    config: {},
    created_at: "2026-12-27T10:00:00.000Z",
    updated_at: "2026-12-27T10:00:00.000Z",
    ...partial,
  };
}

describe("workflow run helpers", () => {
  it("labels a run step from its definition step kind", () => {
    const definitions = [
      definitionStep({ id: "s1", type: "delay" }),
      definitionStep({
        id: "s2",
        type: "notification",
        config: { action: "send_message" },
      }),
      definitionStep({ id: "s3", type: "transform", config: { action: "create_task" } }),
      definitionStep({ id: "s4", type: "condition" }),
    ];
    const run = (step_id: string) => ({ step_id, type: "stored", name: "Author name" });
    expect(runStepLabel(run("s1"), definitions)).toBe("Wait");
    expect(runStepLabel(run("s2"), definitions)).toBe("Send a message");
    expect(runStepLabel(run("s3"), definitions)).toBe("Create a task");
    expect(runStepLabel(run("s4"), definitions)).toBe("Check a condition");
  });

  it("falls back to the author name when no definition step matches", () => {
    const definitions = [definitionStep({ id: "s1" })];
    expect(runStepLabel({ step_id: null, type: "delay", name: "Author name" }, definitions)).toBe(
      "Author name",
    );
    expect(
      runStepLabel({ step_id: "missing", type: "delay", name: "Author name" }, definitions),
    ).toBe("Author name");
    expect(runStepLabel({ step_id: "s1", type: "delay", name: "Author name" }, [])).toBe(
      "Author name",
    );
  });

  it("labels an unrecognised stored kind as an other step, not a guess", () => {
    const definitions = [definitionStep({ id: "s9", type: "webhook", config: {} })];
    expect(runStepLabel({ step_id: "s9", type: "webhook", name: "Ping" }, definitions)).toBe(
      "Other step",
    );
  });

  it("drops steps when keeping a workflow summary for the list", () => {
    const detail: WorkflowDetail = {
      id: "w1",
      organization_id: "o1",
      name: "Welcome leads",
      description: null,
      status: "active",
      trigger_type: "event",
      trigger_config: { event: "lead.created" },
      created_by: null,
      run_count: 3,
      success_count: 2,
      last_run_at: null,
      created_at: "2026-12-27T10:00:00.000Z",
      updated_at: "2026-12-27T10:00:00.000Z",
      steps: [definitionStep({})],
    };
    const summary = toSummary(detail);
    expect(summary).not.toHaveProperty("steps");
    expect(summary).toMatchObject({ id: "w1", name: "Welcome leads", run_count: 3 });
    expect(detail.steps).toHaveLength(1);
  });
});
