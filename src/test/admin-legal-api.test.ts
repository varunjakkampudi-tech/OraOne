import { afterEach, describe, expect, it, vi } from "vitest";
import { API_BASE } from "@/lib/api/client";
import { getAdminLegalDocumentDetail, getAdminLegalOverview } from "@/lib/api/admin-legal";

function stubFetch(body: string) {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(body, {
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

describe("admin legal API", () => {
  it("reads the overview, read-only", async () => {
    const calls = stubFetch(JSON.stringify({ documents: [] }));
    await getAdminLegalOverview();
    expect(calls.map((c) => c.url)).toEqual([`${API_BASE}/super-admin/legal`]);
    expect(calls.every((c) => (c.init.method ?? "GET") === "GET")).toBe(true);
  });

  it("reads one document detail with the document encoded, read-only", async () => {
    const calls = stubFetch(JSON.stringify({ document: "terms" }));
    await getAdminLegalDocumentDetail("terms");
    expect(calls.map((c) => c.url)).toEqual([`${API_BASE}/super-admin/legal/terms`]);
    expect(calls.every((c) => (c.init.method ?? "GET") === "GET")).toBe(true);
  });
});
