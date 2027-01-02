import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  getAdminAutomationRun,
  getAdminAutomationRuns,
  type AdminAutomationRunDetail,
  type AdminAutomationRunList,
} from "@/lib/api/admin-automation";
import { AdminAutomationRunsPanel } from "./admin-automation-runs";

vi.mock("@/lib/api/admin-automation", () => ({
  getAdminAutomationRun: vi.fn(),
  getAdminAutomationRuns: vi.fn(),
}));

const run = {
  id: "run-1",
  workflow_id: "workflow-1",
  workflow_name: "Lead follow-up",
  workflow_status: "active",
  workflow_deleted: false,
  organization_id: "org-1",
  organization_name: "Example Clinics",
  status: "failed",
  trigger: "event",
  steps_total: 2,
  steps_completed: 1,
  error_message: "Model call failed.",
  created_at: "2027-01-01T11:00:00Z",
  started_at: "2027-01-01T11:00:00Z",
  finished_at: "2027-01-01T11:01:30Z",
  duration_seconds: 90,
};

const populated: AdminAutomationRunList = {
  available: true,
  generated_at: "2027-01-01T12:00:00Z",
  items: [run],
  total: 1,
  limit: 25,
  offset: 0,
  counts_by_status: [
    { key: "queued", count: 2 },
    { key: "failed", count: 1 },
  ],
  note: "Run and step inputs, outputs and step configuration are customer content and are not shown in the admin console.",
};

const detail: AdminAutomationRunDetail = {
  generated_at: "2027-01-01T12:00:00Z",
  run,
  steps: [
    {
      id: "step-1",
      order_index: 0,
      type: "ai_prompt",
      name: "Draft reply",
      status: "completed",
      error_message: null,
      started_at: "2027-01-01T11:00:00Z",
      finished_at: "2027-01-01T11:00:30Z",
      duration_seconds: 30,
    },
    {
      id: "step-2",
      order_index: 1,
      type: "notification",
      name: "Notify team",
      status: "failed",
      error_message: "Model call failed.",
      started_at: "2027-01-01T11:00:30Z",
      finished_at: "2027-01-01T11:01:30Z",
      duration_seconds: 60,
    },
  ],
  steps_recorded: 2,
  steps_truncated: false,
  note: populated.note,
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getAdminAutomationRuns).mockResolvedValue(populated);
  vi.mocked(getAdminAutomationRun).mockResolvedValue(detail);
});

describe("AdminAutomationRunsPanel", () => {
  it("lists recorded runs and opens the step timeline", async () => {
    render(<AdminAutomationRunsPanel />);

    expect(await screen.findByText("Workflow runs")).toBeInTheDocument();
    expect(await screen.findByText("Lead follow-up")).toBeInTheDocument();
    expect(screen.getByText("Example Clinics")).toBeInTheDocument();
    expect(screen.getByText(/Across the whole store: queued 2 · failed 1/)).toBeInTheDocument();
    expect(
      screen.getByText(/pausing a customer workflow from admin is not offered/),
    ).toBeInTheDocument();
    expect(getAdminAutomationRuns).toHaveBeenCalledWith(undefined);

    fireEvent.click(screen.getByRole("button", { name: "View run" }));

    expect(await screen.findByText("Run detail — Lead follow-up")).toBeInTheDocument();
    expect(getAdminAutomationRun).toHaveBeenCalledWith("run-1");
    expect(screen.getByText("1. Draft reply")).toBeInTheDocument();
    expect(screen.getByText("2. Notify team")).toBeInTheDocument();
    // Run error and the failed step's error are both shown as recorded.
    expect(screen.getAllByText(/Model call failed\./)).toHaveLength(2);
  });

  it("reloads with the chosen status filter", async () => {
    render(<AdminAutomationRunsPanel />);
    await screen.findByText("Lead follow-up");

    fireEvent.change(screen.getByLabelText("Workflow run status"), {
      target: { value: "failed" },
    });
    await waitFor(() => expect(getAdminAutomationRuns).toHaveBeenCalledWith("failed"));
  });

  it("states the empty state without invented runs", async () => {
    vi.mocked(getAdminAutomationRuns).mockResolvedValue({
      ...populated,
      items: [],
      total: 0,
      counts_by_status: [],
    });
    render(<AdminAutomationRunsPanel />);

    expect(await screen.findByText("No workflow runs have been recorded yet.")).toBeInTheDocument();
    expect(screen.getByText(/No runs have been recorded yet/)).toBeInTheDocument();
  });

  it("shows an unreadable store as unavailable, not empty", async () => {
    vi.mocked(getAdminAutomationRuns).mockResolvedValue({
      ...populated,
      available: false,
      items: [],
      total: null,
      counts_by_status: [],
      note: "Workflow runs could not be read just now, so no run list is shown. This is an unreadable store, not evidence that no runs exist.",
    });
    render(<AdminAutomationRunsPanel />);

    expect(await screen.findByText(/unreadable store, not evidence/)).toBeInTheDocument();
    expect(screen.queryByText("No workflow runs have been recorded yet.")).not.toBeInTheDocument();
  });

  it("surfaces a detail load failure without hiding the list", async () => {
    vi.mocked(getAdminAutomationRun).mockRejectedValue(new Error("Run lookup failed."));
    render(<AdminAutomationRunsPanel />);
    await screen.findByText("Lead follow-up");

    fireEvent.click(screen.getByRole("button", { name: "View run" }));

    expect(
      await screen.findByText("This run could not be loaded. Try again shortly."),
    ).toBeInTheDocument();
    expect(screen.getByText("Lead follow-up")).toBeInTheDocument();
  });
});
