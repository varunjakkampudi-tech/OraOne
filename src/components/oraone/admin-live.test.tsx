import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/client";
import {
  acknowledgeAdminSecurityEvent,
  assignAdminSupportTicket,
  changeAdminUserRole,
  createAdminSupportTicketReply,
  getAdminEntitlementsOverview,
  getAdminUser,
  getAdminSecurity,
  getAdminSecurityEvent,
  listAdminGlobalFlags,
  listAdminContactSubmissions,
  listAdminOrganizations,
  listAdminSupportTicketReplies,
  listAdminOrgEntitlements,
  listAdminProducts,
  listAdminUsers,
  listAllAdminAdministrators,
  patchAdminGlobalFlag,
  patchAdminOrgEntitlement,
  patchAdminProduct,
  reactivateAdminUser,
  reopenAdminSupportTicket,
  resolveAdminSecurityEvent,
  resolveAdminSupportTicket,
  signOutAdminUser,
  startAdminSupportTicket,
  suspendAdminUser,
  type AdminContactSubmission,
  type AdminProduct,
  type AdminSecurity,
  type AdminSecurityEventDetail,
} from "@/lib/api/admin";
import {
  AdminLiveEntitlements,
  AdminLiveFeatureFlags,
  AdminLiveProducts,
  AdminLiveSecurity,
  AdminLiveSupport,
  AdminLiveUsers,
} from "./admin-live";

vi.mock("@tanstack/react-router", async () => {
  const { createElement } = await import("react");
  return {
    Link: ({ children, to }: { children?: ReactNode; to?: string }) =>
      createElement("a", { href: typeof to === "string" ? to : "#" }, children),
  };
});

vi.mock("@/lib/api/admin", () => ({
  acknowledgeAdminSecurityEvent: vi.fn(),
  assignAdminSupportTicket: vi.fn(),
  changeAdminUserRole: vi.fn(),
  createAdminSupportTicketReply: vi.fn(),
  isPlatformAdminRole: (role: string | null | undefined) =>
    role === "super_admin" || role === "admin",
  getAdminBilling: vi.fn(),
  getAdminConsoleHealth: vi.fn(),
  getAdminEntitlementsOverview: vi.fn(),
  getAdminInfrastructure: vi.fn(),
  getAdminOrganization: vi.fn(),
  getAdminUser: vi.fn(),
  getAdminOverview: vi.fn(),
  getAdminSecurity: vi.fn(),
  getAdminSecurityEvent: vi.fn(),
  getAdminUsage: vi.fn(),
  listAdminAuditLogs: vi.fn(),
  listAdminContactSubmissions: vi.fn(),
  listAdminSupportTicketReplies: vi.fn(),
  listAdminGlobalFlags: vi.fn(),
  listAdminOrganizations: vi.fn(),
  listAdminOrgEntitlements: vi.fn(),
  listAdminProducts: vi.fn(),
  listAdminUsers: vi.fn(),
  listAllAdminAdministrators: vi.fn(),
  patchAdminGlobalFlag: vi.fn(),
  patchAdminOrgEntitlement: vi.fn(),
  patchAdminProduct: vi.fn(),
  reactivateAdminUser: vi.fn(),
  reopenAdminSupportTicket: vi.fn(),
  resolveAdminSecurityEvent: vi.fn(),
  resolveAdminSupportTicket: vi.fn(),
  signOutAdminUser: vi.fn(),
  startAdminSupportTicket: vi.fn(),
  suspendAdminUser: vi.fn(),
}));
vi.mock("@/lib/api/admin-logs", () => ({ listAdminErrors: vi.fn() }));

const product: AdminProduct = {
  id: "prod-1",
  key: "ai-chat",
  slug: "ai-chat",
  name: "AI Chat",
  display_name: "AI Chat",
  description: "",
  status: "ga",
  visibility: "visible",
  version: "1.0.0",
  default_enabled: true,
  updated_at: null,
};

beforeEach(() => {
  vi.clearAllMocks();
});

describe("product registry writes", () => {
  it("asks for confirmation, sends only changed fields, shows server state", async () => {
    vi.mocked(listAdminProducts).mockResolvedValue([product]);
    vi.mocked(patchAdminProduct).mockResolvedValue({
      before: product,
      after: { ...product, status: "maintenance" },
    });
    render(<AdminLiveProducts />);

    const status = await screen.findByLabelText("AI Chat status");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.change(status, { target: { value: "maintenance" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    // Confirmation first: nothing is sent until the admin confirms.
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByText(/status ga → maintenance/)).toBeInTheDocument();
    expect(patchAdminProduct).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Save product" }));
    await waitFor(() =>
      expect(patchAdminProduct).toHaveBeenCalledWith("ai-chat", { status: "maintenance" }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Saved. The server confirmed AI Chat is now maintenance.",
    );
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("keeps the dialog open with the server error and claims no success", async () => {
    vi.mocked(listAdminProducts).mockResolvedValue([product]);
    vi.mocked(patchAdminProduct).mockRejectedValue(
      new ApiError(403, "Platform administrator access required."),
    );
    render(<AdminLiveProducts />);

    fireEvent.change(await screen.findByLabelText("AI Chat visibility"), {
      target: { value: "hidden" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save product" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "does not have platform administrator access",
    );
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});

describe("feature flag writes", () => {
  it("validates rollout and patches only after confirmation", async () => {
    const flag = {
      id: "flag-1",
      key: "new_ui",
      label: "New UI",
      description: "",
      enabled: true,
      rollout_percentage: 100,
      environment: "production",
    };
    vi.mocked(listAdminGlobalFlags).mockResolvedValue([flag]);
    vi.mocked(patchAdminGlobalFlag).mockResolvedValue({
      id: "flag-1",
      key: "new_ui",
      enabled: true,
      rollout_percentage: 25,
      environment: "production",
    });
    render(<AdminLiveFeatureFlags />);

    const rollout = await screen.findByLabelText("New UI rollout percentage");
    fireEvent.change(rollout, { target: { value: "150" } });
    expect(screen.getByText(/Enter 0–100/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();

    fireEvent.change(rollout, { target: { value: "25" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/rollout 100% → 25%/)).toBeInTheDocument();
    expect(patchAdminGlobalFlag).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Save flag" }));

    await waitFor(() =>
      expect(patchAdminGlobalFlag).toHaveBeenCalledWith("new_ui", { rollout_percentage: 25 }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent("25% rollout");
  });
});

describe("organization entitlement writes", () => {
  it("loads an organization, confirms, patches and re-reads effective access", async () => {
    vi.mocked(getAdminEntitlementsOverview).mockResolvedValue({
      total_orgs: 1,
      products: [
        {
          key: "ai-chat",
          name: "AI Chat",
          status: "ga",
          version: "1.0.0",
          default_enabled: true,
          total_orgs: 1,
          enabled_orgs: 1,
          disabled_orgs: 0,
          overrides: 0,
          overrides_enabled: 0,
          overrides_disabled: 0,
        },
      ],
    });
    vi.mocked(listAdminOrganizations).mockResolvedValue({
      items: [
        {
          id: "org-1",
          name: "Example Org",
          slug: "example",
          plan: null,
          owner_email: null,
          members: 1,
          agents: 0,
          conversations: 0,
          subscription_status: null,
          logo_url: null,
          created_at: null,
        },
      ],
      total: 1,
      limit: 100,
      offset: 0,
    });
    const entitlement = {
      ...product,
      enabled: true,
      has_override: false,
      override_enabled: null,
      maintenance: false,
      coming_soon: false,
      beta: false,
      preview: false,
      deprecated: false,
    };
    vi.mocked(listAdminOrgEntitlements)
      .mockResolvedValueOnce([entitlement])
      .mockResolvedValueOnce([
        { ...entitlement, enabled: false, has_override: true, override_enabled: false },
      ]);
    vi.mocked(patchAdminOrgEntitlement).mockResolvedValue({
      organization_id: "org-1",
      product_key: "ai-chat",
      enabled: false,
      before: null,
      after: { product_key: "ai-chat", enabled: false },
    });
    render(<AdminLiveEntitlements />);

    fireEvent.change(await screen.findByLabelText("Organization"), {
      target: { value: "org-1" },
    });
    fireEvent.click(await screen.findByRole("button", { name: "Disable" }));
    expect(await screen.findByText(/Disable AI Chat for Example Org/)).toBeInTheDocument();
    expect(patchAdminOrgEntitlement).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Disable product" }));

    await waitFor(() =>
      expect(patchAdminOrgEntitlement).toHaveBeenCalledWith("org-1", "ai-chat", false, undefined),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "override for Example Org is disabled",
    );
    expect(await screen.findByText("Disabled by override")).toBeInTheDocument();
    expect(listAdminOrgEntitlements).toHaveBeenCalledTimes(2);
  });
});

describe("platform users list", () => {
  it("renders server rows, paginates and searches", async () => {
    vi.mocked(listAdminUsers).mockImplementation(async (_limit, offset, query) => ({
      items: [
        {
          id: `user-${offset}`,
          email: query ? "match@example.test" : `person${offset}@example.test`,
          full_name: "Example Person",
          role: "user",
          status: "active",
          is_email_verified: true,
          last_login_at: null,
          created_at: "2026-11-01T00:00:00Z",
        },
      ],
      total: 51,
      limit: 50,
      offset: offset ?? 0,
    }));
    render(<AdminLiveUsers />);

    expect(await screen.findByText(/person0@example\.test/)).toBeInTheDocument();
    expect(screen.getByText("Showing 1–1 of 51 users.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText(/person50@example\.test/)).toBeInTheDocument();
    expect(listAdminUsers).toHaveBeenCalledWith(50, 50, undefined);

    fireEvent.change(screen.getByLabelText(/Search by name or email/), {
      target: { value: "match" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByText(/match@example\.test/)).toBeInTheDocument();
    expect(listAdminUsers).toHaveBeenCalledWith(50, 0, "match");
  });

  it("surfaces a server refusal instead of an empty list", async () => {
    vi.mocked(listAdminUsers).mockRejectedValue(new ApiError(403, "Forbidden"));
    render(<AdminLiveUsers />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "does not have platform administrator access",
    );
  });

  it("suspends, changes role and signs out only after confirmation", async () => {
    const user = {
      id: "user-1",
      email: "person@example.test",
      full_name: "Example Person",
      role: "user",
      status: "active",
      is_email_verified: true,
      last_login_at: null,
      created_at: "2026-11-01T00:00:00Z",
    };
    const root = {
      ...user,
      id: "root-1",
      email: "root@example.test",
      role: "super_admin",
    };
    vi.mocked(listAdminUsers).mockResolvedValue({
      items: [user, root],
      total: 2,
      limit: 50,
      offset: 0,
    });
    vi.mocked(suspendAdminUser).mockResolvedValue({
      user: { ...user, status: "suspended" },
      changed: true,
      sessions_revoked: true,
    });
    vi.mocked(changeAdminUserRole).mockResolvedValue({
      user: { ...user, role: "manager" },
      changed: true,
    });
    vi.mocked(signOutAdminUser).mockResolvedValue({
      user,
      sessions_revoked: true,
    });
    render(<AdminLiveUsers />);

    // Super administrator rows carry no controls.
    expect(
      await screen.findByText(/Super administrator accounts are not controlled/),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Suspend" })).toHaveLength(1);

    // Confirmation first: nothing is sent until the admin confirms.
    fireEvent.click(screen.getByRole("button", { name: "Suspend" }));
    expect(await screen.findByText(/Suspend this account/)).toBeInTheDocument();
    expect(suspendAdminUser).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Suspend account" }));
    await waitFor(() => expect(suspendAdminUser).toHaveBeenCalledWith("user-1"));
    expect(
      await screen.findByText(/is suspended and every session was revoked/),
    ).toBeInTheDocument();
    expect(listAdminUsers).toHaveBeenCalledTimes(2);

    fireEvent.change(screen.getByLabelText("Platform role for person@example.test"), {
      target: { value: "manager" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Change role" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save role" }));
    await waitFor(() => expect(changeAdminUserRole).toHaveBeenCalledWith("user-1", "manager"));
    expect(await screen.findByText(/now has the manager platform role/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Sign out everywhere" }));
    fireEvent.click(await screen.findByRole("button", { name: "Revoke sessions" }));
    await waitFor(() => expect(signOutAdminUser).toHaveBeenCalledWith("user-1"));
    expect(
      await screen.findByText(
        /every session for Example Person \(person@example\.test\) was revoked/,
      ),
    ).toBeInTheDocument();
    expect(reactivateAdminUser).not.toHaveBeenCalled();
  });
});

it("opens a read-only user detail with memberships and usage, then closes it", async () => {
  const user = {
    id: "user-1",
    email: "person@example.test",
    full_name: "Example Person",
    role: "user",
    status: "active",
    is_email_verified: true,
    last_login_at: null,
    created_at: "2026-11-01T00:00:00Z",
  };
  vi.mocked(listAdminUsers).mockResolvedValue({
    items: [user],
    total: 1,
    limit: 50,
    offset: 0,
  });
  vi.mocked(getAdminUser).mockResolvedValue({
    user,
    summary: {
      workspaces: 2,
      owned_workspaces: 1,
      active_memberships: 1,
      invited_memberships: 1,
      removed_memberships: 0,
      agents: 3,
      conversations: 9,
    },
    memberships: [
      {
        organization_id: "org-1",
        organization_name: "Example Workspace",
        organization_slug: "example-workspace",
        plan: "free",
        subscription_status: "trialing",
        member_role: "owner",
        member_status: "active",
        is_owner: true,
        joined_at: "2026-11-01T00:00:00Z",
        membership_created_at: "2026-11-01T00:00:00Z",
        organization_created_at: "2026-11-01T00:00:00Z",
        usage: [{ metric: "ai_messages", value: 42 }],
      },
    ],
    memberships_total: 2,
    memberships_truncated: true,
    usage: [{ metric: "ai_messages", value: 42 }],
  });
  render(<AdminLiveUsers />);

  fireEvent.click(
    await screen.findByRole("button", { name: "View detail for person@example.test" }),
  );
  await waitFor(() => expect(getAdminUser).toHaveBeenCalledWith("user-1"));
  expect(await screen.findByText("User detail")).toBeInTheDocument();
  expect(screen.getByText(/2 workspace memberships/)).toBeInTheDocument();
  expect(
    screen.getByText(/Recorded usage across active workspaces: ai messages: 42/),
  ).toBeInTheDocument();
  expect(screen.getByText(/Example Workspace \(example-workspace\) · owner/)).toBeInTheDocument();
  expect(screen.getByText(/Showing the first 1 of 2 memberships/)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Close detail" }));
  await waitFor(() => expect(screen.queryByText("User detail")).not.toBeInTheDocument());
});

it("surfaces a detail load failure instead of an empty detail", async () => {
  const user = {
    id: "user-1",
    email: "person@example.test",
    full_name: null,
    role: "user",
    status: "active",
    is_email_verified: false,
    last_login_at: null,
    created_at: null,
  };
  vi.mocked(listAdminUsers).mockResolvedValue({
    items: [user],
    total: 1,
    limit: 50,
    offset: 0,
  });
  vi.mocked(getAdminUser).mockRejectedValue(new ApiError(404, "User not found."));
  render(<AdminLiveUsers />);

  fireEvent.click(
    await screen.findByRole("button", { name: "View detail for person@example.test" }),
  );
  expect(await screen.findByRole("alert")).toHaveTextContent("User not found.");
});

describe("support inbox", () => {
  const adminUser = {
    id: "admin-1",
    email: "admin@example.test",
    full_name: "Example Admin",
    role: "super_admin",
    status: "active",
  };
  const ticket = (overrides: Partial<AdminContactSubmission> = {}): AdminContactSubmission => ({
    id: "sub-1",
    name: "Example Visitor",
    email: "visitor@example.test",
    company: "Example Co",
    message: "Please show me a demo.",
    type: "demo",
    created_at: "2026-12-18T00:00:00+00:00",
    ticket_status: "new",
    assigned_to_user_id: null,
    assigned_at: null,
    status_changed_at: null,
    status_changed_by_user_id: null,
    resolution_note: null,
    sla: {
      state: "breached" as const,
      target: "start" as const,
      target_hours: 24,
      due_at: "2026-12-19T00:00:00+00:00",
      age_hours: 300.5,
    },
    ...overrides,
  });
  const listPayload = (items: AdminContactSubmission[]) => ({
    items,
    by_status: [
      { status: "new" as const, count: items.filter((i) => i.ticket_status === "new").length },
      {
        status: "in_progress" as const,
        count: items.filter((i) => i.ticket_status === "in_progress").length,
      },
      {
        status: "resolved" as const,
        count: items.filter((i) => i.ticket_status === "resolved").length,
      },
    ],
    by_sla: (["breached", "due_soon", "within_target", "met", "missed", "unknown"] as const).map(
      (state) => ({
        state,
        count: items.filter((i) => i.sla.state === state).length,
      }),
    ),
    total: items.length,
    limit: 50,
    offset: 0,
  });

  beforeEach(() => {
    // The administrator directory returns platform administrators only.
    vi.mocked(listAllAdminAdministrators).mockResolvedValue({
      items: [adminUser],
      total: 1,
      limit: 200,
      offset: 0,
    });
  });

  it("shows stored contact requests with ticket status, counts and a mailto reply", async () => {
    vi.mocked(listAdminContactSubmissions).mockResolvedValue(listPayload([ticket()]));
    render(<AdminLiveSupport />);
    expect(await screen.findByText("Please show me a demo.")).toBeInTheDocument();
    expect(
      screen.getByText(/Example Visitor \(visitor@example\.test, Example Co\)/),
    ).toBeInTheDocument();
    expect(screen.getByText("New", { selector: "span.status-pill" })).toBeInTheDocument();
    expect(screen.getByText(/1 new · 0 in progress · 0 resolved/)).toBeInTheDocument();
    expect(screen.getByText("Unassigned", { selector: "td span" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Reply by email" })).toHaveAttribute(
      "href",
      "mailto:visitor@example.test",
    );
    expect(screen.getByText("Showing 1–1 of 1 requests.")).toBeInTheDocument();
    expect(listAdminContactSubmissions).toHaveBeenCalledWith(
      50,
      0,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
    );
  });

  it("records a reply draft as not sent, after confirmation, and lists it", async () => {
    const draft = {
      id: "draft-1",
      ticket_id: "sub-1",
      subject: "Re: Your OraOne demo request",
      body: "Thanks for writing in. We will call you tomorrow.",
      status: "draft" as const,
      delivery: "not_sent" as const,
      author_user_id: "admin-1",
      created_at: "2026-12-31T00:00:00+00:00",
      updated_at: "2026-12-31T00:00:00+00:00",
    };
    vi.mocked(listAdminContactSubmissions).mockResolvedValue(listPayload([ticket()]));
    vi.mocked(listAdminSupportTicketReplies)
      .mockResolvedValueOnce({ items: [], total: 0, limit: 50 })
      .mockResolvedValueOnce({ items: [draft], total: 1, limit: 50 });
    vi.mocked(createAdminSupportTicketReply).mockResolvedValue({ reply: draft });
    render(<AdminLiveSupport />);

    fireEvent.click(
      await screen.findByRole("button", { name: "Reply drafts for Example Visitor" }),
    );
    expect(
      await screen.findByText("No reply drafts have been recorded for this request yet."),
    ).toBeInTheDocument();
    expect(screen.getByText(/nothing is sent from the console/)).toBeInTheDocument();
    expect(listAdminSupportTicketReplies).toHaveBeenCalledWith("sub-1");

    // Save stays disabled until a message is written.
    expect(screen.getByRole("button", { name: "Save draft" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Reply message/), {
      target: { value: "Thanks for writing in. We will call you tomorrow." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));

    // Confirmation first, and it states plainly that nothing is sent.
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByText(/Nothing will be sent/)).toBeInTheDocument();
    expect(createAdminSupportTicketReply).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));

    await waitFor(() =>
      expect(createAdminSupportTicketReply).toHaveBeenCalledWith(
        "sub-1",
        "Re: Your OraOne demo request",
        "Thanks for writing in. We will call you tomorrow.",
      ),
    );
    expect(await screen.findByText(/recorded the draft .* — not sent/)).toBeInTheDocument();
    expect(await screen.findByText("Draft — not sent")).toBeInTheDocument();
    expect(
      screen.getByText("Thanks for writing in. We will call you tomorrow."),
    ).toBeInTheDocument();
  });

  it("shows the SLA summary and per-ticket deadline, and filters by SLA state", async () => {
    vi.mocked(listAdminContactSubmissions).mockResolvedValue(listPayload([ticket()]));
    render(<AdminLiveSupport />);
    expect(await screen.findByText("Please show me a demo.")).toBeInTheDocument();
    expect(
      screen.getByText(
        /SLA: 1 sla breached · 0 due soon · 0 within target · 0 resolved within target · 0 resolved after target · 0 sla unknown\./,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/SLA breached — start was due/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/SLA/), { target: { value: "breached" } });
    await waitFor(() =>
      expect(listAdminContactSubmissions).toHaveBeenCalledWith(
        50,
        0,
        undefined,
        undefined,
        undefined,
        undefined,
        "breached",
      ),
    );
  });

  it("copies the sender email and confirms it", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    vi.mocked(listAdminContactSubmissions).mockResolvedValue(
      listPayload([ticket({ company: null })]),
    );
    render(<AdminLiveSupport />);
    fireEvent.click(
      await screen.findByRole("button", { name: /copy email address for example visitor/i }),
    );
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("visitor@example.test"));
    expect(await screen.findByText("Email copied.")).toBeInTheDocument();
  });

  it("says plainly when no requests have been received", async () => {
    vi.mocked(listAdminContactSubmissions).mockResolvedValue(listPayload([]));
    render(<AdminLiveSupport />);
    expect(
      await screen.findByText("No contact, demo or sales requests have been received yet."),
    ).toBeInTheDocument();
  });

  it("filters by ticket status and assignee through the server", async () => {
    vi.mocked(listAdminContactSubmissions).mockResolvedValue(listPayload([ticket()]));
    render(<AdminLiveSupport />);
    expect(await screen.findByText("Please show me a demo.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Ticket status/), {
      target: { value: "in_progress" },
    });
    await waitFor(() =>
      expect(listAdminContactSubmissions).toHaveBeenCalledWith(
        50,
        0,
        undefined,
        undefined,
        "in_progress",
        undefined,
        undefined,
      ),
    );
    // Assignees come from the administrator directory, loaded in full.
    expect(listAllAdminAdministrators).toHaveBeenCalledTimes(1);
    expect(listAdminUsers).not.toHaveBeenCalled();
    const assigneeFilter = await screen.findByLabelText(/Assigned to/);
    expect(
      screen.getAllByRole("option", { name: /Example Admin \(admin@example\.test\)/ }).length,
    ).toBeGreaterThan(0);
    fireEvent.change(assigneeFilter, { target: { value: "admin-1" } });
    await waitFor(() =>
      expect(listAdminContactSubmissions).toHaveBeenCalledWith(
        50,
        0,
        undefined,
        undefined,
        "in_progress",
        "admin-1",
        undefined,
      ),
    );
  });

  it("starts a new ticket only after confirmation, then reloads server state", async () => {
    const started = ticket({
      ticket_status: "in_progress",
      assigned_to_user_id: "admin-1",
      assigned_at: "2026-12-29T00:00:00+00:00",
      status_changed_at: "2026-12-29T00:00:00+00:00",
      status_changed_by_user_id: "admin-1",
    });
    vi.mocked(listAdminContactSubmissions)
      .mockResolvedValueOnce(listPayload([ticket()]))
      .mockResolvedValueOnce(listPayload([started]));
    vi.mocked(startAdminSupportTicket).mockResolvedValue({ ticket: started, changed: true });
    render(<AdminLiveSupport />);

    fireEvent.click(await screen.findByRole("button", { name: "Start" }));
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(startAdminSupportTicket).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Start work" }));

    await waitFor(() => expect(startAdminSupportTicket).toHaveBeenCalledWith("sub-1"));
    expect(
      await screen.findByText(
        /server confirmed the request from Example Visitor is now in progress/,
      ),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("In progress", { selector: "span.status-pill" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Example Admin \(admin@example\.test\)/).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Resolve" })).toBeInTheDocument();
  });

  it("resolves an in-progress ticket with the resolution note", async () => {
    const inProgress = ticket({
      ticket_status: "in_progress",
      assigned_to_user_id: "admin-1",
    });
    const resolved = ticket({
      ticket_status: "resolved",
      assigned_to_user_id: "admin-1",
      resolution_note: "Demo booked by email.",
    });
    vi.mocked(listAdminContactSubmissions)
      .mockResolvedValueOnce(listPayload([inProgress]))
      .mockResolvedValueOnce(listPayload([resolved]));
    vi.mocked(resolveAdminSupportTicket).mockResolvedValue({ ticket: resolved, changed: true });
    render(<AdminLiveSupport />);

    fireEvent.click(await screen.findByRole("button", { name: "Resolve" }));
    fireEvent.change(await screen.findByLabelText(/Resolution note/), {
      target: { value: "Demo booked by email." },
    });
    expect(resolveAdminSupportTicket).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Resolve ticket" }));

    await waitFor(() =>
      expect(resolveAdminSupportTicket).toHaveBeenCalledWith("sub-1", "Demo booked by email."),
    );
    expect(await screen.findByText(/Resolution: Demo booked by email\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reopen" })).toBeInTheDocument();
    // A resolved ticket offers no assignment control until reopened.
    expect(
      screen.queryByLabelText(/Assignee for request from Example Visitor/),
    ).not.toBeInTheDocument();
  });

  it("reopens a resolved ticket after confirmation", async () => {
    const resolved = ticket({ ticket_status: "resolved", resolution_note: "Answered." });
    const reopened = ticket({ ticket_status: "in_progress" });
    vi.mocked(listAdminContactSubmissions)
      .mockResolvedValueOnce(listPayload([resolved]))
      .mockResolvedValueOnce(listPayload([reopened]));
    vi.mocked(reopenAdminSupportTicket).mockResolvedValue({ ticket: reopened, changed: true });
    render(<AdminLiveSupport />);

    fireEvent.click(await screen.findByRole("button", { name: "Reopen" }));
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(reopenAdminSupportTicket).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Reopen ticket" }));

    await waitFor(() => expect(reopenAdminSupportTicket).toHaveBeenCalledWith("sub-1"));
    expect(
      await screen.findByText("In progress", { selector: "span.status-pill" }),
    ).toBeInTheDocument();
  });

  it("assigns and unassigns only after confirmation, with the button gated on a change", async () => {
    const assigned = ticket({ assigned_to_user_id: "admin-1" });
    vi.mocked(listAdminContactSubmissions)
      .mockResolvedValueOnce(listPayload([ticket()]))
      .mockResolvedValueOnce(listPayload([assigned]))
      .mockResolvedValueOnce(listPayload([ticket()]));
    vi.mocked(assignAdminSupportTicket)
      .mockResolvedValueOnce({ ticket: assigned, changed: true })
      .mockResolvedValueOnce({ ticket: ticket(), changed: true });
    render(<AdminLiveSupport />);

    const select = await screen.findByLabelText(/Assignee for request from Example Visitor/);
    await waitFor(() => expect(select).not.toBeDisabled());
    expect(screen.getByRole("button", { name: "Assign" })).toBeDisabled();
    fireEvent.change(select, { target: { value: "admin-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Assign" }));
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(assignAdminSupportTicket).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Save assignment" }));

    await waitFor(() => expect(assignAdminSupportTicket).toHaveBeenCalledWith("sub-1", "admin-1"));
    expect(
      await screen.findByText(/is assigned to Example Admin \(admin@example\.test\)/),
    ).toBeInTheDocument();

    const selectAfter = await screen.findByLabelText(/Assignee for request from Example Visitor/);
    await waitFor(() => expect(selectAfter).toHaveValue("admin-1"));
    fireEvent.change(selectAfter, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Assign" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save assignment" }));
    await waitFor(() => expect(assignAdminSupportTicket).toHaveBeenCalledWith("sub-1", null));
    expect(await screen.findByText(/is unassigned/)).toBeInTheDocument();
  });

  it("keeps the dialog open with the server refusal and claims no success", async () => {
    vi.mocked(listAdminContactSubmissions).mockResolvedValue(listPayload([ticket()]));
    vi.mocked(startAdminSupportTicket).mockRejectedValue(
      new ApiError(409, "Cannot start a support ticket that is resolved."),
    );
    render(<AdminLiveSupport />);

    fireEvent.click(await screen.findByRole("button", { name: "Start" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start work" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Cannot start a support ticket that is resolved.",
    );
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.queryByText(/server confirmed/)).not.toBeInTheDocument();
  });

  it("keeps status controls when the administrator list cannot load", async () => {
    vi.mocked(listAllAdminAdministrators).mockRejectedValue(new ApiError(403, "Forbidden"));
    vi.mocked(listAdminContactSubmissions).mockResolvedValue(listPayload([ticket()]));
    render(<AdminLiveSupport />);

    expect(await screen.findByText(/assignment and the assignee filter/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeInTheDocument();
    expect(screen.getByLabelText(/Assignee for request from Example Visitor/)).toBeDisabled();
    expect(screen.getByRole("button", { name: "Assign" })).toBeDisabled();
  });
});
describe("security event triage", () => {
  const securityPayload = (status: "open" | "acknowledged" | "resolved"): AdminSecurity => ({
    security_score: 90,
    by_severity: [{ severity: "high", count: 1 }],
    by_type: [{ type: "suspicious_activity", count: 1 }],
    by_status: [
      { status: "open", count: status === "open" ? 1 : 0 },
      { status: "acknowledged", count: status === "acknowledged" ? 1 : 0 },
      { status: "resolved", count: status === "resolved" ? 1 : 0 },
    ],
    status_filter: null,
    recent: [
      {
        id: "event-1",
        severity: "high",
        event_type: "suspicious_activity",
        title: "Repeated failed sign-ins",
        ip_address: null,
        created_at: "2026-12-28T00:00:00+00:00",
        organization_name: null,
        status,
        acknowledged_at: status === "open" ? null : "2026-12-28T01:00:00+00:00",
        resolved_at: status === "resolved" ? "2026-12-28T02:00:00+00:00" : null,
        resolution_note: status === "resolved" ? "Source blocked." : null,
      },
    ],
  });

  it("acknowledges only after confirmation, then reloads server state", async () => {
    vi.mocked(getAdminSecurity)
      .mockResolvedValueOnce(securityPayload("open"))
      .mockResolvedValueOnce(securityPayload("acknowledged"));
    vi.mocked(acknowledgeAdminSecurityEvent).mockResolvedValue({
      event: securityPayload("acknowledged").recent[0]!,
      changed: true,
    });
    render(<AdminLiveSecurity />);

    expect(await screen.findByText("Repeated failed sign-ins")).toBeInTheDocument();
    expect(screen.getByText("Open", { selector: "span.status-pill" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge" }));

    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(acknowledgeAdminSecurityEvent).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge event" }));

    await waitFor(() => expect(acknowledgeAdminSecurityEvent).toHaveBeenCalledWith("event-1"));
    expect(await screen.findByRole("button", { name: "Resolve" })).toBeInTheDocument();
    expect(screen.getByText("Acknowledged", { selector: "span.status-pill" })).toBeInTheDocument();
  });

  it("resolves with the operator note after confirmation", async () => {
    vi.mocked(getAdminSecurity)
      .mockResolvedValueOnce(securityPayload("acknowledged"))
      .mockResolvedValueOnce(securityPayload("resolved"));
    vi.mocked(resolveAdminSecurityEvent).mockResolvedValue({
      event: securityPayload("resolved").recent[0]!,
      changed: true,
    });
    render(<AdminLiveSecurity />);

    fireEvent.click(await screen.findByRole("button", { name: "Resolve" }));
    fireEvent.change(await screen.findByLabelText(/Resolution note/), {
      target: { value: "Source blocked." },
    });
    expect(resolveAdminSecurityEvent).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Resolve event" }));

    await waitFor(() =>
      expect(resolveAdminSecurityEvent).toHaveBeenCalledWith("event-1", "Source blocked."),
    );
    expect(await screen.findByText(/Source blocked\./)).toBeInTheDocument();
  });

  const detailPayload = (): AdminSecurityEventDetail => ({
    generated_at: "2026-12-28T03:00:00+00:00",
    event: {
      ...securityPayload("acknowledged").recent[0]!,
      organization_id: "org-1",
      user_id: "user-1",
      user_agent: "ExampleBrowser/1.0",
      updated_at: "2026-12-28T01:00:00+00:00",
      acknowledged_by_user_id: "admin-1",
      resolved_by_user_id: null,
    },
    note: "One recorded security event, read-only. The event's recorded description and metadata are not shown in the admin console.",
  });

  it("opens the per-event detail with safe fields only", async () => {
    vi.mocked(getAdminSecurity).mockResolvedValue(securityPayload("acknowledged"));
    vi.mocked(getAdminSecurityEvent).mockResolvedValue(detailPayload());
    render(<AdminLiveSecurity />);

    fireEvent.click(await screen.findByRole("button", { name: "View event" }));

    await waitFor(() => expect(getAdminSecurityEvent).toHaveBeenCalledWith("event-1"));
    expect(await screen.findByText(/Event detail — Repeated failed sign-ins/)).toBeInTheDocument();
    expect(screen.getByText("suspicious_activity")).toBeInTheDocument();
    expect(screen.getByText("admin-1")).toBeInTheDocument();
    expect(screen.getByText(/User agent: ExampleBrowser\/1.0/)).toBeInTheDocument();
    expect(screen.getByText(/description and metadata are not shown/)).toBeInTheDocument();
  });

  it("shows an honest error when the event detail cannot load", async () => {
    vi.mocked(getAdminSecurity).mockResolvedValue(securityPayload("open"));
    vi.mocked(getAdminSecurityEvent).mockRejectedValue(
      new ApiError(503, "Security events could not be read just now."),
    );
    render(<AdminLiveSecurity />);

    fireEvent.click(await screen.findByRole("button", { name: "View event" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Security events could not be read just now.",
    );
    expect(screen.queryByText(/Event detail —/)).not.toBeInTheDocument();
  });

  it("filters the list by triage status through the server", async () => {
    vi.mocked(getAdminSecurity).mockResolvedValue(securityPayload("open"));
    render(<AdminLiveSecurity />);

    const filter = await screen.findByLabelText(/Triage status/);
    fireEvent.change(filter, { target: { value: "resolved" } });
    await waitFor(() => expect(getAdminSecurity).toHaveBeenCalledWith("resolved"));
  });
});
