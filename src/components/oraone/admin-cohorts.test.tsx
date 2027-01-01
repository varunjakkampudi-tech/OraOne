import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getAdminCohortAnalytics, type CohortAnalytics } from "@/lib/api/admin-analytics";
import { AdminCohortsPanel } from "./admin-cohorts";

vi.mock("@/lib/api/admin-analytics", () => ({
  getAdminCohortAnalytics: vi.fn(),
}));

const populated: CohortAnalytics = {
  generated_at: "2027-01-01T12:00:00Z",
  weeks: 4,
  window_start: "2026-12-07",
  current_week_start: "2026-12-28",
  activity_signal:
    "An organization counts as active in a week when at least one conversation was recorded for it in that week.",
  acquisition_channel: {
    recorded: false,
    note: "Acquisition channel is not recorded at signup, so no channel funnel can be shown.",
  },
  cohorts: [
    {
      week_start: "2026-12-07",
      signups: 2,
      retention: [
        { week_offset: 0, active_organizations: 1, pct: 50, partial: false },
        { week_offset: 1, active_organizations: 0, pct: 0, partial: false },
        { week_offset: 2, active_organizations: 1, pct: 50, partial: false },
        { week_offset: 3, active_organizations: 0, pct: 0, partial: true },
      ],
    },
    {
      week_start: "2026-12-28",
      signups: 1,
      retention: [{ week_offset: 0, active_organizations: 0, pct: 0, partial: true }],
    },
  ],
  funnel: {
    stages: [
      {
        key: "organization_created",
        label: "Organization created",
        organizations: 3,
        pct_of_signups: 100,
        step_pct: 100,
      },
      {
        key: "assistant_created",
        label: "Assistant created",
        organizations: 2,
        pct_of_signups: 66.7,
        step_pct: 66.7,
      },
      {
        key: "first_conversation",
        label: "First conversation",
        organizations: 1,
        pct_of_signups: 33.3,
        step_pct: 50,
      },
      {
        key: "first_lead",
        label: "First lead",
        organizations: 1,
        pct_of_signups: 33.3,
        step_pct: 100,
      },
    ],
    median_days_to_first_assistant: 0.5,
    median_days_to_first_conversation: 1,
    note: "Each stage counts organizations that reached it and every earlier stage.",
  },
  note: "Free beta: small signup numbers make percentages move sharply, and the current week is partial.",
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getAdminCohortAnalytics).mockResolvedValue(populated);
});

describe("AdminCohortsPanel", () => {
  it("renders the funnel, cohort retention and honest channel note", async () => {
    render(<AdminCohortsPanel />);

    expect(await screen.findByText("Cohorts, retention and activation")).toBeInTheDocument();
    expect(await screen.findByText("First conversation")).toBeInTheDocument();
    // Of-signups and step conversion both read 66.7% for this stage.
    expect(screen.getAllByText("66.7%")).toHaveLength(2);
    expect(screen.getByText(/Median time to first assistant: 0.5 days/)).toBeInTheDocument();
    expect(screen.getByText("2026-12-07")).toBeInTheDocument();
    // Two 50% retention cells plus the funnel's 50% step conversion.
    expect(screen.getAllByText("50%")).toHaveLength(3);
    // Current-week cells are marked partial (both cohorts reach it).
    expect(screen.getAllByText("0%*")).toHaveLength(2);
    expect(screen.getByText(/Acquisition channel is not recorded at signup/)).toBeInTheDocument();
    expect(getAdminCohortAnalytics).toHaveBeenCalledWith(12);
  });

  it("reloads with the chosen window", async () => {
    render(<AdminCohortsPanel />);
    await screen.findByText("First lead");

    fireEvent.change(screen.getByLabelText("Cohort window in weeks"), {
      target: { value: "4" },
    });
    await waitFor(() => expect(getAdminCohortAnalytics).toHaveBeenCalledWith(4));
  });

  it("states the empty state without invented percentages", async () => {
    vi.mocked(getAdminCohortAnalytics).mockResolvedValue({
      ...populated,
      cohorts: [
        {
          week_start: "2026-12-28",
          signups: 0,
          retention: [{ week_offset: 0, active_organizations: 0, pct: null, partial: true }],
        },
      ],
      funnel: {
        stages: populated.funnel.stages.map((stage) => ({
          ...stage,
          organizations: 0,
          pct_of_signups: null,
          step_pct: stage.key === "organization_created" ? 100 : null,
        })),
        median_days_to_first_assistant: null,
        median_days_to_first_conversation: null,
        note: populated.funnel.note,
      },
      note: "No organizations were created in this window yet, so there are no cohorts to retain.",
    });
    render(<AdminCohortsPanel />);

    expect(
      await screen.findByText(/No organizations were created in this window yet/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Median time to first assistant: no organization/)).toBeInTheDocument();
    expect(screen.queryByText("50%")).not.toBeInTheDocument();
  });

  it("shows a load error without hiding behind sample data", async () => {
    vi.mocked(getAdminCohortAnalytics).mockRejectedValue(new Error("boom"));
    render(<AdminCohortsPanel />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Cohort analytics could not be loaded",
    );
  });
});
