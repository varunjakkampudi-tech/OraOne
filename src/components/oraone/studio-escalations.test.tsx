import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  addEscalationNote,
  assignEscalation,
  getEscalationSummary,
  getEscalationTeachContext,
  listEscalations,
  teachEscalation,
  type Escalation,
} from "@/lib/api/escalations";
import { getMe } from "@/lib/api/auth";
import { EscalationsPage } from "./studio-escalations";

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

vi.mock("@/lib/api/auth", () => ({
  getMe: vi.fn(),
}));

vi.mock("@/lib/api/escalations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/escalations")>();
  return {
    ...actual,
    listEscalations: vi.fn(),
    getEscalationSummary: vi.fn(),
    assignEscalation: vi.fn(),
    addEscalationNote: vi.fn(),
    resolveEscalation: vi.fn(),
    reopenEscalation: vi.fn(),
    getEscalationTeachContext: vi.fn(),
    teachEscalation: vi.fn(),
  };
});

const base: Escalation = {
  id: "esc-1",
  channel: "chat",
  question: "Do you deliver to Goa?",
  status: "open",
  has_contact: true,
  contact_name: "Pat",
  contact_email: "pat@example.test",
  contact_phone: null,
  assigned_user_id: null,
  notify_status: "sent",
  notify_attempts: 1,
  last_error: null,
  due_at: new Date(Date.now() - 3_600_000).toISOString(),
  overdue: true,
  internal_notes: [],
  created_at: new Date().toISOString(),
  resolved_at: null,
  taught_document_id: null,
  taught_at: null,
};

const second: Escalation = {
  ...base,
  id: "esc-2",
  question: "Can I change my delivery date?",
};

const summary = {
  open: 1,
  assigned: 0,
  resolved: 0,
  overdue: 1,
  notify_failed: 0,
  dead_letter: 0,
  no_recipients: 0,
};

describe("EscalationsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getMe).mockResolvedValue({ userId: "user-1" } as Awaited<ReturnType<typeof getMe>>);
    vi.mocked(getEscalationSummary).mockResolvedValue(summary);
    vi.mocked(listEscalations).mockResolvedValue([base]);
  });

  it("shows the question with an overdue target and the summary counts", async () => {
    render(<EscalationsPage />);

    expect(await screen.findByText("Do you deliver to Goa?")).toBeInTheDocument();
    expect(screen.getByText(/Overdue since/)).toBeInTheDocument();
    const counts = screen.getByLabelText("Escalation counts");
    expect(within(counts).getByText("Overdue").nextSibling).toHaveTextContent("1");
  });

  it("assigns the item to the signed-in user", async () => {
    vi.mocked(assignEscalation).mockResolvedValue({ ...base, assigned_user_id: "user-1" });
    render(<EscalationsPage />);

    fireEvent.click(await screen.findByRole("button", { name: /Do you deliver to Goa/ }));
    fireEvent.click(screen.getByRole("button", { name: "Take it" }));

    await waitFor(() => expect(assignEscalation).toHaveBeenCalledWith("ws-1", "esc-1", "user-1"));
  });

  it("saves an internal note and clears the draft", async () => {
    vi.mocked(addEscalationNote).mockResolvedValue({
      ...base,
      internal_notes: [{ at: new Date().toISOString(), user_id: "user-1", text: "Called back." }],
    });
    render(<EscalationsPage />);

    fireEvent.click(await screen.findByRole("button", { name: /Do you deliver to Goa/ }));
    fireEvent.change(screen.getByLabelText("Add a note"), { target: { value: "Called back." } });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));

    await waitFor(() =>
      expect(addEscalationNote).toHaveBeenCalledWith("ws-1", "esc-1", "Called back."),
    );
    await waitFor(() => expect(screen.getByLabelText("Add a note")).toHaveValue(""));
  });

  it("keeps unsaved notes separate when switching between escalation cases", async () => {
    vi.mocked(listEscalations).mockResolvedValue([base, second]);
    render(<EscalationsPage />);

    const firstCase = await screen.findByRole("button", { name: /Do you deliver to Goa/ });
    const secondCase = screen.getByRole("button", { name: /Can I change my delivery date/ });
    fireEvent.click(firstCase);
    fireEvent.change(screen.getByLabelText("Add a note"), {
      target: { value: "First case draft" },
    });

    fireEvent.click(secondCase);
    expect(screen.getByLabelText("Add a note")).toHaveValue("");
    expect(screen.getByRole("button", { name: "Save note" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Add a note"), {
      target: { value: "Second case draft" },
    });

    fireEvent.click(firstCase);
    expect(screen.getByLabelText("Add a note")).toHaveValue("First case draft");
    fireEvent.click(secondCase);
    expect(screen.getByLabelText("Add a note")).toHaveValue("Second case draft");
  });

  it("does not clear another case's draft when an earlier note saves", async () => {
    vi.mocked(listEscalations).mockResolvedValue([base, second]);
    let resolveSave!: (result: Escalation) => void;
    vi.mocked(addEscalationNote).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSave = resolve;
        }),
    );
    render(<EscalationsPage />);

    const firstCase = await screen.findByRole("button", { name: /Do you deliver to Goa/ });
    fireEvent.click(firstCase);
    fireEvent.change(screen.getByLabelText("Add a note"), { target: { value: "Send this" } });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));
    expect(addEscalationNote).toHaveBeenCalledWith("ws-1", "esc-1", "Send this");

    fireEvent.click(screen.getByRole("button", { name: /Can I change my delivery date/ }));
    fireEvent.change(screen.getByLabelText("Add a note"), { target: { value: "Keep this" } });
    await act(async () => {
      resolveSave(base);
    });
    expect(screen.getByLabelText("Add a note")).toHaveValue("Keep this");

    fireEvent.click(firstCase);
    expect(screen.getByLabelText("Add a note")).toHaveValue("");
  });

  it("retains newer typing on the same case when the submitted text saves", async () => {
    let resolveSave!: (result: Escalation) => void;
    vi.mocked(addEscalationNote).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSave = resolve;
        }),
    );
    render(<EscalationsPage />);

    fireEvent.click(await screen.findByRole("button", { name: /Do you deliver to Goa/ }));
    fireEvent.change(screen.getByLabelText("Add a note"), { target: { value: "Sent text" } });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));
    fireEvent.change(screen.getByLabelText("Add a note"), { target: { value: "New text" } });

    await act(async () => {
      resolveSave(base);
    });
    expect(screen.getByLabelText("Add a note")).toHaveValue("New text");
  });

  it("teaches the answer from the escalation with the human reply prefilled", async () => {
    vi.mocked(getEscalationTeachContext).mockResolvedValue({
      question: base.question,
      suggested_answer: "Yes, Sunday delivery until 1pm.",
      knowledge_bases: [{ id: "kb-1", name: "Policies", project_scoped: true, status: "active" }],
      taught_document_id: null,
      taught_at: null,
    });
    vi.mocked(teachEscalation).mockResolvedValue({
      escalation: { ...base, taught_document_id: "doc-1", taught_at: new Date().toISOString() },
      document_id: "doc-1",
      knowledge_base_id: "kb-1",
      knowledge_base_name: "Policies",
      created: true,
      processing: true,
    });
    render(<EscalationsPage />);

    fireEvent.click(await screen.findByRole("button", { name: /Do you deliver to Goa/ }));
    fireEvent.click(screen.getByRole("button", { name: "Teach this answer" }));

    const answer = await screen.findByLabelText("Answer the assistant should give");
    await waitFor(() => expect(answer).toHaveValue("Yes, Sunday delivery until 1pm."));
    expect(screen.getByText(/Prefilled from your latest reply/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Teach" }));

    await waitFor(() =>
      expect(teachEscalation).toHaveBeenCalledWith("ws-1", "esc-1", {
        answer: "Yes, Sunday delivery until 1pm.",
        knowledgeBaseId: null,
        resolve: false,
      }),
    );
    expect(await screen.findByText(/Taught\. Added to/)).toBeInTheDocument();
  });

  it("shows an already-taught item instead of the teach form", async () => {
    vi.mocked(listEscalations).mockResolvedValue([
      { ...base, taught_document_id: "doc-1", taught_at: new Date().toISOString() },
    ]);
    render(<EscalationsPage />);

    fireEvent.click(await screen.findByRole("button", { name: /Do you deliver to Goa/ }));
    expect(screen.getByText("Taught to your assistant")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Teach this answer" })).not.toBeInTheDocument();
  });

  it("tells the team plainly when no owner can be emailed", async () => {
    vi.mocked(listEscalations).mockResolvedValue([{ ...base, notify_status: "no_recipients" }]);
    render(<EscalationsPage />);

    fireEvent.click(await screen.findByRole("button", { name: /Do you deliver to Goa/ }));
    expect(screen.getByText(/No owner or admin to email/)).toBeInTheDocument();
  });
});
