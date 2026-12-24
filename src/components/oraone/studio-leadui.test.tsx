import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/client";
import { getDailyReportSettings, updateDailyReportSettings } from "@/lib/api/analytics";
import type { Lead } from "@/lib/api/leads";
import { overdueLabel } from "@/lib/studio-helpers";
import { FollowUpBadge } from "./studio-lead-followup";
import { DailyReportCard } from "./studio-daily-report";

vi.mock("@/lib/api/analytics", () => ({
  getDailyReportSettings: vi.fn(),
  updateDailyReportSettings: vi.fn(),
}));

const baseLead: Lead = {
  id: "lead-1",
  name: "Example Person",
  email: "person@example.test",
  phone: null,
  company: null,
  intent: null,
  message: null,
  source: "chat",
  status: "New",
  temperature: "hot",
  score: 80,
  notes: null,
  created_at: "2026-12-20T00:00:00Z",
  updated_at: "2026-12-20T00:00:00Z",
};

describe("follow-up badge", () => {
  it("labels overdue time in plain words", () => {
    expect(overdueLabel(0.2)).toBe("due now");
    expect(overdueLabel(1.5)).toBe("1 hour overdue");
    expect(overdueLabel(5)).toBe("5 hours overdue");
    expect(overdueLabel(49)).toBe("2 days overdue");
  });

  it("shows call-now for a due hot lead and nothing for a closed lead", () => {
    const { rerender } = render(
      <FollowUpBadge
        lead={{
          ...baseLead,
          follow_up_due: true,
          follow_up_action: "call_now",
          follow_up_overdue_hours: 3,
        }}
      />,
    );
    expect(screen.getByText(/Call now · 3 hours overdue/)).toBeTruthy();
    rerender(<FollowUpBadge lead={{ ...baseLead, status: "Won", follow_up_action: "none" }} />);
    expect(screen.queryByText(/Call now|Follow-up due|Follow up by/)).toBeNull();
  });

  it("shows the next follow-up time when not due yet", () => {
    render(<FollowUpBadge lead={{ ...baseLead, next_follow_up_at: "2026-12-24T04:30:00Z" }} />);
    expect(screen.getByText(/Follow up by/)).toBeTruthy();
  });
});

describe("daily report email card", () => {
  beforeEach(() => {
    vi.mocked(getDailyReportSettings).mockReset();
    vi.mocked(updateDailyReportSettings).mockReset();
  });

  it("turns on only after the server confirms, keeping the timezone", async () => {
    vi.mocked(getDailyReportSettings).mockResolvedValue({
      enabled: false,
      timezone: "Asia/Kolkata",
      send_hour_local: 8,
      delivery_configured: true,
    });
    vi.mocked(updateDailyReportSettings).mockResolvedValue({
      enabled: true,
      timezone: "Asia/Kolkata",
      send_hour_local: 8,
      delivery_configured: true,
    });
    render(<DailyReportCard />);
    const toggle = await screen.findByRole("switch", { name: "Email the daily report" });
    expect(toggle.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(toggle);
    await waitFor(() => expect(toggle.getAttribute("aria-checked")).toBe("true"));
    expect(updateDailyReportSettings).toHaveBeenCalledWith(true, "Asia/Kolkata");
    expect(screen.getByText(/Daily report email is on/)).toBeTruthy();
  });

  it("keeps the saved state and explains when saving fails", async () => {
    vi.mocked(getDailyReportSettings).mockResolvedValue({
      enabled: false,
      timezone: "Asia/Kolkata",
      send_hour_local: 8,
      delivery_configured: false,
    });
    vi.mocked(updateDailyReportSettings).mockRejectedValue(new ApiError(500, "Server error."));
    render(<DailyReportCard />);
    const toggle = await screen.findByRole("switch", { name: "Email the daily report" });
    expect(screen.getByText(/Email delivery is not configured yet/)).toBeTruthy();
    fireEvent.click(toggle);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(toggle.getAttribute("aria-checked")).toBe("false");
  });

  it("tells non-admins the setting is restricted instead of showing a dead toggle", async () => {
    vi.mocked(getDailyReportSettings).mockRejectedValue(new ApiError(403, "Forbidden."));
    render(<DailyReportCard />);
    expect(await screen.findByText(/Only owners and admins/)).toBeTruthy();
    expect(screen.queryByRole("switch")).toBeNull();
  });
});
