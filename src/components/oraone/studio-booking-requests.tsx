import { useEffect, useState } from "react";
import { CalendarCheck, Mail, Phone, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  BOOKING_REQUEST_PAGE_LIMIT,
  BOOKING_REQUEST_STATUSES,
  listBookingRequests,
  updateBookingRequest,
  type BookingRequest,
  type BookingRequestStatus,
  type BookingRequestUpdate,
} from "@/lib/api/booking-requests";
import { ApiError, messageOf } from "@/lib/api/client";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { GrowthChip, GrowthPage, type GrowthChipKind } from "./studio-growth-ui";
import { EmptyState, ErrorNotice, ListSkeleton, Notice, PageHeader } from "./studio-ui";

// Owner booking requests: visitors ask through the website chat, and the
// team confirms, declines, cancels or reopens each request here. A request
// is not a confirmed booking until someone confirms it on this screen.
// Every row and count comes from the booking-requests API for the current
// workspace; nothing here is sample data.

const STATUS_LABELS: Record<BookingRequestStatus, string> = {
  requested: "Requested",
  confirmed: "Confirmed",
  declined: "Declined",
  cancelled: "Cancelled",
};

const STATUS_CHIP_KINDS: Record<BookingRequestStatus, GrowthChipKind> = {
  requested: "attention",
  confirmed: "live",
  declined: "neutral",
  cancelled: "neutral",
};

const EMPTY_COPY: Record<BookingRequestStatus, { title: string; body: string }> = {
  requested: {
    title: "No booking requests waiting",
    body: "When a visitor asks to book a service through your website chat, the request appears here for you to confirm or decline.",
  },
  confirmed: {
    title: "No confirmed bookings yet",
    body: "Bookings you confirm from the Requested tab will appear here.",
  },
  declined: {
    title: "Nothing declined",
    body: "Requests you decline will appear here. You can reopen one if things change.",
  },
  cancelled: {
    title: "Nothing cancelled",
    body: "Cancelled bookings will appear here. You can reopen one if things change.",
  },
};

type ActionKind = "confirm" | "decline" | "cancel" | "reopen";

const ACTIONS: Record<
  ActionKind,
  {
    status: BookingRequestStatus;
    button: string;
    heading: string;
    explain: (item: BookingRequest) => string;
    yes: string;
    done: (item: BookingRequest) => string;
    failure: string;
  }
> = {
  confirm: {
    status: "confirmed",
    button: "Confirm booking",
    heading: "Confirm this booking?",
    explain: (item) =>
      `${visitorName(item)} asked for ${item.service_name}. Confirming means you will keep this time for them. Please let the customer know once you have confirmed.`,
    yes: "Yes, confirm booking",
    done: (item) =>
      `Booking confirmed for ${visitorName(item)}. Please let the customer know. Find it under Confirmed.`,
    failure: "Couldn't confirm this booking. Nothing was changed.",
  },
  decline: {
    status: "declined",
    button: "Decline",
    heading: "Decline this request?",
    explain: (item) =>
      `You are telling ${visitorName(item)} you cannot take this booking. Please let the customer know, so they can choose another time.`,
    yes: "Yes, decline request",
    done: (item) =>
      `Request from ${visitorName(item)} declined. Please let the customer know. Find it under Declined.`,
    failure: "Couldn't decline this request. Nothing was changed.",
  },
  cancel: {
    status: "cancelled",
    button: "Cancel booking",
    heading: "Cancel this booking?",
    explain: (item) =>
      `This cancels the booking for ${visitorName(item)}. Please let the customer know as soon as you can.`,
    yes: "Yes, cancel booking",
    done: (item) =>
      `Booking for ${visitorName(item)} cancelled. Please let the customer know. Find it under Cancelled.`,
    failure: "Couldn't cancel this booking. Nothing was changed.",
  },
  reopen: {
    status: "requested",
    button: "Reopen request",
    heading: "Reopen this request?",
    explain: (item) =>
      `This puts ${visitorName(item)}'s request back in the waiting list. It is not confirmed until you confirm it.`,
    yes: "Yes, reopen request",
    done: (item) =>
      `Request from ${visitorName(item)} reopened. Find it under Requested to confirm or decline it.`,
    failure: "Couldn't reopen this request. Nothing was changed.",
  },
};

function actionsFor(status: BookingRequestStatus): ActionKind[] {
  switch (status) {
    case "requested":
      return ["confirm", "decline", "cancel"];
    case "confirmed":
      return ["cancel"];
    case "declined":
    case "cancelled":
      return ["reopen"];
  }
}

function visitorName(item: BookingRequest): string {
  return item.contact_name?.trim() || "This customer";
}

function formatWhen(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

/** Value for a datetime-local input, in the owner's own timezone. */
function toLocalInputValue(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function timeLine(item: BookingRequest): string {
  if (item.status === "confirmed" && item.scheduled_at) {
    return `Booked for ${formatWhen(item.scheduled_at)}`;
  }
  const parts: string[] = [];
  if (item.preferred_at) parts.push(`Asked for ${formatWhen(item.preferred_at)}`);
  if (item.preferred_text) parts.push(`“${item.preferred_text}”`);
  return parts.join(" · ") || "No preferred time given";
}

type PendingAction = { id: string; kind: ActionKind };
type Conflict = { id: string; kind: ActionKind; message: string; update: BookingRequestUpdate };

export function BookingRequestsPage() {
  const workspace = useStudioWorkspace();
  const projectId = workspace.id ?? "";
  const [filter, setFilter] = useState<BookingRequestStatus>("requested");
  const [items, setItems] = useState<BookingRequest[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [scheduledDraft, setScheduledDraft] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<{ id: string; message: string } | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const [notice, setNotice] = useState("");

  // Reset the list when the workspace changes, so one workspace's
  // requests are never shown under another workspace's name.
  const listKey = `${projectId}:${reloadKey}`;
  const [listKeySeen, setListKeySeen] = useState(listKey);
  if (listKeySeen !== listKey) {
    setListKeySeen(listKey);
    setItems(null);
    setLoadError("");
    setPending(null);
    setConflict(null);
    setActionError(null);
  }

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    listBookingRequests(projectId)
      .then((rows) => {
        if (cancelled) return;
        setItems(rows);
        setLoadError("");
      })
      .catch((err) => {
        if (!cancelled) {
          setLoadError(
            messageOf(err, "Couldn't load booking requests. Please try again in a moment."),
          );
        }
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, reloadKey]);

  const counts = BOOKING_REQUEST_STATUSES.reduce(
    (all, status) => ({
      ...all,
      [status]: items?.filter((item) => item.status === status).length ?? 0,
    }),
    {} as Record<BookingRequestStatus, number>,
  );
  const visible = items?.filter((item) => item.status === filter) ?? [];
  const capped = items !== null && items.length >= BOOKING_REQUEST_PAGE_LIMIT;
  const live = items !== null && loadError === "";

  function openAction(item: BookingRequest, kind: ActionKind) {
    setPending({ id: item.id, kind });
    setNoteDraft(item.owner_note ?? "");
    setScheduledDraft(toLocalInputValue(item.scheduled_at ?? item.preferred_at));
    setActionError(null);
    setConflict(null);
    setNotice("");
  }

  function closeAction() {
    setPending(null);
    setActionError(null);
  }

  function applyUpdated(updated: BookingRequest, kind: ActionKind) {
    setItems((current) =>
      current ? current.map((item) => (item.id === updated.id ? updated : item)) : current,
    );
    setPending(null);
    setConflict(null);
    setActionError(null);
    setNotice(ACTIONS[kind].done(updated));
  }

  async function sendUpdate(
    item: BookingRequest,
    kind: ActionKind,
    update: BookingRequestUpdate,
    isOverride: boolean,
  ) {
    if (!projectId) return;
    setBusyId(item.id);
    setActionError(null);
    try {
      const updated = await updateBookingRequest(projectId, item.id, update);
      applyUpdated(updated, kind);
    } catch (err) {
      if (!isOverride && err instanceof ApiError && err.status === 409) {
        // A clash the owner can decide on (for example another booking at
        // the same time). Show the server's plain message and offer to go
        // ahead anyway; the override flag is sent only if they choose it.
        setPending(null);
        setConflict({ id: item.id, kind, message: err.message, update });
      } else {
        // Includes a refused override: show it plainly and stop, rather
        // than offering the same override again in a loop.
        setConflict(null);
        setActionError({ id: item.id, message: messageOf(err, ACTIONS[kind].failure) });
      }
    } finally {
      setBusyId(null);
    }
  }

  function submitPending(item: BookingRequest) {
    if (!pending || pending.id !== item.id) return;
    const kind = pending.kind;
    const update: BookingRequestUpdate = {
      status: ACTIONS[kind].status,
      owner_note: noteDraft.trim() || null,
    };
    if (kind === "confirm" && scheduledDraft) {
      const agreed = new Date(scheduledDraft);
      if (Number.isNaN(agreed.getTime())) {
        setActionError({
          id: item.id,
          message: "That agreed date and time doesn't look right. Please check it.",
        });
        return;
      }
      update.scheduled_at = agreed.toISOString();
    }
    void sendUpdate(item, kind, update, false);
  }

  return (
    <StudioFrame>
      <GrowthPage>
        <PageHeader
          title="Booking requests"
          description="Customers who asked to book through your website chat. A request is not a confirmed booking until you confirm it here."
          live={live}
          action={
            <Button
              variant="outline"
              disabled={!projectId || items === null}
              onClick={() => setReloadKey((n) => n + 1)}
            >
              <RefreshCw aria-hidden="true" />
              Refresh
            </Button>
          }
        />

        {workspace.error && <Notice kind="error">{workspace.error}</Notice>}

        {workspace.loaded && !projectId && !workspace.error && (
          <EmptyState title="No workspace yet" icon={CalendarCheck}>
            Create a workspace first. Booking requests from your website chat will appear here.
          </EmptyState>
        )}

        {projectId && (
          <>
            <div
              className="flex flex-wrap gap-2"
              role="tablist"
              aria-label="Booking request status"
            >
              {BOOKING_REQUEST_STATUSES.map((status) => {
                const active = filter === status;
                return (
                  <button
                    key={status}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => {
                      setFilter(status);
                      setPending(null);
                      setConflict(null);
                      setActionError(null);
                    }}
                    className={`inline-flex min-h-11 items-center gap-1.5 rounded-full border px-3.5 text-sm font-semibold whitespace-nowrap focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54] ${
                      active
                        ? "border-[#0F5C54] bg-[#0F5C54] text-white"
                        : "border-[#E7E0D4] bg-white text-[#1C2420] hover:bg-[#FAF7F2]"
                    }`}
                  >
                    {STATUS_LABELS[status]}
                    {items !== null && (
                      <span
                        aria-label={`${counts[status]} ${STATUS_LABELS[status].toLowerCase()}`}
                        className={`rounded-full px-1.5 text-xs font-bold ${
                          active ? "bg-white/20 text-white" : "bg-[#F3EEE5] text-[#5C665F]"
                        }`}
                      >
                        {counts[status]}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            {notice && <Notice>{notice}</Notice>}

            {capped && (
              <Notice>
                Showing your latest {BOOKING_REQUEST_PAGE_LIMIT} booking requests. Older ones may
                not be in this list or its counts.
              </Notice>
            )}

            {loadError && (
              <ErrorNotice message={loadError} onRetry={() => setReloadKey((n) => n + 1)} />
            )}

            {items === null && !loadError && (
              <ListSkeleton rows={3} label="Loading booking requests…" />
            )}

            {items !== null && visible.length === 0 && (
              <EmptyState title={EMPTY_COPY[filter].title} icon={CalendarCheck}>
                {EMPTY_COPY[filter].body}
              </EmptyState>
            )}

            {visible.length > 0 && (
              <ul className="grid gap-3" aria-label={`${STATUS_LABELS[filter]} booking requests`}>
                {visible.map((item) => {
                  const isPending = pending?.id === item.id;
                  const itemConflict = conflict?.id === item.id ? conflict : null;
                  const busy = busyId === item.id;
                  return (
                    <li
                      key={item.id}
                      className="rounded-2xl border border-[#E7E0D4] bg-white p-4 shadow-[0_1px_2px_rgba(28,36,32,.05),0_4px_14px_rgba(28,36,32,.04)] sm:p-5"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <h2 className="text-base font-bold break-words">{item.service_name}</h2>
                          <p className="mt-0.5 text-sm font-medium text-[#0B4741]">
                            {timeLine(item)}
                          </p>
                        </div>
                        <GrowthChip kind={STATUS_CHIP_KINDS[item.status]}>
                          {STATUS_LABELS[item.status]}
                        </GrowthChip>
                      </div>

                      <div className="mt-3 grid gap-1 text-sm">
                        <p className="break-words">
                          <strong>{item.contact_name?.trim() || "Name not given"}</strong>
                          <span className="text-[#5C665F]">
                            {" "}
                            · Asked on {formatWhen(item.created_at)}
                            {item.source === "widget" ? " · From your website" : ""}
                          </span>
                        </p>
                        {item.notes && (
                          <p className="break-words text-[#5C665F]">Customer note: {item.notes}</p>
                        )}
                        {item.owner_note && (
                          <p className="break-words text-[#5C665F]">Your note: {item.owner_note}</p>
                        )}
                      </div>

                      {(item.contact_phone || item.contact_email) && (
                        <div className="mt-3 flex flex-wrap gap-2">
                          {item.contact_phone && (
                            <a
                              href={`tel:${item.contact_phone.replace(/[\s()-]/g, "")}`}
                              className="inline-flex min-h-11 min-w-0 items-center gap-1.5 rounded-full border border-[#E7E0D4] bg-[#FAF7F2] px-3.5 text-sm font-semibold break-all text-[#0B4741] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54]"
                            >
                              <Phone className="size-4 shrink-0" aria-hidden="true" />
                              {item.contact_phone}
                            </a>
                          )}
                          {item.contact_email && (
                            <a
                              href={`mailto:${item.contact_email}`}
                              className="inline-flex min-h-11 min-w-0 items-center gap-1.5 rounded-full border border-[#E7E0D4] bg-[#FAF7F2] px-3.5 text-sm font-semibold break-all text-[#0B4741] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54]"
                            >
                              <Mail className="size-4 shrink-0" aria-hidden="true" />
                              {item.contact_email}
                            </a>
                          )}
                        </div>
                      )}

                      {!isPending && !itemConflict && (
                        <div className="mt-4 flex flex-wrap gap-2">
                          {actionsFor(item.status).map((kind, index) => (
                            <Button
                              key={kind}
                              variant={index === 0 && kind === "confirm" ? "default" : "outline"}
                              disabled={busy}
                              onClick={() => openAction(item, kind)}
                            >
                              {ACTIONS[kind].button}
                            </Button>
                          ))}
                        </div>
                      )}

                      {actionError?.id === item.id && !isPending && !itemConflict && (
                        <div className="mt-3">
                          <ErrorNotice message={actionError.message} />
                        </div>
                      )}

                      {isPending && pending && (
                        <div className="mt-4 grid gap-3 rounded-xl border border-[#E7E0D4] bg-[#FAF7F2] p-4">
                          <div className="grid gap-1">
                            <h3 className="font-bold">{ACTIONS[pending.kind].heading}</h3>
                            <p className="text-sm leading-snug text-[#5C665F]">
                              {ACTIONS[pending.kind].explain(item)}
                            </p>
                          </div>

                          {pending.kind === "confirm" && (
                            <label className="grid gap-1 text-sm font-medium">
                              Agreed date and time (optional)
                              <input
                                type="datetime-local"
                                value={scheduledDraft}
                                onChange={(event) => setScheduledDraft(event.target.value)}
                                className="min-h-11 w-full min-w-0 rounded-lg border border-[#E7E0D4] bg-white px-3 py-2 text-sm font-normal"
                              />
                              <span className="text-xs font-normal text-[#5C665F]">
                                Leave as the time the customer asked for, or change it if you agreed
                                a different time with them.
                              </span>
                            </label>
                          )}

                          <label className="grid gap-1 text-sm font-medium">
                            Note for your team (optional)
                            <textarea
                              value={noteDraft}
                              maxLength={1000}
                              onChange={(event) => setNoteDraft(event.target.value)}
                              placeholder="Only your team sees this."
                              className="min-h-20 w-full min-w-0 rounded-lg border border-[#E7E0D4] bg-white px-3 py-2 text-sm font-normal"
                            />
                          </label>

                          {actionError?.id === item.id && (
                            <ErrorNotice message={actionError.message} />
                          )}

                          <div className="flex flex-wrap gap-2">
                            <Button disabled={busy} onClick={() => submitPending(item)}>
                              {busy ? "Please wait…" : ACTIONS[pending.kind].yes}
                            </Button>
                            <Button variant="outline" disabled={busy} onClick={closeAction}>
                              Go back
                            </Button>
                          </div>
                        </div>
                      )}

                      {itemConflict && (
                        <div
                          role="alert"
                          className="mt-4 grid gap-3 rounded-xl border border-[#E8A33D]/60 bg-[#FBEEDD] p-4"
                        >
                          <div className="grid gap-1">
                            <h3 className="font-bold">Please check this first</h3>
                            <p className="text-sm leading-snug">{itemConflict.message}</p>
                            <p className="text-sm leading-snug text-[#5C665F]">
                              Nothing was changed yet. You can go ahead anyway, or keep this request
                              as it is.
                            </p>
                          </div>
                          {actionError?.id === item.id && (
                            <ErrorNotice message={actionError.message} />
                          )}
                          <div className="flex flex-wrap gap-2">
                            <Button
                              disabled={busy}
                              onClick={() =>
                                void sendUpdate(
                                  item,
                                  itemConflict.kind,
                                  { ...itemConflict.update, override_slot_conflict: true },
                                  true,
                                )
                              }
                            >
                              {busy
                                ? "Please wait…"
                                : `${ACTIONS[itemConflict.kind].button} anyway`}
                            </Button>
                            <Button
                              variant="outline"
                              disabled={busy}
                              onClick={() => setConflict(null)}
                            >
                              Keep as is
                            </Button>
                          </div>
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </>
        )}
      </GrowthPage>
    </StudioFrame>
  );
}
