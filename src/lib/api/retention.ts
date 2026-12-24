import { apiRequest } from "./client";

// Customer retention list, derived server-side from the leads,
// conversations and booking requests the business already has. Counts are
// counts of those records; nothing is estimated and this surface never
// messages a customer.

export type RetentionSegment = "inactive" | "repeat" | "recent";

export type RetentionCustomer = {
  customer_key: string;
  name: string | null;
  email: string | null;
  phone: string | null;
  /** Any of inactive | repeat | recent; a customer can be in several. */
  segments: string[];
  first_seen_at: string;
  last_activity_at: string;
  days_since_last_activity: number;
  visit_count: number;
  lead_count: number;
  conversation_count: number;
  booking_request_count: number;
  confirmed_booking_count: number;
  open_booking_request_count: number;
  last_service_name: string | null;
  next_action: string;
  next_action_text: string;
  do_not_contact: boolean;
  do_not_contact_channels: string[];
  lead_ids: string[];
  conversation_ids: string[];
  booking_request_ids: string[];
};

export type RetentionCustomers = {
  segment: string | null;
  /** Customers matching the segment, before the limit. */
  total: number;
  counts: { all: number; inactive: number; repeat: number; recent: number };
  /** True when a source hit its read cap, so older customers may be missing. */
  truncated: boolean;
  customers: RetentionCustomer[];
};

export function listRetentionCustomers(projectId: string, segment?: RetentionSegment, limit = 100) {
  const query = segment ? `?segment=${segment}&limit=${limit}` : `?limit=${limit}`;
  return apiRequest<RetentionCustomers>(`/retention/customers${query}`, { projectId });
}
