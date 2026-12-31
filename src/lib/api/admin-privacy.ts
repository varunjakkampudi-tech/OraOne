// Data-subject (privacy) request queue for platform administrators.
//
// Tracking only: a request is recorded by an administrator after it
// arrives through an existing channel (email, contact form, account
// settings) — there is no public intake — and completing a row never
// exports, corrects or deletes data by itself. The work happens
// through the existing account controls and the closing note records
// what was done. `due_at` is an internal 30-day operating target
// from receipt, not a legal deadline.

import { apiRequest } from "./client";

export type AdminPrivacyRequestType =
  "access" | "export" | "correction" | "deletion" | "withdraw_consent" | "other";

export type AdminPrivacyRequestStatus =
  "received" | "identity_verification" | "in_progress" | "completed" | "rejected";

export type AdminPrivacyRequestSource = "email" | "contact_form" | "account_settings" | "other";

export type AdminPrivacyRequestDueState =
  "overdue" | "due_soon" | "within_target" | "closed_on_time" | "closed_late" | "unknown";

export type AdminPrivacyRequest = {
  id: string;
  request_type: AdminPrivacyRequestType;
  status: AdminPrivacyRequestStatus;
  source: AdminPrivacyRequestSource;
  requester_email: string;
  requester_name: string | null;
  subject_user_id: string | null;
  summary: string;
  received_at: string | null;
  due_at: string | null;
  due_state: AdminPrivacyRequestDueState;
  assigned_to_user_id: string | null;
  assigned_at: string | null;
  identity_verified_at: string | null;
  identity_verified_by_user_id: string | null;
  status_changed_at: string | null;
  status_changed_by_user_id: string | null;
  completion_note: string | null;
  created_by_user_id: string | null;
  created_at: string | null;
};

export type AdminPrivacyRequestList = {
  items: AdminPrivacyRequest[];
  by_status: { status: AdminPrivacyRequestStatus; count: number }[];
  overdue_count: number;
  internal_target_days: number;
  total: number;
  limit: number;
  offset: number;
};

export type AdminPrivacyRequestResult = {
  request: AdminPrivacyRequest;
  changed: boolean;
};

export type AdminPrivacyRequestCreate = {
  request_type: AdminPrivacyRequestType;
  source: AdminPrivacyRequestSource;
  requester_email: string;
  requester_name?: string;
  summary: string;
  received_at?: string;
};

export function listAdminPrivacyRequests(
  limit = 50,
  offset = 0,
  query?: string,
  status?: AdminPrivacyRequestStatus,
  requestType?: AdminPrivacyRequestType,
): Promise<AdminPrivacyRequestList> {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (query) params.set("q", query);
  if (status) params.set("status", status);
  if (requestType) params.set("request_type", requestType);
  return apiRequest<AdminPrivacyRequestList>(`/super-admin/privacy-requests?${params}`);
}

export function createAdminPrivacyRequest(
  payload: AdminPrivacyRequestCreate,
): Promise<{ request: AdminPrivacyRequest; created: boolean }> {
  return apiRequest("/super-admin/privacy-requests", { method: "POST", body: payload });
}

function transition(
  requestId: string,
  action: string,
  note?: string,
): Promise<AdminPrivacyRequestResult> {
  return apiRequest(`/super-admin/privacy-requests/${encodeURIComponent(requestId)}/${action}`, {
    method: "POST",
    body: note === undefined ? {} : { note },
  });
}

export function startAdminPrivacyVerification(
  requestId: string,
): Promise<AdminPrivacyRequestResult> {
  return transition(requestId, "start-verification");
}

export function markAdminPrivacyVerified(requestId: string): Promise<AdminPrivacyRequestResult> {
  return transition(requestId, "mark-verified");
}

export function completeAdminPrivacyRequest(
  requestId: string,
  note: string,
): Promise<AdminPrivacyRequestResult> {
  return transition(requestId, "complete", note);
}

export function rejectAdminPrivacyRequest(
  requestId: string,
  note: string,
): Promise<AdminPrivacyRequestResult> {
  return transition(requestId, "reject", note);
}

export function reopenAdminPrivacyRequest(requestId: string): Promise<AdminPrivacyRequestResult> {
  return transition(requestId, "reopen");
}

export function assignAdminPrivacyRequest(
  requestId: string,
  assigneeUserId: string | null,
): Promise<AdminPrivacyRequestResult> {
  return apiRequest(`/super-admin/privacy-requests/${encodeURIComponent(requestId)}/assign`, {
    method: "POST",
    body: { assignee_user_id: assigneeUserId },
  });
}
