// Retention status for operational records, for platform administrators.
// The server counts with the same target definitions the daily worker
// prune pass deletes by: per target the window, cutoff, total records,
// records past the window awaiting the next pass, and the oldest record.
// Operational records only; customer/business data is never counted. The
// latest recorded prune pass is included (null until the first recorded
// pass; only successful passes record themselves).

import { apiRequest } from "./client";

export type AdminRetentionTarget = {
  key: string;
  label: string;
  window_days: number;
  cutoff_at: string;
  total_records: number;
  eligible_records: number;
  oldest_record_at: string | null;
  state: "awaiting_prune" | "within_window";
};

export type AdminRetentionLastPrune = {
  started_at: string;
  finished_at: string;
  total_removed: number;
  removed_counts: Record<string, number>;
};

export type AdminRetentionStatus = {
  generated_at: string;
  last_prune: AdminRetentionLastPrune | null;
  prune_interval_hours: number;
  targets: AdminRetentionTarget[];
  total_eligible_records: number;
  targets_awaiting_prune: number;
  notes: string[];
};

export function getAdminRetentionStatus(): Promise<AdminRetentionStatus> {
  return apiRequest<AdminRetentionStatus>("/super-admin/retention");
}
