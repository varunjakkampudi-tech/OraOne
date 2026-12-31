import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { listAllAdminAdministrators } from "@/lib/api/admin";
import {
  createAdminPrivacyRequest,
  listAdminPrivacyRequests,
  startAdminPrivacyVerification,
  type AdminPrivacyRequest,
  type AdminPrivacyRequestList,
} from "@/lib/api/admin-privacy";
import { AdminLivePrivacyRequests } from "./admin-privacy-requests";

vi.mock("@/lib/api/admin", () => ({
  listAllAdminAdministrators: vi.fn(),
}));

vi.mock("@/lib/api/admin-privacy", () => ({
  listAdminPrivacyRequests: vi.fn(),
  createAdminPrivacyRequest: vi.fn(),
  startAdminPrivacyVerification: vi.fn(),
  markAdminPrivacyVerified: vi.fn(),
  completeAdminPrivacyRequest: vi.fn(),
  rejectAdminPrivacyRequest: vi.fn(),
  reopenAdminPrivacyRequest: vi.fn(),
  assignAdminPrivacyRequest: vi.fn(),
}));

const received: AdminPrivacyRequest = {
  id: "request-1",
  request_type: "deletion",
  status: "received",
  source: "email",
  requester_email: "person@example.test",
  requester_name: "Example Person",
  subject_user_id: null,
  summary: "Asked to delete their account and data.",
  received_at: "2026-11-20T10:00:00Z",
  due_at: "2026-12-20T10:00:00Z",
  due_state: "overdue",
  assigned_to_user_id: null,
  assigned_at: null,
  identity_verified_at: null,
  identity_verified_by_user_id: null,
  status_changed_at: null,
  status_changed_by_user_id: null,
  completion_note: null,
  created_by_user_id: "admin-1",
  created_at: "2026-11-20T10:05:00Z",
};

const listing: AdminPrivacyRequestList = {
  items: [received],
  by_status: [
    { status: "received", count: 1 },
    { status: "identity_verification", count: 0 },
    { status: "in_progress", count: 0 },
    { status: "completed", count: 0 },
    { status: "rejected", count: 0 },
  ],
  overdue_count: 1,
  internal_target_days: 30,
  total: 1,
  limit: 50,
  offset: 0,
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(listAdminPrivacyRequests).mockResolvedValue(listing);
  vi.mocked(listAllAdminAdministrators).mockResolvedValue({
    items: [
      {
        id: "admin-1",
        email: "admin@example.test",
        full_name: "Platform Admin",
        role: "admin",
        status: "active",
      },
    ],
    total: 1,
    limit: 200,
    offset: 0,
  });
});

describe("privacy request queue", () => {
  it("shows the queue with honest limits and overdue state", async () => {
    render(<AdminLivePrivacyRequests />);

    expect(await screen.findByText(/Asked to delete their account/)).toBeTruthy();
    expect(screen.getByText(/no public intake form/)).toBeTruthy();
    expect(
      screen.getByText(/completing a row never exports, corrects or deletes data/),
    ).toBeTruthy();
    expect(screen.getByText(/internal 30-day operating target/)).toBeTruthy();
    expect(screen.getByText(/not a legal deadline/)).toBeTruthy();
    expect(screen.getByText(/Overdue against the internal target/)).toBeTruthy();
    expect(screen.getByText(/1 open request is overdue/)).toBeTruthy();
    // A received request offers verification first — no complete shortcut.
    expect(screen.getByRole("button", { name: "Start verification" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Complete" })).toBeNull();
  });

  it("starts verification only after confirmation and reloads", async () => {
    vi.mocked(startAdminPrivacyVerification).mockResolvedValue({
      request: { ...received, status: "identity_verification" },
      changed: true,
    });
    render(<AdminLivePrivacyRequests />);

    fireEvent.click(await screen.findByRole("button", { name: "Start verification" }));
    expect(
      await screen.findByText(/Verify the requester's identity outside this system/),
    ).toBeTruthy();
    expect(startAdminPrivacyVerification).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Start verification" }));
    await waitFor(() => expect(startAdminPrivacyVerification).toHaveBeenCalledWith("request-1"));
    expect(await screen.findByText(/now identity verification/)).toBeTruthy();
    // Initial load plus the post-write reload.
    expect(listAdminPrivacyRequests).toHaveBeenCalledTimes(2);
  });

  it("records a request through the confirmation dialog", async () => {
    vi.mocked(createAdminPrivacyRequest).mockResolvedValue({
      request: { ...received, id: "request-2", request_type: "access" },
      created: true,
    });
    render(<AdminLivePrivacyRequests />);

    await screen.findByText(/Asked to delete their account/);
    const recordButton = screen.getByRole("button", { name: "Record request" });
    expect((recordButton as HTMLButtonElement).disabled).toBe(true);

    fireEvent.change(screen.getByLabelText(/Requester email/), {
      target: { value: "second@example.test" },
    });
    fireEvent.change(screen.getByLabelText(/What was asked for/), {
      target: { value: "Asked what data is held about them." },
    });
    expect((recordButton as HTMLButtonElement).disabled).toBe(false);

    fireEvent.click(recordButton);
    expect(await screen.findByText(/Recording it changes no customer data/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Record request" }));

    await waitFor(() =>
      expect(createAdminPrivacyRequest).toHaveBeenCalledWith({
        request_type: "access",
        source: "email",
        requester_email: "second@example.test",
        summary: "Asked what data is held about them.",
      }),
    );
    expect(await screen.findByText(/recorded the access request as received/)).toBeTruthy();
  });

  it("shows an honest empty state", async () => {
    vi.mocked(listAdminPrivacyRequests).mockResolvedValue({
      ...listing,
      items: [],
      by_status: listing.by_status.map((row) => ({ ...row, count: 0 })),
      overdue_count: 0,
      total: 0,
    });
    render(<AdminLivePrivacyRequests />);

    expect(await screen.findByText(/No privacy requests have been recorded yet/)).toBeTruthy();
  });
});
