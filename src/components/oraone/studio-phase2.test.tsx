import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getLegalVersions } from "@/lib/api/auth";
import { getConversation, listMessages, replyToConversation } from "@/lib/api/inbox";
import { canOpenAdminConsole, pickWorkspaceId } from "./studio";
import { inviteTokenFrom } from "./auth";
import { EmailCodeForm } from "./email-code";
import { InboxThreadPage, replyDeliveryMessage } from "./studio-live";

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
}));

vi.mock("@/lib/api/inbox", () => ({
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
