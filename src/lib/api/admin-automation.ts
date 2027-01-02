// Automation run drill-down for platform admins. Read-only: the server
// returns run/step identity, status, timing and truncated error text
// only — never run or step inputs, outputs or step configuration, which
// are customer content. Pausing a customer workflow from admin is not
// offered.

import { apiRequest } from "./client";

export type AdminAutomationRun = {
  id: string;
  workflow_id: string;
  workflow_name: string;
  workflow_status: string;
  workflow_deleted: boolean;
  organization_id: string;
  organization_name: string | null;
  status: string;
  trigger: string;
  steps_total: number;
  steps_completed: number;
  error_message: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_seconds: number | null;
};

export type AdminAutomationRunList = {
  available: boolean;
  generated_at: string;
  items: AdminAutomationRun[];
  total: number | null;
  limit: number;
  offset: number;
  counts_by_status: { key: string; count: number }[];
  note: string;
};

export type AdminAutomationRunStep = {
  id: string;
  order_index: number;
  type: string;
  name: string;
  status: string;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_seconds: number | null;
};

export type AdminAutomationRunDetail = {
  generated_at: string;
  run: AdminAutomationRun;
  steps: AdminAutomationRunStep[];
  steps_recorded: number;
  steps_truncated: boolean;
  note: string;
};

export function getAdminAutomationRuns(status?: string): Promise<AdminAutomationRunList> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest<AdminAutomationRunList>(`/super-admin/automation/runs${query}`);
}

export function getAdminAutomationRun(runId: string): Promise<AdminAutomationRunDetail> {
  return apiRequest<AdminAutomationRunDetail>(
    `/super-admin/automation/runs/${encodeURIComponent(runId)}`,
  );
}
