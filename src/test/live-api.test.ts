import { afterEach, describe, expect, it, vi } from "vitest";
import { API_BASE } from "@/lib/api/client";
import { listLeads, updateLeadStatus } from "@/lib/api/leads";
import {
  assignConversation,
  deleteConversation,
  exportConversation,
  listConversations,
  listMessages,
} from "@/lib/api/inbox";

function stubFetch(body: unknown = []) {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(JSON.stringify(body), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("live API calls", () => {
  it("scopes lead lists to the workspace and filters by status", async () => {
    const calls = stubFetch([]);
    await listLeads("ws-1", "won");
    expect(calls[0]?.url).toBe(`${API_BASE}/leads?limit=200&sort=-created_at&status=won`);
    expect(new Headers(calls[0]?.init.headers).get("X-Project-Id")).toBe("ws-1");
  });

  it("omits the status filter when showing all leads", async () => {
    const calls = stubFetch([]);
    await listLeads("ws-1");
    expect(calls[0]?.url).not.toContain("status=");
  });

  it("updates one lead's status with PATCH", async () => {
    const calls = stubFetch({ id: "lead-1", status: "qualified" });
    await updateLeadStatus("ws-1", "lead-1", "qualified");
    expect(calls[0]?.url).toBe(`${API_BASE}/leads/lead-1`);
    expect(calls[0]?.init.method).toBe("PATCH");
    expect(calls[0]?.init.body).toBe(JSON.stringify({ status: "qualified" }));
  });

  it("requests recent conversations for the inbox", async () => {
    const calls = stubFetch([]);
    await listConversations(50);
    expect(calls[0]?.url).toBe(`${API_BASE}/conversations?limit=50&sort=recent`);
  });

  it("requests the messages of one conversation", async () => {
    const calls = stubFetch([]);
    await listMessages("conv-9");
    expect(calls[0]?.url).toBe(`${API_BASE}/conversations/conv-9/messages?limit=500`);
  });

  it("exports a conversation transcript with the backend filename", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        calls.push(String(input));
        return new Response("# Conversation", {
          status: 200,
          headers: {
            "Content-Type": "text/markdown",
            "Content-Disposition": 'attachment; filename="conversation-conv-9.md"',
          },
        });
      }),
    );
    const { blob, filename } = await exportConversation("conv-9", "markdown");
    expect(calls[0]).toBe(`${API_BASE}/conversations/conv-9/export?format=markdown`);
    expect(filename).toBe("conversation-conv-9.md");
    expect(await blob.text()).toBe("# Conversation");
  });

  it("surfaces the backend error when an export is not allowed", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(JSON.stringify({ detail: "Conversation not found." }), {
            status: 404,
            headers: { "Content-Type": "application/json" },
          }),
      ),
    );
    await expect(exportConversation("conv-x", "json")).rejects.toThrow("Conversation not found.");
  });

  it("assigns a conversation to a teammate and unassigns with null", async () => {
    const calls = stubFetch({ id: "conv-9", assigned_to: "user-2" });
    const updated = await assignConversation("conv-9", "user-2");
    expect(updated.assigned_to).toBe("user-2");
    expect(calls[0]?.url).toBe(`${API_BASE}/conversations/conv-9/assign`);
    expect(calls[0]?.init.method).toBe("POST");
    expect(calls[0]?.init.body).toBe(JSON.stringify({ user_id: "user-2" }));

    const unassignCalls = stubFetch({ id: "conv-9", assigned_to: null });
    await assignConversation("conv-9", null);
    expect(unassignCalls[0]?.init.body).toBe(JSON.stringify({ user_id: null }));
  });

  it("deletes a conversation by id", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        calls.push({ url: String(input), init: init ?? {} });
        return new Response(null, { status: 204 });
      }),
    );
    await expect(deleteConversation("conv-9")).resolves.toBeUndefined();
    expect(calls[0]?.url).toBe(`${API_BASE}/conversations/conv-9`);
    expect(calls[0]?.init.method).toBe("DELETE");
  });
});
