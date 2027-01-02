import { afterEach, describe, expect, it, vi } from "vitest";
import { API_BASE } from "@/lib/api/client";
import {
  downloadAdminInvoicesCsv,
  getAdminInvoice,
  listAdminInvoices,
} from "@/lib/api/admin-invoices";

function stubFetch(body: string, headers: Record<string, string> = {}) {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(body, { status: 200, headers });
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("admin invoices API", () => {
  it("lists records with filters and paging, read-only", async () => {
    const calls = stubFetch(JSON.stringify({ items: [], total: 0 }), {
      "Content-Type": "application/json",
    });
    await listAdminInvoices({ q: "acme clinics", status: "paid", limit: 50, offset: 100 });
    expect(calls.map((c) => c.url)).toEqual([
      `${API_BASE}/super-admin/invoices?q=acme+clinics&status=paid&limit=50&offset=100`,
    ]);
    expect(calls.every((c) => (c.init.method ?? "GET") === "GET")).toBe(true);
  });

  it("omits empty filters from the export request and saves the file", async () => {
    const calls = stubFetch("number,organization\n", {
      "Content-Type": "text/csv",
      "Content-Disposition": 'attachment; filename="oraone-invoices.csv"',
    });
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: vi.fn(() => "blob:invoices"),
      revokeObjectURL: vi.fn(),
    });
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    try {
      const result = await downloadAdminInvoicesCsv({ status: "void" });
      expect(result.filename).toBe("oraone-invoices.csv");
      expect(calls.map((c) => c.url)).toEqual([
        `${API_BASE}/super-admin/invoices/export.csv?status=void`,
      ]);
      expect(click).toHaveBeenCalledTimes(1);
    } finally {
      click.mockRestore();
    }
  });

  it("reads one invoice record by id, read-only", async () => {
    const calls = stubFetch(JSON.stringify({ id: "invoice-1" }), {
      "Content-Type": "application/json",
    });
    await getAdminInvoice("invoice-1");
    expect(calls.map((c) => c.url)).toEqual([`${API_BASE}/super-admin/invoices/invoice-1`]);
    expect(calls.every((c) => (c.init.method ?? "GET") === "GET")).toBe(true);
  });
});
