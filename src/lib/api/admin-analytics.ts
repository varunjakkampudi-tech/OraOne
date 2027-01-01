// Platform analytics for super-admins and admins. The server returns aggregate counts only:
// no message text, names, emails or phone numbers.

import { apiRequest } from "./client";

export type DailyPoint = { date: string; count: number };

export type PlatformAnalytics = {
  window_days: number;
  generated_at: string;
  totals: {
    organizations: number;
    active_users_30d: number;
    conversations_30d: number;
    messages_30d: number;
    leads_30d: number;
    calls_placed_30d: number;
    workflows_run_30d: number;
  };
  channel_mix: Record<string, number>;
  errors: {
    requests_30d: number;
    server_errors_30d: number;
    error_rate_pct: number;
    source: string;
  };
  daily: {
    conversations: DailyPoint[];
    messages: DailyPoint[];
    server_errors: DailyPoint[];
  };
};

export function getAdminAnalyticsOverview(): Promise<PlatformAnalytics> {
  return apiRequest<PlatformAnalytics>("/admin/analytics/overview");
}

export type CohortRetentionCell = {
  week_offset: number;
  active_organizations: number;
  pct: number | null;
  partial: boolean;
};

export type SignupCohort = {
  week_start: string;
  signups: number;
  retention: CohortRetentionCell[];
};

export type FunnelStage = {
  key: string;
  label: string;
  organizations: number;
  pct_of_signups: number | null;
  step_pct: number | null;
};

export type CohortAnalytics = {
  generated_at: string;
  weeks: number;
  window_start: string;
  current_week_start: string;
  activity_signal: string;
  acquisition_channel: { recorded: boolean; note: string };
  cohorts: SignupCohort[];
  funnel: {
    stages: FunnelStage[];
    median_days_to_first_assistant: number | null;
    median_days_to_first_conversation: number | null;
    note: string;
  };
  note: string;
};

/**
 * Weekly signup cohort retention and the activation funnel, from
 * recorded timestamps only. Acquisition channel is not recorded at
 * signup, so the server reports that plainly instead of a channel
 * funnel.
 */
export function getAdminCohortAnalytics(weeks = 12): Promise<CohortAnalytics> {
  return apiRequest<CohortAnalytics>(`/super-admin/analytics/cohorts?weeks=${weeks}`);
}
