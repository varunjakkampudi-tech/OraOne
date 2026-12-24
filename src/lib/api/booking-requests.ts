import { apiRequest } from "./client";

// Booking requests are visitors asking the business to book a service.
// They are scoped to a workspace (project): pass the workspace id as
// projectId and the backend scopes every read and change to it.
//
// A request starts as "requested" and is never a confirmed booking until
// someone on the team confirms it here. Allowed moves (enforced by the
// backend): requested -> confirmed / declined / cancelled,
// confirmed -> cancelled, declined / cancelled -> requested (reopen).

export const BOOKING_REQUEST_STATUSES = [
  "requested",
  "confirmed",
  "declined",
  "cancelled",
] as const;

export type BookingRequestStatus = (typeof BOOKING_REQUEST_STATUSES)[number];

export type BookingRequest = {
  id: string;
  organization_id: string;
  project_id: string;
  widget_id: string | null;
  conversation_id: string | null;
  lead_id: string | null;
  service_name: string;
  /** The instant the visitor asked for, when they picked one. */
  preferred_at: string | null;
  /** The visitor's own words, for example "tomorrow evening". */
  preferred_text: string | null;
  /** The agreed time. Set only once the team has confirmed. */
  scheduled_at: string | null;
  contact_name: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  /** The visitor's note about the request. */
  notes: string | null;
  status: BookingRequestStatus;
  /** Internal team note. Never shown to the visitor. */
  owner_note: string | null;
  status_changed_at: string | null;
  status_changed_by: string | null;
  source: string;
  created_at: string;
  updated_at: string;
};

/**
 * Fields accepted by PATCH /booking-requests/{id}. Omitted = unchanged;
 * owner_note set to null clears it. `override_slot_conflict` is sent only after the
 * owner has seen a 409 conflict message and chosen to go ahead anyway.
 */
export type BookingRequestUpdate = {
  status?: BookingRequestStatus;
  scheduled_at?: string;
  owner_note?: string | null;
  override_slot_conflict?: boolean;
};

// Every response is checked field by field before it reaches a screen.
// A malformed payload must become a plain load error, never a crash in
// the middle of rendering (the lesson from the analytics crash).

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isDateString(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && !Number.isNaN(Date.parse(value));
}

function requiredString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

/** A nullable string field: string, null, or absent. Anything else is malformed. */
function nullableString(value: unknown): string | null | undefined {
  if (value === undefined || value === null) return null;
  return typeof value === "string" ? value : undefined;
}

/** A nullable date field: a parseable date string, null, or absent. */
function nullableDate(value: unknown): string | null | undefined {
  if (value === undefined || value === null) return null;
  return isDateString(value) ? value : undefined;
}

const MALFORMED = "Booking request response was incomplete.";

export function parseBookingRequest(value: unknown): BookingRequest {
  if (!isRecord(value)) throw new Error(MALFORMED);

  const status = value["status"];
  if (
    !requiredString(value["id"]) ||
    !requiredString(value["organization_id"]) ||
    !requiredString(value["project_id"]) ||
    !requiredString(value["service_name"]) ||
    !requiredString(value["source"]) ||
    typeof status !== "string" ||
    !(BOOKING_REQUEST_STATUSES as readonly string[]).includes(status) ||
    !isDateString(value["created_at"]) ||
    !isDateString(value["updated_at"])
  ) {
    throw new Error(MALFORMED);
  }

  const widgetId = nullableString(value["widget_id"]);
  const conversationId = nullableString(value["conversation_id"]);
  const leadId = nullableString(value["lead_id"]);
  const preferredAt = nullableDate(value["preferred_at"]);
  const preferredText = nullableString(value["preferred_text"]);
  const scheduledAt = nullableDate(value["scheduled_at"]);
  const contactName = nullableString(value["contact_name"]);
  const contactEmail = nullableString(value["contact_email"]);
  const contactPhone = nullableString(value["contact_phone"]);
  const notes = nullableString(value["notes"]);
  const ownerNote = nullableString(value["owner_note"]);
  const statusChangedAt = nullableDate(value["status_changed_at"]);
  const statusChangedBy = nullableString(value["status_changed_by"]);

  if (
    widgetId === undefined ||
    conversationId === undefined ||
    leadId === undefined ||
    preferredAt === undefined ||
    preferredText === undefined ||
    scheduledAt === undefined ||
    contactName === undefined ||
    contactEmail === undefined ||
    contactPhone === undefined ||
    notes === undefined ||
    ownerNote === undefined ||
    statusChangedAt === undefined ||
    statusChangedBy === undefined
  ) {
    throw new Error(MALFORMED);
  }

  return {
    id: value["id"],
    organization_id: value["organization_id"],
    project_id: value["project_id"],
    widget_id: widgetId,
    conversation_id: conversationId,
    lead_id: leadId,
    service_name: value["service_name"],
    preferred_at: preferredAt,
    preferred_text: preferredText,
    scheduled_at: scheduledAt,
    contact_name: contactName,
    contact_email: contactEmail,
    contact_phone: contactPhone,
    notes,
    status: status as BookingRequestStatus,
    owner_note: ownerNote,
    status_changed_at: statusChangedAt,
    status_changed_by: statusChangedBy,
    source: value["source"],
    created_at: value["created_at"],
    updated_at: value["updated_at"],
  };
}

export function parseBookingRequestList(value: unknown): BookingRequest[] {
  if (!Array.isArray(value)) throw new Error(MALFORMED);
  return value.map(parseBookingRequest);
}

/** Newest first. The backend caps a page at 500; callers say so honestly. */
export const BOOKING_REQUEST_PAGE_LIMIT = 500;

export async function listBookingRequests(
  projectId: string,
  status?: BookingRequestStatus,
): Promise<BookingRequest[]> {
  const query = status
    ? `?limit=${BOOKING_REQUEST_PAGE_LIMIT}&status=${encodeURIComponent(status)}`
    : `?limit=${BOOKING_REQUEST_PAGE_LIMIT}`;
  return parseBookingRequestList(
    await apiRequest<unknown>(`/booking-requests${query}`, { projectId }),
  );
}

export async function updateBookingRequest(
  projectId: string,
  bookingRequestId: string,
  update: BookingRequestUpdate,
): Promise<BookingRequest> {
  return parseBookingRequest(
    await apiRequest<unknown>(`/booking-requests/${encodeURIComponent(bookingRequestId)}`, {
      method: "PATCH",
      body: update,
      projectId,
    }),
  );
}
