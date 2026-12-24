import { apiRequest } from "./client";

// Organization analytics for the workspace (project) over a window of days.

export type AnalyticsOverview = {
  range_days: number;
  generated_at: string;
  totals: {
    agents: number;
    conversations: number;
    messages: number;
    workflows: number;
    workflow_runs: number;
    knowledge_bases: number;
    documents: number;
    members: number;
    qualified_conversations: number;
    conversion_rate: number;
  };
  series: {
    conversations: { date: string; count: number }[];
    messages: { date: string; count: number }[];
    workflow_runs: { date: string; count: number }[];
  };
  breakdowns: {
    conversations_by_channel: Record<string, number>;
    conversations_by_status: Record<string, number>;
    workflow_runs_by_status: Record<string, number>;
  };
  top_agents: { agent_id: string; name: string; conversations: number }[];
};

export function getAnalyticsOverview(projectId: string, days = 30) {
  return apiRequest<AnalyticsOverview>(`/analytics/overview?days=${days}`, { projectId });
}

/**
 * Daily results email for the organization (owner/admin only, off by
 * default). When on, yesterday's counts-only report is emailed to active
 * owners/admins at send_hour_local in the chosen timezone.
 * delivery_configured is false when no mail provider is set up, in which
 * case an enabled report still sends nothing.
 */
export type DailyReportSettings = {
  enabled: boolean;
  timezone: string;
  send_hour_local: number;
  delivery_configured: boolean;
};

function checkedDailyReportSettings(value: unknown): DailyReportSettings {
  const settings = value as Partial<DailyReportSettings> | null;
  if (
    !settings ||
    typeof settings !== "object" ||
    Array.isArray(settings) ||
    typeof settings.enabled !== "boolean" ||
    typeof settings.timezone !== "string" ||
    !settings.timezone ||
    typeof settings.send_hour_local !== "number" ||
    typeof settings.delivery_configured !== "boolean"
  ) {
    throw new Error("Daily report setting response was incomplete.");
  }
  return settings as DailyReportSettings;
}

export async function getDailyReportSettings() {
  return checkedDailyReportSettings(await apiRequest<unknown>("/analytics/daily-report/settings"));
}

export async function updateDailyReportSettings(enabled: boolean, timezone: string) {
  return checkedDailyReportSettings(
    await apiRequest<unknown>("/analytics/daily-report/settings", {
      method: "PUT",
      body: { enabled, timezone },
    }),
  );
}
