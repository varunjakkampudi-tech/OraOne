import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  getAdminAlerts,
  getAdminConsoleHealth,
  type AdminConsoleHealth,
  type AdminOperationalAlert,
} from "@/lib/api/admin";
import {
  getAdminLegalDocumentDetail,
  getAdminLegalOverview,
  type AdminLegalDocumentDetail,
  type AdminLegalOverview,
} from "@/lib/api/admin-legal";
import { getAdminRetentionStatus, type AdminRetentionStatus } from "@/lib/api/admin-retention";
import {
  getAdminSloOverview,
  type AdminSloOverview,
  type AdminSloWindow,
} from "@/lib/api/admin-slo";
import {
  AdminLiveAlerts,
  AdminLiveAiUsage,
  AdminLiveAutomation,
  AdminLiveBackups,
  AdminLiveConsoleMonitoring,
  AdminLiveLegal,
  AdminLiveSlo,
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
  listAllAdminAdministrators: vi.fn().mockResolvedValue({ items: [], total: 0 }),
}));

vi.mock("@/lib/api/admin-privacy", () => ({
  listAdminPrivacyRequests: vi.fn().mockResolvedValue({
    items: [],
    by_status: [
      { status: "received", count: 0 },
      { status: "identity_verification", count: 0 },
      { status: "in_progress", count: 0 },
      { status: "completed", count: 0 },
      { status: "rejected", count: 0 },
    ],
    overdue_count: 0,
    internal_target_days: 30,
    total: 0,
    limit: 50,
    offset: 0,
  }),
  createAdminPrivacyRequest: vi.fn(),
  startAdminPrivacyVerification: vi.fn(),
  markAdminPrivacyVerified: vi.fn(),
  completeAdminPrivacyRequest: vi.fn(),
  rejectAdminPrivacyRequest: vi.fn(),
  reopenAdminPrivacyRequest: vi.fn(),
  assignAdminPrivacyRequest: vi.fn(),
}));

vi.mock("@/lib/api/admin-legal", () => ({
  getAdminLegalOverview: vi.fn(),
  getAdminLegalDocumentDetail: vi.fn(),
}));

vi.mock("@/lib/api/admin-slo", () => ({
  getAdminSloOverview: vi.fn(),
}));

vi.mock("@/lib/api/admin-retention", () => ({
  getAdminRetentionStatus: vi.fn(),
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
  auxiliary_calls: null,
  auxiliary_cost_usd: null,
  auxiliary_by_purpose: [],
  total_recorded_cost_usd: null,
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

const legalOverview: AdminLegalOverview = {
  generated_at: "2026-12-30T17:00:00Z",
  versions_approved: true,
  accounts_with_consent_records: 3,
  documents: [
    {
      document: "terms",
      label: "Terms of Service",
      path: "/terms",
      current_version: "2026-12-21",
      current_version_approved: true,
      required_at_signup: true,
      recorded_accounts: 3,
      granted: 3,
      declined: 0,
      on_current_version: 2,
      on_older_versions: 1,
      versions: [
        {
          version: "2026-12-21",
          is_current: true,
          granted: 2,
          declined: 0,
          first_recorded_at: "2026-12-28T17:00:00Z",
          last_recorded_at: "2026-12-29T17:00:00Z",
        },
        {
          version: "2026-11-01",
          is_current: false,
          granted: 1,
          declined: 0,
          first_recorded_at: "2026-11-20T17:00:00Z",
          last_recorded_at: "2026-11-20T17:00:00Z",
        },
      ],
    },
    {
      document: "marketing",
      label: "Marketing emails",
      path: null,
      current_version: "2026-12-21",
      current_version_approved: true,
      required_at_signup: false,
      recorded_accounts: 2,
      granted: 1,
      declined: 1,
      on_current_version: 2,
      on_older_versions: 0,
      versions: [
        {
          version: "2026-12-21",
          is_current: true,
          granted: 1,
          declined: 1,
          first_recorded_at: "2026-12-28T17:00:00Z",
          last_recorded_at: "2026-12-29T17:00:00Z",
        },
      ],
    },
  ],
  notes: [
    "Counts cover recorded signups only: accounts created before consent recording began have no consent rows.",
    "No cookie consent state is recorded: the site sets essential cookies only, so there is no cookie choice to report. Marketing consent is the optional signup choice.",
  ],
};

const legalDocumentDetail: AdminLegalDocumentDetail = {
  generated_at: "2026-12-30T17:00:00Z",
  document: "terms",
  label: "Terms of Service",
  path: "/terms",
  current_version: "2026-12-21",
  current_version_approved: true,
  required_at_signup: true,
  recorded_accounts: 3,
  granted: 3,
  declined: 0,
  granted_percent: 100,
  on_current_version: 2,
  on_older_versions: 1,
  on_current_version_percent: 66.7,
  versions: [
    {
      version: "2026-12-21",
      is_current: true,
      version_approved: true,
      granted: 2,
      declined: 0,
      recorded_accounts: 2,
      share_of_recorded_percent: 66.7,
      first_recorded_at: "2026-12-28T17:00:00Z",
      last_recorded_at: "2026-12-29T17:00:00Z",
    },
    {
      version: "2026-11-01",
      is_current: false,
      version_approved: true,
      granted: 1,
      declined: 0,
      recorded_accounts: 1,
      share_of_recorded_percent: 33.3,
      first_recorded_at: "2026-11-20T17:00:00Z",
      last_recorded_at: "2026-11-20T17:00:00Z",
    },
  ],
  monthly: [
    {
      month: "2026-11",
      granted: 1,
      declined: 0,
      recorded_accounts: 1,
      is_current_month: false,
    },
    {
      month: "2026-12",
      granted: 2,
      declined: 0,
      recorded_accounts: 2,
      is_current_month: true,
    },
  ],
  monthly_window_months: 12,
  recorded_before_window: 0,
  accounts_with_any_consent_record: 3,
  accounts_with_records_missing_this_document: 0,
  notes: [
    "Counts cover recorded signups only: accounts created before consent recording began have no consent rows.",
  ],
};

const sloWindowMet: AdminSloWindow = {
  key: "last_24h",
  label: "Last 24 hours",
  status: "met",
  total_requests: 2000,
  server_errors: 4,
  availability_pct: 99.8,
  error_rate_pct: 0.2,
  error_budget_allowed_errors: 10,
  error_budget_consumed_pct: 40,
  error_budget_remaining_errors: 6,
  latency_status: "met",
  latency_sample_count: 2000,
  avg_latency_ms: 200,
  latency_max_ms: 3000,
  bucket_count: 20,
  window_hours: 24,
  window_start: "2026-12-30T03:00:00Z",
  latest_bucket_start: "2026-12-31T02:00:00Z",
};

const sloOverview: AdminSloOverview = {
  generated_at: "2026-12-31T02:30:00Z",
  targets: {
    availability_target_pct: 99.5,
    error_rate_target_pct: 0.5,
    latency_threshold_ms: 1000,
    latency_target: "mean measured response duration at or below the latency alert threshold",
  },
  windows: [
    sloWindowMet,
    {
      key: "last_30d",
      label: "Last 30 days",
      status: "no_data",
      total_requests: 0,
      server_errors: 0,
      availability_pct: null,
      error_rate_pct: null,
      error_budget_allowed_errors: null,
      error_budget_consumed_pct: null,
      error_budget_remaining_errors: null,
      latency_status: "no_data",
      latency_sample_count: 0,
      avg_latency_ms: null,
      latency_max_ms: null,
      bucket_count: 0,
      window_hours: 720,
      window_start: "2026-12-01T03:00:00Z",
      latest_bucket_start: null,
    },
  ],
  notes: [
    "Availability is request-success measured from persisted hourly request buckets inside the platform, not an external uptime probe.",
  ],
};

const retentionStatus: AdminRetentionStatus = {
  generated_at: "2026-12-31T17:00:00Z",
  last_prune: {
    started_at: "2026-12-31T16:59:00Z",
    finished_at: "2026-12-31T17:00:00Z",
    total_removed: 9,
    removed_counts: { error_events: 9 },
  },
  prune_interval_hours: 24,
  targets: [
    {
      key: "error_events",
      label: "Error events",
      window_days: 30,
      cutoff_at: "2026-12-01T17:00:00Z",
      total_records: 12,
      eligible_records: 3,
      oldest_record_at: "2026-11-20T17:00:00Z",
      state: "awaiting_prune",
    },
    {
      key: "api_request_logs",
      label: "API request logs",
      window_days: 90,
      cutoff_at: "2026-10-02T17:00:00Z",
      total_records: 40,
      eligible_records: 0,
      oldest_record_at: "2026-12-15T17:00:00Z",
      state: "within_window",
    },
  ],
  total_eligible_records: 3,
  targets_awaiting_prune: 1,
  notes: [
    "Operational records only: customer and business data is never pruned by this pass and is not counted here.",
    "Only successful passes are recorded, in the same transaction as their deletes; a failed pass records nothing.",
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getAdminConsoleHealth).mockResolvedValue(snapshot);
  vi.mocked(getAdminLegalOverview).mockResolvedValue(legalOverview);
  vi.mocked(getAdminLegalDocumentDetail).mockResolvedValue(legalDocumentDetail);
  vi.mocked(getAdminSloOverview).mockResolvedValue(sloOverview);
  vi.mocked(getAdminRetentionStatus).mockResolvedValue(retentionStatus);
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
    // Auxiliary and total recorded cost are likewise not invented.
    expect(screen.getAllByText("Not recorded").length).toBe(6);
    expect(screen.getByText(/floor, not total provider spend/)).toBeInTheDocument();
  });

  it("AI usage shows auxiliary cost by purpose beside reply cost", async () => {
    const windowWithAux = {
      ...emptyWindow,
      messages: 40,
      ai_replies: 20,
      tokens: 9000,
      stored_cost_usd: 0.25,
      messages_with_stored_cost: 20,
      cost_coverage_pct: 100,
      auxiliary_calls: 15,
      auxiliary_cost_usd: 0.05,
      auxiliary_by_purpose: [
        { purpose: "title", calls: 12, cost_usd: 0.03 },
        { purpose: "document_embedding", calls: 3, cost_usd: 0.02 },
      ],
      total_recorded_cost_usd: 0.3,
      cost_note: "Auxiliary calls are recorded separately by purpose.",
    };
    vi.mocked(getAdminConsoleHealth).mockResolvedValue({
      ...snapshot,
      ai: { last_24h: windowWithAux, last_7d: windowWithAux, last_30d: windowWithAux },
    });
    render(<AdminLiveAiUsage />);
    expect(await screen.findByText("Auxiliary AI cost by purpose (30 days)")).toBeInTheDocument();
    expect(screen.getByText("document embedding")).toBeInTheDocument();
    expect(screen.getAllByText("$0.3").length).toBe(3);
    expect(screen.getAllByText(/\$0\.05 \(15 calls\)/).length).toBe(3);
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

  it("legal page shows version stamps and recorded consent with honest limits", async () => {
    render(<AdminLiveLegal />);
    expect(await screen.findByText("Document versions & recorded consent")).toBeInTheDocument();
    expect(screen.getByText("Accounts with consent records")).toBeInTheDocument();
    // Current version stamp, approved state and the older-version split.
    expect(screen.getByText("Terms of Service (required at signup)")).toBeInTheDocument();
    expect(screen.getByText("2 (1 on older versions)")).toBeInTheDocument();
    // Overview rows for terms/marketing, plus the document detail row.
    expect(screen.getAllByText("2026-12-21 (current)").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Marketing emails (optional at signup)")).toBeInTheDocument();
    // Limits are stated, not hidden: pre-recording accounts and cookies.
    expect(screen.getAllByText(/before consent recording began/).length).toBeGreaterThan(0);
    expect(screen.getByText(/No cookie consent state is recorded/)).toBeInTheDocument();
  });

  it("legal page document detail shows versions, monthly trend and completeness", async () => {
    render(<AdminLiveLegal />);
    expect(await screen.findByText("Missing this record")).toBeInTheDocument();
    expect(screen.getByText("Document detail")).toBeInTheDocument();
    expect(getAdminLegalDocumentDetail).toHaveBeenCalledWith("terms");
    expect(screen.getAllByText("66.7%").length).toBeGreaterThan(0);
    expect(screen.getByText("2026-12 (current month, partial)")).toBeInTheDocument();
    expect(screen.getByText("Recorded answers by month")).toBeInTheDocument();

    vi.mocked(getAdminLegalDocumentDetail).mockResolvedValue({
      ...legalDocumentDetail,
      document: "marketing",
      label: "Marketing emails",
      path: null,
      required_at_signup: false,
      recorded_accounts: 2,
      granted: 1,
      declined: 1,
      granted_percent: 50,
      accounts_with_records_missing_this_document: 1,
      recorded_before_window: 2,
    });
    fireEvent.click(screen.getByRole("button", { name: "Marketing emails" }));
    expect(await screen.findByText(/recorded before/)).toBeInTheDocument();
    expect(getAdminLegalDocumentDetail).toHaveBeenCalledWith("marketing");
    expect(screen.getByText(/this many have none for this document/)).toBeInTheDocument();
  });

  it("legal page states an unapproved version plainly", async () => {
    vi.mocked(getAdminLegalOverview).mockResolvedValue({
      ...legalOverview,
      versions_approved: false,
      accounts_with_consent_records: 0,
      documents: legalOverview.documents.map((doc) => ({
        ...doc,
        current_version: "draft-2027-01-01",
        current_version_approved: false,
        recorded_accounts: 0,
        granted: 0,
        declined: 0,
        on_current_version: 0,
        on_older_versions: 0,
        versions: [],
      })),
    });
    render(<AdminLiveLegal />);
    expect((await screen.findAllByText("Not approved")).length).toBeGreaterThan(0);
    expect(
      screen.getByText(/Production refuses to create accounts until every version is approved/),
    ).toBeInTheDocument();
    expect(screen.getByText("No signup consent has been recorded yet.")).toBeInTheDocument();
  });

  it("legal page shows retention windows and prune backlog with honest limits", async () => {
    render(<AdminLiveLegal />);
    expect(await screen.findByText("Operational record retention")).toBeInTheDocument();
    expect(screen.getByText("Records awaiting prune")).toBeInTheDocument();
    expect(screen.getByText(/Across 1 of 2 record sets/)).toBeInTheDocument();
    expect(screen.getByText("Error events")).toBeInTheDocument();
    expect(screen.getByText("30 days")).toBeInTheDocument();
    expect(screen.getByText("Awaiting prune")).toBeInTheDocument();
    expect(screen.getByText("Within window")).toBeInTheDocument();
    // Limits stated, not hidden: operational only, recorded pass shown.
    expect(
      screen.getAllByText(/customer and business data is never pruned/).length,
    ).toBeGreaterThan(0);
    expect(screen.getByText(/Last recorded pass finished/)).toBeInTheDocument();
    expect(screen.getByText(/removed 9 records/)).toBeInTheDocument();
    expect(screen.getAllByText(/Only successful passes are recorded/).length).toBeGreaterThan(0);
  });

  it("retention panel shows nothing awaiting prune when all sets are within window", async () => {
    vi.mocked(getAdminRetentionStatus).mockResolvedValue({
      ...retentionStatus,
      targets: retentionStatus.targets.map((t) => ({
        ...t,
        total_records: 0,
        eligible_records: 0,
        oldest_record_at: null,
        state: "within_window" as const,
      })),
      total_eligible_records: 0,
      targets_awaiting_prune: 0,
      last_prune: null,
    });
    render(<AdminLiveLegal />);
    expect(await screen.findByText("Nothing is past its retention window")).toBeInTheDocument();
    // No recorded pass is stated plainly, never shown as a success.
    expect(screen.getByText(/no prune pass has been recorded yet/)).toBeInTheDocument();
    expect(screen.getAllByText("None recorded")).toHaveLength(2);
    expect(screen.queryByText("Awaiting prune")).not.toBeInTheDocument();
  });

  it("SLO panel shows availability, error budget and coverage with honest limits", async () => {
    render(<AdminLiveSlo />);
    expect(await screen.findByText("Availability & latency targets (SLO)")).toBeInTheDocument();
    expect(screen.getByText("99.8%")).toBeInTheDocument();
    expect(screen.getByText(/40% of 10 allowed server errors \(6 remaining\)/)).toBeInTheDocument();
    expect(screen.getByText(/200 ms mean/)).toBeInTheDocument();
    expect(screen.getByText("20 of 24 hourly buckets recorded")).toBeInTheDocument();
    // Empty window is no data, never 100%.
    expect(screen.getAllByText("No data yet").length).toBeGreaterThan(0);
    expect(screen.queryByText("100%")).not.toBeInTheDocument();
    expect(screen.getAllByText(/not an external uptime probe/).length).toBeGreaterThan(0);
  });

  it("SLO panel states a breached target and disabled latency plainly", async () => {
    vi.mocked(getAdminSloOverview).mockResolvedValue({
      ...sloOverview,
      targets: { ...sloOverview.targets, latency_threshold_ms: null },
      windows: [
        {
          ...sloWindowMet,
          status: "breached",
          availability_pct: 98,
          error_budget_consumed_pct: 400,
          error_budget_remaining_errors: -30,
          latency_status: "disabled",
        },
      ],
    });
    render(<AdminLiveSlo />);
    expect(await screen.findByText("98%")).toBeInTheDocument();
    expect(screen.getAllByText(/Target breached/).length).toBeGreaterThan(0);
    expect(screen.getByText(/400% of 10 allowed server errors/)).toBeInTheDocument();
    expect(screen.getByText("Latency target disabled on the server")).toBeInTheDocument();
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
