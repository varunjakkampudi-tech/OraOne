// Availability and latency SLOs for platform administrators.
// Availability is request-success measured from persisted hourly
// request buckets inside the platform (target 99.5%, the complement
// of the <0.5% server-error target), not an external uptime probe;
// empty windows arrive as no_data with null figures, never 100%.

import { apiRequest } from "./client";

export type AdminSloWindow = {
  key: string;
  label: string;
  status: "met" | "breached" | "no_data" | "unavailable";
  total_requests: number | null;
  server_errors: number | null;
  availability_pct: number | null;
  error_rate_pct: number | null;
  error_budget_allowed_errors: number | null;
  error_budget_consumed_pct: number | null;
  error_budget_remaining_errors: number | null;
  latency_status: "met" | "breached" | "no_data" | "disabled" | "unavailable";
  latency_sample_count: number | null;
  avg_latency_ms: number | null;
  latency_max_ms: number | null;
  bucket_count: number | null;
  window_hours: number | null;
  window_start: string | null;
  latest_bucket_start: string | null;
};

export type AdminSloOverview = {
  generated_at: string;
  targets: {
    availability_target_pct: number;
    error_rate_target_pct: number;
    latency_threshold_ms: number | null;
    latency_target: string;
  };
  windows: AdminSloWindow[];
  notes: string[];
};

export function getAdminSloOverview(): Promise<AdminSloOverview> {
  return apiRequest<AdminSloOverview>("/super-admin/slo");
}
