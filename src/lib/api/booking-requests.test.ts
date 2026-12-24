import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "./client";
import {
  listBookingRequests,
  parseBookingRequest,
  parseBookingRequestList,
  updateBookingRequest,
} from "./booking-requests";

vi.mock("./client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./client")>();
  return { ...actual, apiRequest: vi.fn() };
});

const row = {
  id: "00000000-0000-4000-8000-0000000000b1",
  organization_id: "00000000-0000-4000-8000-000000000001",
  project_id: "00000000-0000-4000-8000-000000000002",
  widget_id: null,
  conversation_id: null,
  lead_id: null,
  service_name: "Haircut",
  preferred_at: "2026-12-26T04:30:00Z",
  preferred_text: "Saturday morning",
  scheduled_at: null,
  contact_name: "Asha",
  contact_email: "asha@example.test",
  contact_phone: "+91 90000 00000",
  notes: "Please keep it short.",
  status: "requested",
  owner_note: null,
  status_changed_at: null,
  status_changed_by: null,
  source: "widget",
  created_at: "2026-12-24T10:00:00Z",
  updated_at: "2026-12-24T10:00:00Z",
};

describe("booking-requests client validation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("accepts a complete row and keeps unknown future fields out of the way", () => {
    const parsed = parseBookingRequest({ ...row, some_future_field: { nested: true } });
    expect(parsed.service_name).toBe("Haircut");
    expect(parsed.status).toBe("requested");
    expect(parsed.contact_email).toBe("asha@example.test");
  });

  it("fills absent optional fields with null", () => {
    const minimal = { ...row } as Record<string, unknown>;
    delete minimal["widget_id"];
    delete minimal["owner_note"];
    const parsed = parseBookingRequest(minimal);
    expect(parsed.widget_id).toBeNull();
    expect(parsed.owner_note).toBeNull();
  });

  it.each([
    ["a non-object", "nope"],
    ["null", null],
    ["a missing id", { ...row, id: undefined }],
    ["an empty service", { ...row, service_name: "  " }],
    ["an unknown status", { ...row, status: "pending" }],
    ["a non-string contact", { ...row, contact_phone: 9000000000 }],
    ["an unparseable preferred time", { ...row, preferred_at: "next week" }],
    ["an unparseable created_at", { ...row, created_at: "soon" }],
  ])("rejects %s instead of returning it to a screen", (_label, value) => {
    expect(() => parseBookingRequest(value)).toThrow(/incomplete/);
  });

  it("rejects a list response that is not a list", () => {
    expect(() => parseBookingRequestList({ items: [], total: 0 })).toThrow(/incomplete/);
    expect(() => parseBookingRequestList([row, { id: "broken" }])).toThrow(/incomplete/);
    expect(parseBookingRequestList([])).toEqual([]);
  });

  it("lists with the workspace scope and validates the answer", async () => {
    vi.mocked(apiRequest).mockResolvedValue([row]);
    const rows = await listBookingRequests("ws-1");
    expect(rows).toHaveLength(1);
    expect(apiRequest).toHaveBeenCalledWith("/booking-requests?limit=500", {
      projectId: "ws-1",
    });
  });

  it("turns a malformed list answer into a load error", async () => {
    vi.mocked(apiRequest).mockResolvedValue({ items: [] });
    await expect(listBookingRequests("ws-1")).rejects.toThrow(/incomplete/);
  });

  it("patches status and override, and validates the answer", async () => {
    vi.mocked(apiRequest).mockResolvedValue({ ...row, status: "confirmed" });
    const updated = await updateBookingRequest("ws-1", row.id, {
      status: "confirmed",
      override_slot_conflict: true,
    });
    expect(updated.status).toBe("confirmed");
    expect(apiRequest).toHaveBeenCalledWith(`/booking-requests/${row.id}`, {
      method: "PATCH",
      body: { status: "confirmed", override_slot_conflict: true },
      projectId: "ws-1",
    });
  });
});
