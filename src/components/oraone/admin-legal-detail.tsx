import { useCallback, useState } from "react";
import { getAdminLegalDocumentDetail, type AdminLegalDocument } from "@/lib/api/admin-legal";
import { Button } from "@/components/ui/button";
import { Panel, Table } from "./admin-live-shared";
import { num, useLoad, when } from "./admin-live-helpers";

// One signup document in detail, on the Legal & Privacy page.
//
// Read-only aggregates from the consent rows written at account
// creation: per-version granted/declined with each version's share of
// recorded accounts, a trailing 12-month trend of recorded answers by
// UTC calendar month (current month partial, older answers counted
// separately), and how many accounts with consent records have no
// record for the selected document. No account identities are shown,
// and accounts created before consent recording began are not counted.

function percent(value: number | null): string {
  return value === null ? "No recorded answers yet" : `${value}%`;
}

export function AdminLiveLegalDocumentDetail({ documents }: { documents: AdminLegalDocument[] }) {
  const [selected, setSelected] = useState(documents[0]?.document ?? "terms");
  const load = useCallback(() => getAdminLegalDocumentDetail(selected), [selected]);
  const state = useLoad(load);
  return (
    <Panel
      title="Document detail"
      summary="One signup document at a time: every recorded version with its share of recorded accounts, recorded answers by month, and record completeness. Aggregates only — no account identities."
      state={state}
    >
      {(d) => (
        <>
          <div role="group" aria-label="Signup document" className="mb-4 flex flex-wrap gap-2">
            {documents.map((doc) => (
              <Button
                key={doc.document}
                type="button"
                variant={selected === doc.document ? "default" : "outline"}
                aria-pressed={selected === doc.document}
                onClick={() => setSelected(doc.document)}
              >
                {doc.label}
              </Button>
            ))}
          </div>
          <div className="admin-metrics">
            <article>
              <div>
                <span>{d.label}</span>
              </div>
              <strong>{d.current_version || "Not set"}</strong>
              <p>
                {d.current_version_approved
                  ? "Current version is approved"
                  : "Current version is not approved"}{" "}
                · {d.required_at_signup ? "required at signup" : "optional at signup"}
              </p>
            </article>
            <article>
              <div>
                <span>Recorded accounts</span>
              </div>
              <strong>{num(d.recorded_accounts)}</strong>
              <p>
                {num(d.granted)} granted ({percent(d.granted_percent)}) · {num(d.declined)} declined
              </p>
            </article>
            <article>
              <div>
                <span>On current version</span>
              </div>
              <strong>{percent(d.on_current_version_percent)}</strong>
              <p>
                {num(d.on_current_version)} of {num(d.recorded_accounts)} recorded accounts ·{" "}
                {num(d.on_older_versions)} on older versions
              </p>
            </article>
            <article>
              <div>
                <span>Missing this record</span>
              </div>
              <strong>{num(d.accounts_with_records_missing_this_document)}</strong>
              <p>
                Of {num(d.accounts_with_any_consent_record)} accounts with consent records, this
                many have none for this document
              </p>
            </article>
          </div>
          <h3>Recorded versions</h3>
          <Table
            columns={[
              "Version",
              "State",
              "Granted",
              "Declined",
              "Share of recorded",
              "First recorded",
              "Last recorded",
            ]}
            emptyText="No answers have been recorded for this document yet."
            rows={d.versions.map((v) => ({
              id: v.version,
              cells: [
                v.is_current ? `${v.version} (current)` : v.version,
                v.version_approved ? "Approved" : "Not approved",
                num(v.granted),
                num(v.declined),
                v.share_of_recorded_percent === null ? "—" : `${v.share_of_recorded_percent}%`,
                when(v.first_recorded_at),
                when(v.last_recorded_at),
              ],
            }))}
          />
          <h3>Recorded answers by month</h3>
          <Table
            columns={["Month (UTC)", "Granted", "Declined", "Recorded accounts"]}
            emptyText="No answers have been recorded for this document yet."
            rows={d.monthly.map((m) => ({
              id: m.month,
              cells: [
                m.is_current_month ? `${m.month} (current month, partial)` : m.month,
                num(m.granted),
                num(m.declined),
                num(m.recorded_accounts),
              ],
            }))}
          />
          <ul className="text-sm text-muted-foreground">
            {d.recorded_before_window > 0 ? (
              <li>
                {num(d.recorded_before_window)} recorded answer
                {d.recorded_before_window === 1 ? " was" : "s were"} recorded before this{" "}
                {num(d.monthly_window_months)}-month window and{" "}
                {d.recorded_before_window === 1 ? "is" : "are"} not in the monthly figures above.
              </li>
            ) : null}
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
