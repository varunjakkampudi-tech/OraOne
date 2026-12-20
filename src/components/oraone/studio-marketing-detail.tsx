import { Button } from "@/components/ui/button";
import type { MarketingCampaignDetail, MarketingRecipient } from "@/lib/api/marketing";
import { when } from "@/lib/studio-helpers";
import {
  CHANNEL_LABELS,
  RECIPIENT_GROUPS,
  isEditable,
  statusLabel,
  type PendingAction,
} from "./studio-marketing-shared";
import { EmptyState, ErrorNotice, Loading } from "./studio-ui";

export function CampaignDetail({
  title,
  detail,
  detailError,
  onRetryDetail,
  pending,
  setPending,
  busy,
  onRunAction,
  actionError,
  actionNotice,
}: {
  title: string;
  detail: MarketingCampaignDetail | null;
  detailError: string;
  onRetryDetail: () => void;
  pending: PendingAction;
  setPending: (action: PendingAction) => void;
  busy: boolean;
  onRunAction: (action: "send" | "cancel") => void;
  actionError: string;
  actionNotice: string;
}) {
  return (
    <section aria-labelledby="campaign-detail-heading" className="grid gap-4">
      <h2 id="campaign-detail-heading" className="text-lg font-semibold">
        {title}
      </h2>

      {detailError && <ErrorNotice message={detailError} onRetry={onRetryDetail} />}
      {!detail && !detailError && <Loading label="Loading campaign…" />}

      {detail && (
        <>
          <dl
            className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4"
            aria-label="Campaign counts"
          >
            {(
              [
                ["Will receive", detail.queued_count],
                ["Sent", detail.sent_count],
                ["Not sent", detail.failed_count],
                ["Skipped", detail.skipped_count],
              ] as const
            ).map(([label, value]) => (
              <div key={label} className="rounded-lg border border-border bg-card p-3 shadow-sm">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="mt-1 text-lg font-semibold">{value}</dd>
              </div>
            ))}
          </dl>

          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span className="rounded-full bg-muted px-2.5 py-0.5">
              {CHANNEL_LABELS[detail.channel]} · {statusLabel(detail.status)}
            </span>
            {pending === null && isEditable(detail) && (
              <>
                <Button
                  size="sm"
                  disabled={busy || detail.queued_count === 0}
                  onClick={() => setPending("send")}
                >
                  Send campaign
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => setPending("cancel")}
                >
                  Cancel campaign
                </Button>
              </>
            )}
            {pending === "send" && (
              <div
                role="alertdialog"
                aria-label="Confirm send"
                className="flex flex-wrap items-center gap-2"
              >
                <span className="w-full text-muted-foreground sm:w-auto">
                  Send to {detail.queued_count} {detail.queued_count === 1 ? "person" : "people"} by{" "}
                  {CHANNEL_LABELS[detail.channel]}? Sent messages cannot be recalled.
                </span>
                <Button size="sm" disabled={busy} onClick={() => onRunAction("send")}>
                  {busy ? "Sending…" : "Confirm send"}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => setPending(null)}
                >
                  Keep as draft
                </Button>
              </div>
            )}
            {pending === "cancel" && (
              <div
                role="alertdialog"
                aria-label="Confirm cancel"
                className="flex flex-wrap items-center gap-2"
              >
                <span className="w-full text-muted-foreground sm:w-auto">
                  Cancel this campaign? No one else will be messaged.
                </span>
                <Button size="sm" disabled={busy} onClick={() => onRunAction("cancel")}>
                  {busy ? "Cancelling…" : "Confirm cancel"}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => setPending(null)}
                >
                  Keep campaign
                </Button>
              </div>
            )}
          </div>
          {actionError && <ErrorNotice message={actionError} />}
          {actionNotice && !actionError && (
            <p role="status" className="text-sm text-muted-foreground">
              {actionNotice}
            </p>
          )}

          <div>
            <h3 className="text-base font-semibold">Recipients</h3>
            <div className="mt-3 grid gap-5">
              {detail.recipients.length === 0 ? (
                <EmptyState title="No recipients.">This campaign has no leads attached.</EmptyState>
              ) : (
                RECIPIENT_GROUPS.map((group) => {
                  const rows = detail.recipients.filter((r) => r.status === group.status);
                  if (rows.length === 0) return null;
                  return <RecipientGroup key={group.status} heading={group.heading} rows={rows} />;
                })
              )}
            </div>
          </div>
        </>
      )}
    </section>
  );
}

function RecipientGroup({ heading, rows }: { heading: string; rows: MarketingRecipient[] }) {
  return (
    <section aria-label={heading}>
      <h4 className="text-sm font-medium">
        {heading} <span className="text-muted-foreground">({rows.length})</span>
      </h4>
      <ul className="mt-2 grid gap-2">
        {rows.map((recipient) => {
          const reason = recipient.failure_reason || recipient.skip_reason;
          return (
            <li
              key={recipient.id}
              className="grid gap-1 rounded-xl border border-border bg-card px-4 py-3 text-sm shadow-sm"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{recipient.lead_label}</span>
                {recipient.sent_at ? (
                  <time className="text-muted-foreground" dateTime={recipient.sent_at}>
                    {when(recipient.sent_at)}
                  </time>
                ) : null}
              </div>
              {reason && <p className="text-muted-foreground">Reason: {reason}</p>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
