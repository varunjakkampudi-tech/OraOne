import { afterEach, describe, expect, it, vi } from "vitest";
import { API_BASE } from "@/lib/api/client";
import { createApiKey, deleteApiKey, listApiKeys } from "@/lib/api/api-keys";
import {
  getAnalyticsOverview,
  getDailyReportSettings,
  updateDailyReportSettings,
} from "@/lib/api/analytics";
import { listLeadFollowUps } from "@/lib/api/leads";
import { deleteAccount, exportAccountData, updateProfileName } from "@/lib/api/account";

function stubFetch(body: unknown = {}) {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(body === undefined ? null : JSON.stringify(body), {
        status: body === undefined ? 204 : 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("API key calls", () => {
  it("lists keys for one workspace", async () => {
    const calls = stubFetch({ keys: [], scopes: [] });
    await listApiKeys("ws-1");
    expect(calls[0]?.url).toBe(`${API_BASE}/api-keys`);
    expect(new Headers(calls[0]?.init.headers).get("X-Project-Id")).toBe("ws-1");
  });

  it("creates a key with the chosen scopes", async () => {
    const calls = stubFetch({ key: "ork_x", api_key: {} });
    await createApiKey("ws-1", { name: "Site", scopes: ["chat:read"] });
    expect(calls[0]?.init.method).toBe("POST");
    expect(calls[0]?.init.body).toBe(JSON.stringify({ name: "Site", scopes: ["chat:read"] }));
  });

  it("deletes a key by id", async () => {
    const calls = stubFetch(undefined);
    await deleteApiKey("key-7");
    expect(calls[0]?.url).toBe(`${API_BASE}/api-keys/key-7`);
    expect(calls[0]?.init.method).toBe("DELETE");
  });
});

describe("analytics and account calls", () => {
  it("requests the overview for a period", async () => {
    const calls = stubFetch({});
    await getAnalyticsOverview("ws-1", 7);
    expect(calls[0]?.url).toBe(`${API_BASE}/analytics/overview?days=7`);
  });

  it("requests due follow-ups for one workspace", async () => {
    const calls = stubFetch([]);
    await listLeadFollowUps("ws-1", true);
    expect(calls[0]?.url).toBe(`${API_BASE}/leads/follow-ups?due_only=true&limit=500`);
    expect(new Headers(calls[0]?.init.headers).get("X-Project-Id")).toBe("ws-1");
  });

  it("reads and updates the daily report email setting", async () => {
    const calls = stubFetch({
      enabled: true,
      timezone: "Asia/Kolkata",
      send_hour_local: 8,
      delivery_configured: true,
    });
    await getDailyReportSettings();
    expect(calls[0]?.url).toBe(`${API_BASE}/analytics/daily-report/settings`);
    await updateDailyReportSettings(true, "Asia/Kolkata");
    expect(calls[1]?.url).toBe(`${API_BASE}/analytics/daily-report/settings`);
    expect(calls[1]?.init.method).toBe("PUT");
    expect(calls[1]?.init.body).toBe(JSON.stringify({ enabled: true, timezone: "Asia/Kolkata" }));
  });

  it("rejects a malformed daily report setting instead of crashing the page", async () => {
    stubFetch([]);
    await expect(getDailyReportSettings()).rejects.toThrow(
      "Daily report setting response was incomplete.",
    );
  });

  it("updates the display name with PATCH", async () => {
    const calls = stubFetch({ name: "Ada" });
    await updateProfileName("Ada");
    expect(calls[0]?.url).toBe(`${API_BASE}/auth/profile`);
    expect(calls[0]?.init.method).toBe("PATCH");
    expect(calls[0]?.init.body).toBe(JSON.stringify({ full_name: "Ada" }));
  });

  it("exports the caller's own account data", async () => {
    const calls = stubFetch({ account: { email: "ada@example.com" } });
    await exportAccountData();
    expect(calls[0]?.url).toBe(`${API_BASE}/auth/account/export`);
    expect(calls[0]?.init.method).toBe("GET");
  });

  it("deletes the account with the typed confirmation", async () => {
    const calls = stubFetch({ message: "Your account has been deleted." });
    await deleteAccount("ada@example.com");
    expect(calls[0]?.url).toBe(`${API_BASE}/auth/account`);
    expect(calls[0]?.init.method).toBe("DELETE");
    expect(calls[0]?.init.body).toBe(
      JSON.stringify({ confirm_email: "ada@example.com", confirmation: "DELETE" }),
    );
  });
});
