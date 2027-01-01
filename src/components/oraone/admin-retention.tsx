import { getAdminRetentionStatus } from "@/lib/api/admin-retention";
import { Panel, Table } from "./admin-live-shared";
import { num, useLoad, when } from "./admin-live-helpers";

// Retention status for operational records, on the Legal & Privacy page.
//
// Read-only: the worker deletes operational records past their window
// once a day, and this panel counts with the same target definitions
// that pass deletes by. Customer and business data is never pruned by
// that pass and is not counted; pending or processing webhook outbox
// rows are undelivered work and are never pruned. "Awaiting prune"
// means past the window now — a small backlog between daily passes is
// normal, while an oldest record well past its window means the pass
// is not running. Only successful passes record themselves (atomically
// with their deletes), so no recorded pass yet — or an ageing latest
// pass — is stated plainly, never guessed as a success.

export function AdminLiveRetention() {
  const state = useLoad(getAdminRetentionStatus);
  return (
    <Panel
      title="Operational record retention"
      summary="How long operational records are kept and how many are past their window awaiting the next daily prune pass. Operational records only — customer and business data is never pruned by this pass. This view deletes nothing."
      state={state}
    >
      {(d) => (
        <>
          <div className="admin-metrics">
            <article>
              <div>
                <span>Records awaiting prune</span>
              </div>
              <strong>{num(d.total_eligible_records)}</strong>
              <p>
                {d.total_eligible_records === 0
                  ? "Nothing is past its retention window"
                  : `Across ${num(d.targets_awaiting_prune)} of ${num(d.targets.length)} record sets; deleted on the next daily pass`}
              </p>
            </article>
            <article>
              <div>
                <span>Prune pass</span>
              </div>
              <strong>Every {num(d.prune_interval_hours)} hours</strong>
              <p>
                {d.last_prune
                  ? `Last recorded pass finished ${when(d.last_prune.finished_at)}, removed ${num(d.last_prune.total_removed)} records`
                  : "Run by the background worker; no prune pass has been recorded yet"}
              </p>
            </article>
          </div>
          <Table
            columns={["Record set", "Kept for", "Records", "Past window", "Oldest record", "State"]}
            emptyText="No retention targets are configured."
            rows={d.targets.map((t) => ({
              id: t.key,
              cells: [
                t.label,
                `${num(t.window_days)} days`,
                num(t.total_records),
                num(t.eligible_records),
                t.oldest_record_at ? when(t.oldest_record_at) : "None recorded",
                t.state === "awaiting_prune" ? "Awaiting prune" : "Within window",
              ],
            }))}
          />
          <ul className="text-sm text-muted-foreground">
            {d.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
          <p className="text-sm text-muted-foreground">Generated {when(d.generated_at)}.</p>
        </>
      )}
    </Panel>
  );
}
