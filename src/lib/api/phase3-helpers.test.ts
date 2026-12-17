import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "./client";
import { getLegalStatus, logoutAll } from "./auth";
import { replyToConversation, updateConversationStatus } from "./inbox";
import { patchLead } from "./leads";
import { deleteAgent, listAgentModels, updateAgent } from "./studio";
import { acceptInvitation, previewInvitation } from "./team";
import { updateWidgetBranding, type Widget } from "./widgets";

vi.mock("./client", () => ({ apiRequest: vi.fn() }));
const mock = vi.mocked(apiRequest);

beforeEach(() => {
  vi.clearAllMocks();
  mock.mockResolvedValue({} as never);
});

describe("Phase 3 typed API helpers", () => {
  it("agent model/greeting/language/KB update goes to PUT /agents/{id}", async () => {
    await updateAgent(
      "agent-1",
      {
        model: "vendor/model",
        greeting: "Hello",
        language: "te-IN",
        knowledge_base_ids: ["kb-1"],
      },
      "ws-1",
    );
    expect(mock).toHaveBeenCalledWith("/agents/agent-1", {
      method: "PUT",
      body: {
        model: "vendor/model",
        greeting: "Hello",
        language: "te-IN",
        knowledge_base_ids: ["kb-1"],
      },
      projectId: "ws-1",
    });
    await listAgentModels();
    expect(mock).toHaveBeenCalledWith("/agents/models");
    await deleteAgent("agent-1");
    expect(mock).toHaveBeenCalledWith("/agents/agent-1", { method: "DELETE" });
  });

  it("inbox reply and conversation status use their routes", async () => {
    await replyToConversation("ws-1", "conv-1", "Yes, between 9 and 1.");
    expect(mock).toHaveBeenCalledWith("/inbox/conversations/conv-1/replies", {
      method: "POST",
      body: { text: "Yes, between 9 and 1." },
      projectId: "ws-1",
    });
    await updateConversationStatus("conv-1", "completed");
    expect(mock).toHaveBeenCalledWith("/conversations/conv-1", {
      method: "PATCH",
      body: { status: "completed" },
    });
  });

  it("lead patch sends only the edited fields", async () => {
    await patchLead("ws-1", "lead-1", { notes: "Called", temperature: "hot" });
    expect(mock).toHaveBeenCalledWith("/leads/lead-1", {
      method: "PATCH",
      body: { notes: "Called", temperature: "hot" },
      projectId: "ws-1",
    });
  });

  it("widget branding merges into the current theme/settings (PUT is wholesale)", async () => {
    const widget = {
      id: "w-1",
      theme: { primary_color: "#111111", radius: "20px" },
      settings: { agent_name: "Ora AI", collect_leads: true },
    } as unknown as Widget;
    await updateWidgetBranding(widget, { theme: { primary_color: "#222222" } });
    expect(mock).toHaveBeenCalledWith("/widgets/w-1", {
      method: "PUT",
      body: {
        theme: { primary_color: "#222222", radius: "20px" },
        settings: { agent_name: "Ora AI", collect_leads: true },
      },
    });
  });

  it("invite preview encodes the token; accept posts it", async () => {
    await previewInvitation("a b+c");
    expect(mock).toHaveBeenCalledWith("/team/invite/preview?token=a%20b%2Bc");
    await acceptInvitation("tok");
    expect(mock).toHaveBeenCalledWith("/team/invite/accept", {
      method: "POST",
      body: { token: "tok" },
    });
  });

  it("logout-all and legal status use their routes", async () => {
    await logoutAll();
    expect(mock).toHaveBeenCalledWith("/auth/logout-all", { method: "POST", body: {} });
    await getLegalStatus();
    expect(mock).toHaveBeenCalledWith("/auth/legal");
  });
});
