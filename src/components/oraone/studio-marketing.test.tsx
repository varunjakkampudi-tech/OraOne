import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  cancelMarketingCampaign,
  getMarketingCampaign,
  listMarketingCampaigns,
  sendMarketingCampaign,
  type MarketingCampaign,
  type MarketingCampaignDetail,
} from "@/lib/api/marketing";
import { listLeads } from "@/lib/api/leads";
import { MarketingPage } from "./studio-marketing";

vi.mock("@tanstack/react-router", async () => {
  const { createElement } = await import("react");
  return {
    Link: ({ to, children, className }: { to: string; children?: ReactNode; className?: string }) =>
      createElement("a", { href: to, className }, children),
  };
});

vi.mock("./studio", async () => {
  const { createElement, Fragment } = await import("react");
  return {
    StudioFrame: ({ children }: { children?: ReactNode }) =>
      createElement(Fragment, null, children),
  };
});

vi.mock("@/lib/studio-workspace", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/studio-workspace")>();
  return {
    ...actual,
    useStudioWorkspace: () => ({
      id: "ws-1",
      name: "Workspace One",
      workspaces: [{ id: "ws-1", name: "Workspace One" }],
      error: "",
      loaded: true,
    }),
  };
});

vi.mock("@/lib/studio-helpers", () => ({
  when: () => "Today",
}));

vi.mock("@/lib/api/marketing", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/marketing")>();
  return {
    ...actual,
    listMarketingCampaigns: vi.fn(),
    getMarketingCampaign: vi.fn(),
    sendMarketingCampaign: vi.fn(),
    cancelMarketingCampaign: vi.fn(),
    createMarketingCampaign: vi.fn(),
  };
});

vi.mock("@/lib/api/leads", () => ({
  listLeads: vi.fn(),
}));

vi.mock("@/lib/api/retention", () => ({
  listRetentionCustomers: vi.fn(async () => ({
    segment: null,
    total: 1,
    counts: { all: 1, inactive: 0, repeat: 1, recent: 1 },
    truncated: false,
    customers: [
      {
        customer_key: "email:customer@example.com",
        name: "Repeat Customer",
        email: "customer@example.com",
        phone: null,
        segments: ["repeat", "recent"],
        first_seen_at: "2026-10-01T10:00:00Z",
        last_activity_at: "2026-10-17T10:00:00Z",
        days_since_last_activity: 0,
        visit_count: 3,
        lead_count: 1,
        conversation_count: 2,
        booking_request_count: 0,
        confirmed_booking_count: 0,
        open_booking_request_count: 0,
        last_service_name: null,
        next_action: "ask_review",
        next_action_text: "Ask for a review after the latest visit.",
        do_not_contact: false,
        do_not_contact_channels: [],
        lead_ids: [],
        conversation_ids: [],
        booking_request_ids: [],
      },
    ],
  })),
}));

const campaign: MarketingCampaign = {
  id: "camp-1",
  project_id: "ws-1",
  name: "Spring offer",
  channel: "email",
  subject: "Spring",
  body: "Our spring offer is live.",
  status: "draft",
  created_by: null,
  created_at: "2026-10-17T10:00:00Z",
  sent_count: 0,
  skipped_count: 1,
  failed_count: 0,
};

function detail(overrides: Partial<MarketingCampaignDetail> = {}): MarketingCampaignDetail {
  return {
    ...campaign,
    queued_count: 2,
    recipients: [
      {
        id: "r-1",
        lead_id: "l-1",
        lead_label: "Jane Doe",
        status: "queued",
        skip_reason: null,
        failure_reason: null,
        sent_at: null,
      },
      {
        id: "r-2",
        lead_id: "l-2",
        lead_label: "Sam Lee",
        status: "queued",
        skip_reason: null,
        failure_reason: null,
        sent_at: null,
      },
      {
        id: "r-3",
        lead_id: "l-3",
        lead_label: "Ana Ruiz",
        status: "skipped",
        skip_reason: "We do not have this contact's consent to reach out.",
        failure_reason: null,
        sent_at: null,
      },
    ],
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(listMarketingCampaigns).mockResolvedValue([campaign]);
  vi.mocked(getMarketingCampaign).mockResolvedValue(detail());
  vi.mocked(listLeads).mockResolvedValue([]);
});

async function openDraft() {
  render(<MarketingPage />);
  // Explicit wait: the default 1s findBy timeout flakes under CI load.
  const list = await screen.findByRole(
    "list",
    { name: "Marketing campaigns" },
    { timeout: 10_000 },
  );
  fireEvent.click(within(list).getByRole("button", { name: /Spring offer/ }));
  await screen.findByRole("heading", { name: "Recipients" }, { timeout: 10_000 });
}

describe("marketing send confirmation", () => {
  it("does not call the send API until the sender confirms", async () => {
    vi.mocked(sendMarketingCampaign).mockResolvedValue(
      detail({ status: "completed", sent_count: 2, queued_count: 0 }),
    );
    await openDraft();

    fireEvent.click(screen.getByRole("button", { name: "Send campaign" }));

    const dialog = screen.getByRole("alertdialog", { name: "Confirm send" });
    expect(within(dialog).getByText(/Send to 2 people by Email\?/)).toBeTruthy();
    expect(sendMarketingCampaign).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: "Confirm send" }));

    await waitFor(() => expect(sendMarketingCampaign).toHaveBeenCalledTimes(1));
    expect(sendMarketingCampaign).toHaveBeenCalledWith("ws-1", "camp-1");
  });

  it("keeps the campaign as a draft when the sender backs out", async () => {
    await openDraft();

    fireEvent.click(screen.getByRole("button", { name: "Send campaign" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep as draft" }));

    expect(screen.queryByRole("alertdialog", { name: "Confirm send" })).toBeNull();
    expect(screen.getByRole("button", { name: "Send campaign" })).toBeTruthy();
    expect(sendMarketingCampaign).not.toHaveBeenCalled();
  });

  it("disables send when no recipient can receive the message", async () => {
    vi.mocked(getMarketingCampaign).mockResolvedValue(detail({ queued_count: 0 }));
    await openDraft();

    expect(screen.getByRole("button", { name: "Send campaign" }).hasAttribute("disabled")).toBe(
      true,
    );
  });

  it("shows the plain-language skip reason for a skipped recipient", async () => {
    await openDraft();

    expect(
      screen.getByText("Reason: We do not have this contact's consent to reach out."),
    ).toBeTruthy();
  });

  it("shows the honest failure reason when no email provider is connected", async () => {
    vi.mocked(getMarketingCampaign).mockResolvedValue(
      detail({
        status: "completed",
        queued_count: 0,
        failed_count: 1,
        recipients: [
          {
            id: "r-9",
            lead_id: "l-9",
            lead_label: "Jane Doe",
            status: "failed",
            skip_reason: null,
            failure_reason: "No email delivery provider is connected yet",
            sent_at: null,
          },
        ],
      }),
    );
    await openDraft();

    expect(screen.getByText("Reason: No email delivery provider is connected yet")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send campaign" })).toBeNull();
  });
});

describe("marketing cancel confirmation", () => {
  it("cancels only after the second confirmation", async () => {
    vi.mocked(cancelMarketingCampaign).mockResolvedValue(detail({ status: "cancelled" }));
    await openDraft();

    fireEvent.click(screen.getByRole("button", { name: "Cancel campaign" }));
    expect(cancelMarketingCampaign).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Confirm cancel" }));
    await waitFor(() => expect(cancelMarketingCampaign).toHaveBeenCalledWith("ws-1", "camp-1"));
  });
});

describe("retention and loyalty section", () => {
  it("shows the stamp card and customer list from real retention records", async () => {
    render(<MarketingPage />);
    expect(
      await screen.findByRole(
        "heading",
        { name: "Loyalty Stamp Card Preview" },
        { timeout: 10_000 },
      ),
    ).toBeTruthy();
    expect(await screen.findByText("3 visits so far", {}, { timeout: 10_000 })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Customers to bring back" })).toBeTruthy();
    expect(screen.getByText(/Next step: Ask for a review/)).toBeTruthy();
    expect(screen.getByText("WhatsApp reminders — Coming soon")).toBeTruthy();
  });

  it("opens a review campaign preset from the quick action without sending", async () => {
    render(<MarketingPage />);
    const action = await screen.findByRole(
      "button",
      { name: /Review request/ },
      { timeout: 10_000 },
    );
    fireEvent.click(action);
    expect(await screen.findByDisplayValue("Post-visit review request")).toBeTruthy();
  });
});
