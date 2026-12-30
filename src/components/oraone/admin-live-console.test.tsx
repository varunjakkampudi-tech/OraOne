import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  getAdminAlerts,
  getAdminConsoleHealth,
  type AdminConsoleHealth,
  type AdminOperationalAlert,
} from "@/lib/api/admin";
import {
  AdminLiveAlerts,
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

vi.mock("@/lib/api/admin", () => ({
  getAdminConsoleHealth: vi.fn(),
  getAdminAlerts: vi.fn(),
  evaluateAdminAlerts: vi.fn(),
}));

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

const neverSeenWorker = {
  status: "never_seen",
  note: "No worker heartbeat has been recorded yet.",
  heartbeat_interval_seconds: 30,
  stale_after_seconds: 90,
  alive_count: 0,
  stale_count: 0,
  last_seen_at: null,
  last_seen_age_seconds: null,
  workers: [],
};

const snapshot: AdminConsoleHealth = {
  generated_at: "2026-12-28T03:15:00Z",
  health: {
    database: { status: "operational", latency_ms: 1.2 },
    worker: neverSeenWorker,
    host: { cpu: null, ram: null, disk: null, source: "unavailable" },
  },
  requests: {
    source: "persisted_hourly_buckets",
    scope: "all workers, persisted hourly buckets (UTC)",
    requests_observed: 0,
    by_status_class: {},
    server_errors_observed: 0,
    error_rate_pct: null,
    error_rate_target_pct: 0.5,
    within_target: null,
    avg_duration_ms: null,
    persisted: {
      available: true,
      scope: "all workers, persisted hourly buckets (UTC)",
      note: "Trailing hourly buckets.",
      last_24h: {
        total_requests: 0,
        server_errors: 0,
        bucket_count: 0,
        latest_bucket_start: null,
        error_rate_pct: null,
        within_target: null,
      },
      last_7d: {
        total_requests: 0,
        server_errors: 0,
        bucket_count: 0,
        latest_bucket_start: null,
        error_rate_pct: null,
        within_target: null,
      },
    },
  },
  errors: {
    last_1h: 0,
    last_24h: 0,
    last_7d: 2,
    top_routes_24h: [],
    source: "error_events (scrubbed 5xx records)",
  },
  ai: { last_24h: emptyWindow, last_7d: emptyWindow, last_30d: emptyWindow },
  automation: {
    workflows_by_status: [],
    runs_24h_by_status: [],
    runs_7d: 0,
    worker: neverSeenWorker,
  },
  security: { events_24h: 0, events_7d_by_severity: [] },
  support: {
    submissions_7d_by_type: [],
    tickets_by_status: [],
    note: "Replying is from the team mailbox.",
  },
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

  it("monitoring prefers the persisted all-worker error rate when buckets hold data", async () => {
    vi.mocked(getAdminConsoleHealth).mockResolvedValue({
      ...snapshot,
      requests: {
        ...snapshot.requests,
        requests_observed: 2000,
        server_errors_observed: 1,
        error_rate_pct: 0.05,
        within_target: true,
        persisted: {
          ...snapshot.requests.persisted,
          last_24h: {
            total_requests: 2000,
            server_errors: 1,
            bucket_count: 24,
            latest_bucket_start: "2026-12-28T03:00:00Z",
            error_rate_pct: 0.05,
            within_target: true,
          },
          last_7d: {
            total_requests: 10000,
            server_errors: 20,
            bucket_count: 168,
            latest_bucket_start: "2026-12-28T03:00:00Z",
            error_rate_pct: 0.2,
            within_target: true,
          },
        },
      },
    });
    render(<AdminLiveConsoleMonitoring />);
    expect(await screen.findByText("Error rate (24h, all workers)")).toBeInTheDocument();
    expect(screen.getByText("0.05%")).toBeInTheDocument();
    expect(screen.getByText(/Last 7 days: 0\.2%/)).toBeInTheDocument();
  });

  it("AI usage shows stored-cost absence instead of inventing spend", async () => {
    render(<AdminLiveAiUsage />);
    expect((await screen.findAllByText("Not stored")).length).toBe(3);
    expect(screen.getByText(/floor, not total provider spend/)).toBeInTheDocument();
  });

  it("automation and backups report empty/unknown plainly", async () => {
    const { unmount } = render(<AdminLiveAutomation />);
    expect(await screen.findByText("No workflows exist yet.")).toBeInTheDocument();
    // No heartbeat is shown as never seen, never as operational/alive.
    expect(screen.getByText("Never seen")).toBeInTheDocument();
    expect(screen.getAllByText(/No worker heartbeat has been recorded yet/).length).toBeGreaterThan(
      0,
    );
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

describe("operational alerts panel", () => {
  const firing: AdminOperationalAlert = {
    id: "a1",
    alert_key: "worker_stale",
    kind: "worker_stale",
    severity: "high",
    status: "firing",
    summary: "Background worker heartbeat is stale",
    details: null,
    first_fired_at: "2026-12-29T05:00:00Z",
    last_evaluated_at: "2026-12-29T05:05:00Z",
    resolved_at: null,
    occurrence_count: 2,
    last_paged_at: null,
    last_page_status: "not_configured",
    last_page_event: null,
    last_paged_severity: null,
    last_page_http_status: null,
    last_page_error: null,
    page_count: 0,
  };

  it("shows firing state and that nobody was paged without a webhook", async () => {
    vi.mocked(getAdminAlerts).mockResolvedValue({ alerts: [firing], status_filter: null });
    render(<AdminLiveAlerts />);
    expect(await screen.findByText(/worker stale — Background worker/)).toBeInTheDocument();
    expect(screen.getByText(/nobody was paged/)).toBeInTheDocument();
    expect(screen.getByText("Firing now")).toBeInTheDocument();
  });

  it("shows an honest empty state before any alert is recorded", async () => {
    vi.mocked(getAdminAlerts).mockResolvedValue({ alerts: [], status_filter: null });
    render(<AdminLiveAlerts />);
    expect(
      await screen.findByText(/No operational alert has been recorded yet/),
    ).toBeInTheDocument();
    expect(screen.getByText("No alert condition is firing")).toBeInTheDocument();
  });
});
