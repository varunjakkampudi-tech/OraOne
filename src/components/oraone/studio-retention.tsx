import { useEffect, useState } from "react";
import { CalendarClock, Check, ChevronRight, Gift, Info, Star } from "lucide-react";
import { messageOf } from "@/lib/api/client";
import {
  listRetentionCustomers,
  type RetentionCustomer,
  type RetentionSegment,
} from "@/lib/api/retention";
import { GrowthCard, GrowthChip } from "./studio-growth-ui";
import { EmptyState, ErrorNotice, ListSkeleton, Notice } from "./studio-ui";

// Retention & loyalty top section, matching the approved Stitch screen
// (06.13): stamp-card preview and quick actions side by side, then the
// customers-to-bring-back list. Every number here is a real count from the
// retention API (leads, conversations, booking requests); the stamp card
// shows a real repeat customer's visit count, never sample data, and no
// action on this surface messages a customer by itself.

export type RetentionQuickAction = "repeat" | "review" | "referral";

const SEGMENT_TABS: { key: RetentionSegment | "all"; label: string }[] = [
  { key: "all", label: "All customers" },
  { key: "inactive", label: "Gone quiet" },
  { key: "repeat", label: "Repeat" },
  { key: "recent", label: "Recent" },
];

const SEGMENT_LABELS: Record<string, string> = {
  inactive: "Gone quiet",
  repeat: "Repeat customer",
  recent: "Recent",
};

function lastActivityLabel(days: number): string {
  if (days <= 0) return "Active today";
  if (days === 1) return "Last activity yesterday";
  return `Last activity ${days} days ago`;
}

function customerLabel(customer: RetentionCustomer): string {
  return customer.name || customer.email || customer.phone || "Customer";
}

function StampCard({
  workspaceName,
  customer,
  loading,
}: {
  workspaceName: string;
  customer: RetentionCustomer | null;
  loading: boolean;
}) {
  const visits = customer?.visit_count ?? 0;
  const filled = Math.min(visits, 8);
  return (
    <GrowthCard>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-lg font-bold">Loyalty Stamp Card Preview</h2>
          <p className="mt-0.5 truncate text-sm text-[#5C665F]">
            {workspaceName || "Your business"}
          </p>
        </div>
        <span className="rounded-full bg-[#F3EEE5] px-2.5 py-1 text-xs font-semibold text-[#5C665F]">
          Customer view
        </span>
      </div>

      <div className="mt-4 rounded-2xl border border-[#E7E0D4] bg-[#FAF7F2] p-4">
        {loading ? (
          <p className="text-sm text-[#5C665F]">Loading repeat customers…</p>
        ) : customer ? (
          <>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate font-bold">{customerLabel(customer)}</p>
                <p className="text-sm text-[#5C665F]">Repeat customer</p>
              </div>
              <span className="rounded-full bg-[#CDEEDD] px-2.5 py-1 text-xs font-semibold text-[#0B4741]">
                {visits} {visits === 1 ? "visit" : "visits"} so far
              </span>
            </div>
            <div
              className="mt-4 grid max-w-md grid-cols-8 gap-1.5 sm:gap-2"
              role="img"
              aria-label={`${filled} of 8 stamp circles filled from ${visits} recorded visits`}
            >
              {[0, 1, 2, 3, 4, 5, 6, 7].map((i) =>
                i < filled ? (
                  <span
                    key={i}
                    className="grid aspect-square w-full max-w-11 place-items-center rounded-full bg-[#0F5C54] text-white"
                  >
                    <Check className="size-5" aria-hidden="true" />
                  </span>
                ) : (
                  <span
                    key={i}
                    className="grid aspect-square w-full max-w-11 place-items-center rounded-full border border-dashed border-[#C9BFA9] text-sm text-[#5C665F]"
                  >
                    {i + 1}
                  </span>
                ),
              )}
            </div>
          </>
        ) : (
          <p className="text-sm leading-relaxed text-[#5C665F]">
            No repeat customers yet. When a customer comes back, their visit count will fill this
            stamp card. Nothing is shown until then.
          </p>
        )}
      </div>

      <p className="mt-4 flex items-start gap-2 border-t border-[#E7E0D4] pt-3 text-sm text-[#5C665F]">
        <Info className="mt-0.5 size-4 shrink-0 text-[#0F5C54]" aria-hidden="true" />
        <span>Messages send through channels available today (Email &amp; SMS)</span>
      </p>
      <p className="mt-2">
        <GrowthChip kind="soon">WhatsApp reminders — Coming soon</GrowthChip>
      </p>
    </GrowthCard>
  );
}

function QuickActions({ onQuickAction }: { onQuickAction: (kind: RetentionQuickAction) => void }) {
  const actions: {
    kind: RetentionQuickAction;
    icon: typeof CalendarClock;
    title: string;
    description: string;
  }[] = [
    {
      kind: "repeat",
      icon: CalendarClock,
      title: "Repeat visit reminder",
      description: "Prepare a reminder campaign for customers whose next visit is due.",
    },
    {
      kind: "review",
      icon: Star,
      title: "Review request",
      description: "Send a polite follow-up note after a completed visit.",
    },
    {
      kind: "referral",
      icon: Gift,
      title: "Referral card",
      description: "Prepare a campaign inviting happy customers to bring friends and family.",
    },
  ];
  return (
    <GrowthCard>
      <h2 className="text-lg font-bold">Quick Retention Actions</h2>
      <p className="mt-0.5 text-sm text-[#5C665F]">
        Send timely follow-ups and invite regulars back
      </p>
      <div className="mt-2 divide-y divide-[#E7E0D4]">
        {actions.map(({ kind, icon: Icon, title, description }) => (
          <button
            key={kind}
            type="button"
            onClick={() => onQuickAction(kind)}
            className="flex w-full items-center gap-3 py-3.5 text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54]"
          >
            <span className="grid size-11 shrink-0 place-items-center rounded-xl border border-[#E7E0D4] bg-[#FAF7F2] text-[#0F5C54]">
              <Icon className="size-5" aria-hidden="true" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block font-bold">{title}</span>
              <span className="mt-0.5 block text-sm leading-snug text-[#5C665F]">
                {description}
              </span>
            </span>
            <ChevronRight className="size-5 shrink-0 text-[#5C665F]" aria-hidden="true" />
          </button>
        ))}
      </div>
      <p className="text-sm text-[#5C665F]">
        Each action opens a campaign you review first. Nothing sends without consent and a connected
        provider.
      </p>
    </GrowthCard>
  );
}

export function RetentionSection({
  workspaceId,
  workspaceName,
  onQuickAction,
}: {
  workspaceId: string | null;
  workspaceName: string;
  onQuickAction: (kind: RetentionQuickAction) => void;
}) {
  const [segment, setSegment] = useState<RetentionSegment | "all">("all");
  const [customers, setCustomers] = useState<RetentionCustomer[] | null>(null);
  const [counts, setCounts] = useState<{
    all: number;
    inactive: number;
    repeat: number;
    recent: number;
  } | null>(null);
  const [total, setTotal] = useState(0);
  const [truncated, setTruncated] = useState(false);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [topRepeat, setTopRepeat] = useState<RetentionCustomer | null>(null);
  const [repeatLoading, setRepeatLoading] = useState(true);

  // Stamp card: the most frequent repeat customer, from real records.
  useEffect(() => {
    if (!workspaceId) return;
    let cancelled = false;
    listRetentionCustomers(workspaceId, "repeat", 1)
      .then((result) => {
        if (cancelled) return;
        setTopRepeat(result.customers[0] ?? null);
        setCounts((current) => current ?? result.counts);
      })
      .catch(() => {
        if (!cancelled) setTopRepeat(null);
      })
      .finally(() => {
        if (!cancelled) setRepeatLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [workspaceId, reloadKey]);

  const listKey = `${workspaceId ?? ""}:${segment}:${reloadKey}`;
  const [listKeySeen, setListKeySeen] = useState(listKey);
  if (listKeySeen !== listKey) {
    setListKeySeen(listKey);
    setCustomers(null);
    setError("");
    setRepeatLoading(true);
  }

  useEffect(() => {
    if (!workspaceId) return;
    let cancelled = false;
    listRetentionCustomers(workspaceId, segment === "all" ? undefined : segment)
      .then((result) => {
        if (cancelled) return;
        setCustomers(Array.isArray(result.customers) ? result.customers : []);
        setCounts(result.counts);
        setTotal(result.total);
        setTruncated(result.truncated);
      })
      .catch((err) => {
        if (!cancelled) setError(messageOf(err, "Couldn't load your customers."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspaceId, segment, reloadKey]);

  return (
    <>
      <div className="grid gap-4 lg:grid-cols-2">
        <StampCard
          workspaceName={workspaceName}
          customer={topRepeat}
          loading={workspaceId ? repeatLoading : false}
        />
        <QuickActions onQuickAction={onQuickAction} />
      </div>

      <GrowthCard>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 className="text-lg font-bold">Customers to bring back</h2>
            <p className="mt-0.5 text-sm text-[#5C665F]">
              From your leads, conversations and booking requests. Suggested next steps only —
              nobody is messaged from this list.
            </p>
          </div>
          {counts && (
            <span className="rounded-full bg-[#E3F0EC] px-2.5 py-1 text-xs font-semibold text-[#0F5C54]">
              {counts.all} {counts.all === 1 ? "customer" : "customers"}
            </span>
          )}
        </div>

        <div
          className="mt-4 grid max-w-md grid-cols-8 gap-1.5 sm:gap-2"
          role="tablist"
          aria-label="Customer groups"
        >
          {SEGMENT_TABS.map((tab) => {
            const active = segment === tab.key;
            const count = counts ? counts[tab.key] : null;
            return (
              <button
                key={tab.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setSegment(tab.key)}
                className={`inline-flex min-h-10 items-center gap-1.5 rounded-full border px-3.5 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54] ${
                  active
                    ? "border-[#0F5C54] bg-[#0F5C54] text-white"
                    : "border-[#E7E0D4] bg-white text-[#1C2420] hover:bg-[#FAF7F2]"
                }`}
              >
                {tab.label}
                {count !== null && <span aria-label={`${count} customers`}>({count})</span>}
              </button>
            );
          })}
        </div>

        {truncated && (
          <div className="mt-4">
            <Notice kind="info">
              You have a lot of records, so older customers may be missing from this list and its
              counts.
            </Notice>
          </div>
        )}
        {error && (
          <div className="mt-4">
            <ErrorNotice
              message={error}
              onRetry={workspaceId ? () => setReloadKey((k) => k + 1) : undefined}
            />
          </div>
        )}

        <div className="mt-2">
          {customers === null && !error && workspaceId ? (
            <ListSkeleton rows={3} label="Loading customers…" />
          ) : customers && customers.length === 0 ? (
            <div className="mt-3">
              <EmptyState title="No customers here yet.">
                {segment === "inactive"
                  ? "Nobody has gone quiet for 60 days or more. Customers who stop coming back will appear here."
                  : segment === "repeat"
                    ? "No repeat customers yet. Customers with two or more visits will appear here."
                    : "Customers from your leads, conversations and booking requests will appear here."}
              </EmptyState>
            </div>
          ) : customers ? (
            <>
              <ul className="divide-y divide-[#E7E0D4]" aria-label="Retention customers">
                {customers.map((customer) => (
                  <li key={customer.customer_key} className="py-3.5">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate font-bold">{customerLabel(customer)}</p>
                        <p className="truncate text-sm text-[#5C665F]">
                          {[customer.email, customer.phone].filter(Boolean).join(" · ") ||
                            "No contact details recorded"}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {customer.do_not_contact && (
                          <GrowthChip kind="attention">Do not contact</GrowthChip>
                        )}
                        {customer.segments.map((name) => (
                          <GrowthChip key={name} kind={name === "inactive" ? "soon" : "new"}>
                            {SEGMENT_LABELS[name] ?? name}
                          </GrowthChip>
                        ))}
                      </div>
                    </div>
                    <p className="mt-1.5 text-sm text-[#5C665F]">
                      {lastActivityLabel(customer.days_since_last_activity)} ·{" "}
                      {customer.visit_count} {customer.visit_count === 1 ? "visit" : "visits"}
                      {customer.last_service_name
                        ? ` · Last service: ${customer.last_service_name}`
                        : ""}
                      {customer.open_booking_request_count > 0
                        ? ` · ${customer.open_booking_request_count} open booking ${
                            customer.open_booking_request_count === 1 ? "request" : "requests"
                          }`
                        : ""}
                    </p>
                    <p className="mt-1 text-sm font-medium text-[#0B4741]">
                      Next step: {customer.next_action_text}
                    </p>
                  </li>
                ))}
              </ul>
              {total > customers.length && (
                <p className="pt-2 text-sm text-[#5C665F]">
                  Showing {customers.length} of {total} customers in this group.
                </p>
              )}
            </>
          ) : null}
        </div>
      </GrowthCard>
    </>
  );
}
