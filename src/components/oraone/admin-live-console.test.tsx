import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getAdminConsoleHealth, type AdminConsoleHealth } from "@/lib/api/admin";
import {
  AdminLiveAiUsage,
  AdminLiveAutomation,
  AdminLiveBackups,
  AdminLiveConsoleMonitoring,
  AdminLiveLegal,
} from "./admin-live-console";

vi.mock("@tanstack/react-router", async () => {
  const { createElement } = await import("react");
  return {
    Link: ({ children, to }: { children?: ReactNode; to?: string }) =>
      createElement("a", { href: typeof to === "string" ? to : "#" }, children),
  };
});

vi.mock("@/lib/api/admin", () => ({ getAdminConsoleHealth: vi.fn() }));

const emptyWindow = {
  messages: 0,
  ai_replies: 0,
  tokens: 0,
  stored_cost_usd: null,
  messages_with_stored_cost: 0,
  messages_with_cost_status: 0,
  messages_without_stored_cost: 0,
  cost_coverage_pct: null,
  cost_note: "Stored cost is a floor, not total provider spend.",
};

const snapshot: AdminConsoleHealth = {
  generated_at: "2026-12-28T03:15:00Z",
  health: {
    database: { status: "operational", latency_ms: 1.2 },
    host: { cpu: null, ram: null, disk: null, source: "unavailable" },
  },
  requests: {
    scope: "this worker process since it started; resets on restart",
    requests_observed: 0,
    by_status_class: {},
    server_errors_observed: 0,
    error_rate_pct: null,
    error_rate_target_pct: 0.5,
    within_target: null,
    avg_duration_ms: null,
  },
  errors: {
    last_1h: 0,
    last_24h: 0,
    last_7d: 2,
    top_routes_24h: [],
    source: "error_events (scrubbed 5xx records)",
  },
  ai: { last_24h: emptyWindow, last_7d: emptyWindow, last_30d: emptyWindow },
  automation: { workflows_by_status: [], runs_24h_by_status: [], runs_7d: 0 },
  security: { events_24h: 0, events_7d_by_severity: [] },
  support: { submissions_7d_by_type: [], note: "No ticket status yet." },
  billing: { invoices_by_status: [], note: "Free beta: billing is off." },
  backup: {
    status: "not_configured",
    note: "ORAONE_BACKUP_DIR is not set for this process.",
    backup_count: null,
    latest_backup_at: null,
    latest_age_hours: null,
    record_status: "never_recorded",
    recording_configured: false,
    warnings: ["No backup run has been recorded yet."],
    last_successful_backup: null,
    last_success_age_hours: null,
    backup_stale: null,
    stale_after_hours: 36,
    last_successful_drill: null,
    last_drill_age_days: null,
    drill_stale: true,
    drill_stale_after_days: 35,
  },
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getAdminConsoleHealth).mockResolvedValue(snapshot);
});

describe("console-health panels show honest empty states", () => {
  it("monitoring shows no-data error rate against the 0.5% target, not 0%", async () => {
    render(<AdminLiveConsoleMonitoring />);
    expect(await screen.findByText("No data yet")).toBeInTheDocument();
    expect(screen.getByText(/Target below 0\.5%/)).toBeInTheDocument();
    expect(screen.getByText(/No server errors were recorded/)).toBeInTheDocument();
  });

  it("AI usage shows stored-cost absence instead of inventing spend", async () => {
    render(<AdminLiveAiUsage />);
    expect((await screen.findAllByText("Not stored")).length).toBe(3);
    expect(screen.getByText(/floor, not total provider spend/)).toBeInTheDocument();
  });

  it("automation and backups report empty/unknown plainly", async () => {
    const { unmount } = render(<AdminLiveAutomation />);
    expect(await screen.findByText("No workflows exist yet.")).toBeInTheDocument();
    unmount();
    render(<AdminLiveBackups />);
    expect(await screen.findByText("not configured")).toBeInTheDocument();
    expect(screen.getByText("Unknown")).toBeInTheDocument();
    // No recorded run is shown as never recorded, never as a success.
    expect(screen.getAllByText("Never recorded")).toHaveLength(2);
    expect(screen.getByText(/Recording is not configured on the server/)).toBeInTheDocument();
  });

  it("legal page links the real public pages", () => {
    render(<AdminLiveLegal />);
    expect(screen.getByRole("link", { name: /Privacy Policy/ })).toHaveAttribute(
      "href",
      "/privacy",
    );
    expect(screen.getByRole("link", { name: /Cookie Policy/ })).toHaveAttribute("href", "/cookies");
    expect(screen.getByRole("link", { name: /Terms of Service/ })).toHaveAttribute(
      "href",
      "/terms",
    );
  });
});
