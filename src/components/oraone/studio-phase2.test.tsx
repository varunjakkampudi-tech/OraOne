import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getLegalVersions } from "@/lib/api/auth";
import {
  assignConversation,
  deleteConversation,
  exportConversation,
  getConversation,
  listConversations,
  listMessages,
  replyToConversation,
} from "@/lib/api/inbox";
import { listMembers } from "@/lib/api/team";
import { ApiError } from "@/lib/api/client";
import { canOpenAdminConsole, pickWorkspaceId } from "@/lib/studio-workspace";
import { inviteTokenFrom } from "@/lib/invite-token";
import { EmailCodeForm } from "./email-code";
import { replyDeliveryMessage } from "@/lib/reply-delivery";
import { InboxPage, InboxThreadPage } from "./studio-live";

vi.mock("@tanstack/react-router", async () => {
  const { createElement } = await import("react");
  return {
    Link: ({ children, to }: { children?: ReactNode; to?: string }) =>
      createElement("a", { href: typeof to === "string" ? to : "#" }, children),
    useNavigate: () => vi.fn(),
  };
});

vi.mock("./studio", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./studio")>();
  const { createElement, Fragment } = await import("react");
  return {
    ...actual,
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

vi.mock("./shell", async () => {
  const { createElement } = await import("react");
  return { Brand: () => createElement("span", null, "OraOne") };
});
vi.mock("./dev-sign-in", () => ({ DevSignIn: () => null }));
vi.mock("./product-guide", () => ({ ProductGuide: () => null }));
vi.mock("./studio-lead-import", () => ({ LeadImportDialog: () => null }));

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, apiRequest: vi.fn() };
});

vi.mock("@/lib/api/auth", () => ({
  getIdentity: vi.fn(),
  getLegalVersions: vi.fn(),
  requestEmailCode: vi.fn(),
  verifyEmailCode: vi.fn(),
  getMe: vi.fn(),
  logout: vi.fn(),
  getCaptchaConfig: vi.fn(async () => ({ enabled: false, site_key: null })),
}));

vi.mock("@/lib/api/inbox", () => ({
  assignConversation: vi.fn(),
  deleteConversation: vi.fn(),
  exportConversation: vi.fn(),
  getConversation: vi.fn(),
  listConversations: vi.fn(),
  listMessages: vi.fn(),
  replyToConversation: vi.fn(),
  updateConversationStatus: vi.fn(),
}));

vi.mock("@/lib/api/leads", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/leads")>();
  return { ...actual, getLeadStats: vi.fn(), listLeads: vi.fn(), updateLeadStatus: vi.fn() };
});

vi.mock("@/lib/api/team", () => ({ listMembers: vi.fn() }));

const mockReply = vi.mocked(replyToConversation);
const mockLegal = vi.mocked(getLegalVersions);
const mockConversation = vi.mocked(getConversation);
const mockMessages = vi.mocked(listMessages);
const mockExport = vi.mocked(exportConversation);
const mockDelete = vi.mocked(deleteConversation);
const mockAssign = vi.mocked(assignConversation);
const mockMembers = vi.mocked(listMembers);
const mockListConversations = vi.mocked(listConversations);

beforeEach(() => {
  mockMembers.mockResolvedValue({
    items: [
      {
        id: "member-1",
        user_id: "user-1",
        email: "you@example.test",
        full_name: "You",
        role: "owner",
        status: "active",
        joined_at: null,
        last_login_at: null,
        is_you: true,
      },
      {
        id: "member-2",
        user_id: "user-2",
        email: "teammate@example.test",
        full_name: "Teammate Two",
        role: "member",
        status: "active",
        joined_at: null,
        last_login_at: null,
        is_you: false,
      },
    ],
    total: 2,
  });
});

describe("workspace selection", () => {
  it("keeps the stored workspace when it still exists", () => {
    expect(pickWorkspaceId([{ id: "a" }, { id: "b" }], "b")).toBe("b");
  });
  it("falls back to the first workspace when the stored one is gone", () => {
    expect(pickWorkspaceId([{ id: "a" }], "gone")).toBe("a");
    expect(pickWorkspaceId([], "gone")).toBeNull();
  });
});

describe("admin console guard", () => {
  it("only platform admin roles may open it", () => {
    expect(canOpenAdminConsole("super_admin")).toBe(true);
    expect(canOpenAdminConsole("admin")).toBe(true);
    expect(canOpenAdminConsole("user")).toBe(false);
    expect(canOpenAdminConsole(undefined)).toBe(false);
  });
});

describe("invitation token parsing", () => {
  it("reads ?token= links, path links and bare codes", () => {
    expect(inviteTokenFrom("https://oraone.in/auth/invitation?token=abc123")).toBe("abc123");
    expect(inviteTokenFrom("https://oraone.in/app/invite/xyz789")).toBe("xyz789");
    expect(inviteTokenFrom("  bare-token  ")).toBe("bare-token");
    expect(inviteTokenFrom("")).toBe("");
  });
});

describe("inbox reply delivery wording", () => {
  it("never claims a reply was sent when the channel is not configured", () => {
    const text = replyDeliveryMessage({
      message_id: "m1",
      delivery: "not_configured",
      reason: "The customer has no address on this channel.",
    });
    expect(text).toContain("not sent to the customer");
    expect(text).not.toContain("Reply sent");
  });
  it("reports provider acceptance plainly", () => {
    expect(replyDeliveryMessage({ message_id: "m1", delivery: "sent" })).toContain("Reply sent");
  });
});

describe("sign-up legal gate", () => {
  beforeEach(() => vi.clearAllMocks());

  it("states sign-ups are closed and disables the form until legal approval", async () => {
    mockLegal.mockResolvedValue({
      terms_version: "draft-1",
      privacy_version: "draft-1",
      marketing_version: "draft-1",
      approved: false,
    });
    render(<EmailCodeForm mode="sign-up" />);
    expect(await screen.findByText("Sign-ups are closed for now.")).toBeInTheDocument();
    expect(screen.getByLabelText("Email address")).toBeDisabled();
    expect(screen.getByRole("button", { name: /email me a code/i })).toBeDisabled();
  });

  it("aligns sign-up checkboxes to the first label line", async () => {
    mockLegal.mockResolvedValue({
      terms_version: "1",
      privacy_version: "1",
      marketing_version: "1",
      approved: true,
    });
    const { container } = render(<EmailCodeForm mode="sign-up" />);
    await waitFor(() =>
      expect(screen.queryByText(/checking whether sign-ups are open/i)).not.toBeInTheDocument(),
    );
    const boxes = container.querySelectorAll('input[type="checkbox"]');
    expect(boxes).toHaveLength(3);
    for (const box of boxes) {
      const label = box.closest("label");
      // Top-aligned with consistent spacing, so a wrapped label does
      // not leave the checkbox floating mid-paragraph.
      expect(label?.className).toContain("items-start");
      expect(label?.className).toContain("gap-3");
      expect(label?.className).not.toContain("items-center");
    }
  });

  it("does not claim closure while approval is still being checked", async () => {
    mockLegal.mockResolvedValue({
      terms_version: "1",
      privacy_version: "1",
      marketing_version: "1",
      approved: true,
    });
    render(<EmailCodeForm mode="sign-up" />);
    await waitFor(() =>
      expect(screen.queryByText(/checking whether sign-ups are open/i)).not.toBeInTheDocument(),
    );
    expect(screen.queryByText("Sign-ups are closed for now.")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Email address")).toBeEnabled();
  });
});

describe("inbox thread reply", () => {
  beforeEach(() => vi.clearAllMocks());

  it("posts the reply to the inbox endpoint and reports delivery honestly", async () => {
    mockConversation.mockResolvedValue({
      id: "conv-1",
      agent_id: "agent-1",
      channel: "whatsapp",
      title: "Delivery question",
      status: "active",
      created_at: "2026-12-17T10:00:00Z",
      updated_at: "2026-12-17T10:05:00Z",
      last_message_at: "2026-12-17T10:05:00Z",
      is_archived: false,
    });
    mockMessages.mockResolvedValue([
      {
        id: "m0",
        conversation_id: "conv-1",
        role: "user",
        content: "Do you deliver on Sunday?",
        created_at: "2026-12-17T10:05:00Z",
      },
      {
        id: "m0b",
        conversation_id: "conv-1",
        role: "assistant",
        content: "Yes, Sunday delivery runs 9 to 1.",
        metadata: {
          sources: [{ document: "Delivery guide", page: 2, section: "Sunday" }],
        },
        created_at: "2026-12-17T10:05:30Z",
      },
    ]);
    mockReply.mockResolvedValue({
      message_id: "m1",
      delivery: "not_configured",
      reason: "WhatsApp is not connected.",
    });
    render(<InboxThreadPage conversationId="conv-1" />);
    // Citations stored on the assistant message are shown as Sources.
    expect(await screen.findByText("Sources")).toBeInTheDocument();
    expect(screen.getByText("Delivery guide · p. 2 · Sunday")).toBeInTheDocument();
    const box = await screen.findByLabelText("Reply as your team");
    fireEvent.change(box, { target: { value: "Yes, between 9 and 1." } });
    fireEvent.click(screen.getByRole("button", { name: /send reply/i }));
    await waitFor(() =>
      expect(mockReply).toHaveBeenCalledWith("ws-1", "conv-1", "Yes, between 9 and 1."),
    );
    expect(await screen.findByText(/not sent to the customer/i)).toBeInTheDocument();
    expect(screen.getByText("Yes, between 9 and 1.")).toBeInTheDocument();
  });
});

describe("inbox thread export and delete", () => {
  beforeEach(() => vi.clearAllMocks());

  function seedThread() {
    mockConversation.mockResolvedValue({
      id: "conv-1",
      agent_id: "agent-1",
      channel: "chat",
      title: "Delivery question",
      status: "active",
      created_at: "2026-12-17T10:00:00Z",
      updated_at: "2026-12-17T10:05:00Z",
      last_message_at: "2026-12-17T10:05:00Z",
      is_archived: false,
    });
    mockMessages.mockResolvedValue([]);
  }

  it("downloads the backend export and only then reports it", async () => {
    seedThread();
    mockExport.mockResolvedValue({
      blob: new Blob(["# Delivery question"], { type: "text/markdown" }),
      filename: "conversation-conv-1.md",
    });
    const createObjectURL = vi.fn(() => "blob:export");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    try {
      render(<InboxThreadPage conversationId="conv-1" />);
      fireEvent.click(await screen.findByRole("button", { name: /export markdown/i }));
      await waitFor(() => expect(mockExport).toHaveBeenCalledWith("conv-1", "markdown"));
      expect(await screen.findByText("Conversation exported as Markdown.")).toBeInTheDocument();
      expect(click).toHaveBeenCalled();
    } finally {
      click.mockRestore();
      vi.unstubAllGlobals();
    }
  });

  it("deletes only after confirmation", async () => {
    seedThread();
    mockDelete.mockResolvedValue(undefined);
    render(<InboxThreadPage conversationId="conv-1" />);
    fireEvent.click(await screen.findByRole("button", { name: /delete conversation/i }));
    expect(mockDelete).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /confirm delete/i }));
    await waitFor(() => expect(mockDelete).toHaveBeenCalledWith("conv-1"));
  });
});

describe("inbox thread assignment", () => {
  beforeEach(() => vi.clearAllMocks());

  const thread = {
    id: "conv-1",
    agent_id: "agent-1",
    channel: "chat",
    title: "Delivery question",
    status: "active",
    created_at: "2026-12-17T10:00:00Z",
    updated_at: "2026-12-17T10:05:00Z",
    last_message_at: "2026-12-17T10:05:00Z",
    is_archived: false,
    assigned_to: null,
  };

  it("assigns to a teammate and then unassigns", async () => {
    mockConversation.mockResolvedValue(thread);
    mockMessages.mockResolvedValue([]);
    mockAssign
      .mockResolvedValueOnce({ ...thread, assigned_to: "user-2" })
      .mockResolvedValueOnce({ ...thread, assigned_to: null });
    render(<InboxThreadPage conversationId="conv-1" />);
    const picker = await screen.findByLabelText("Assigned to");
    expect(screen.queryByText(/no assignee yet/i)).not.toBeInTheDocument();
    fireEvent.change(picker, { target: { value: "user-2" } });
    await waitFor(() => expect(mockAssign).toHaveBeenCalledWith("conv-1", "user-2"));
    expect(await screen.findByText("Assigned to Teammate Two.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Assigned to"), { target: { value: "" } });
    await waitFor(() => expect(mockAssign).toHaveBeenCalledWith("conv-1", null));
    expect(await screen.findByText("Conversation unassigned.")).toBeInTheDocument();
  });

  it("keeps the previous assignee and reports the error when assignment fails", async () => {
    mockConversation.mockResolvedValue({ ...thread, assigned_to: "user-1" });
    mockMessages.mockResolvedValue([]);
    mockAssign.mockRejectedValue(
      new ApiError(422, "Assignee is not an active member of this organization."),
    );
    render(<InboxThreadPage conversationId="conv-1" />);
    const picker = await screen.findByLabelText("Assigned to");
    await waitFor(() => expect(picker).toHaveValue("user-1"));
    fireEvent.change(picker, { target: { value: "user-2" } });
    expect(
      await screen.findByText("Assignee is not an active member of this organization."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Assigned to")).toHaveValue("user-1");
  });

  it("states assignment is unavailable when team members cannot load", async () => {
    mockConversation.mockResolvedValue({ ...thread, assigned_to: "user-2" });
    mockMessages.mockResolvedValue([]);
    mockMembers.mockRejectedValue(new ApiError(403, "Team members couldn't be loaded."));
    render(<InboxThreadPage conversationId="conv-1" />);
    expect(await screen.findByText(/Assignment is unavailable right now/i)).toBeInTheDocument();
    expect(screen.getByText(/currently assigned to a teammate/i)).toBeInTheDocument();
    expect(screen.queryByLabelText("Assigned to")).not.toBeInTheDocument();
  });
});

describe("inbox three-pane layout", () => {
  beforeEach(() => vi.clearAllMocks());

  const rows = [
    {
      id: "conv-1",
      agent_id: "agent-1",
      channel: "chat",
      title: "Delivery question",
      status: "active",
      created_at: "2026-12-17T10:00:00Z",
      updated_at: "2026-12-17T10:05:00Z",
      last_message_at: "2026-12-17T10:05:00Z",
      is_archived: false,
      assigned_to: null,
    },
    {
      id: "conv-2",
      agent_id: "agent-1",
      channel: "chat",
      title: "Price question",
      status: "qualified",
      created_at: "2026-12-16T10:00:00Z",
      updated_at: "2026-12-16T10:05:00Z",
      last_message_at: "2026-12-16T10:05:00Z",
      is_archived: false,
      assigned_to: null,
    },
  ];

  it("thread shows conversation list pane, details pane and current marker", async () => {
    mockConversation.mockResolvedValue(rows[0]!);
    mockMessages.mockResolvedValue([]);
    mockListConversations.mockResolvedValue(rows);
    render(<InboxThreadPage conversationId="conv-1" />);
    const nav = await screen.findByRole("navigation", { name: "Conversations" });
    expect(nav).toBeInTheDocument();
    expect(await screen.findByText("Price question")).toBeInTheDocument();
    // The router Link is mocked in this suite, so the aria-current marker is
    // asserted in the browser checks; here both threads must be listed.
    expect(nav.textContent).toContain("Delivery question");
    expect(nav.textContent).toContain("Price question");
    expect(screen.getByRole("complementary", { name: "Conversation details" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Details" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /close conversation/i })).toBeInTheDocument();
  });

  it("thread still renders when the conversation list read fails", async () => {
    mockConversation.mockResolvedValue(rows[0]!);
    mockMessages.mockResolvedValue([]);
    mockListConversations.mockRejectedValue(new Error("offline"));
    render(<InboxThreadPage conversationId="conv-1" />);
    expect(await screen.findByText(/conversation list couldn't be loaded/i)).toBeInTheDocument();
    expect(screen.getByLabelText("Reply as your team")).toBeInTheDocument();
  });

  it("inbox index summary rail counts the loaded conversations", async () => {
    mockListConversations.mockResolvedValue(rows);
    render(<InboxPage />);
    const rail = await screen.findByRole("complementary", { name: "Inbox summary" });
    expect(rail.textContent).toContain("Needs reply");
    expect(rail.textContent).toContain("Lead captured");
    expect(rail.textContent).toContain("Waiting longest");
    expect(rail.textContent).toContain("Delivery question");
    expect(rail.textContent).toContain("By channel");
  });
});
