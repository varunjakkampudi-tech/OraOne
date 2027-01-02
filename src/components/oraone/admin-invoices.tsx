import { useCallback, useRef, useState } from "react";
import {
  downloadAdminInvoicesCsv,
  getAdminInvoice,
  listAdminInvoices,
  type AdminInvoiceDetail,
  type AdminInvoiceStatus,
} from "@/lib/api/admin-invoices";
import { Panel, Table } from "./admin-live-shared";
import { adminErrorMessage, num, useLoad, when } from "./admin-live-helpers";

// Invoice records on the Billing page.
//
// Read-only: the panel lists invoice rows that already exist, newest
// first, with search, a status filter, paging, filtered totals and a
// capped CSV export, and opens one record at a time with its
// organization, linked subscription (as it stands now) and the
// organization's invoice totals. Free beta collects no payment and
// issues no invoice, so "no records" is the expected, honest state
// today — nothing here creates, charges, voids or sends an invoice,
// and no invoice document is generated. Amounts are shown from the
// exact stored minor units.

const PAGE_SIZE = 50;

const STATUS_LABELS: Record<AdminInvoiceStatus, string> = {
  paid: "Paid",
  open: "Open",
  void: "Void",
};

function amount(amountCents: number, currency: string): string {
  return `${currency.toUpperCase()} ${(amountCents / 100).toFixed(2)}`;
}

export function AdminLiveInvoices() {
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | AdminInvoiceStatus>("");
  const [offset, setOffset] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [detail, setDetail] = useState<AdminInvoiceDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  // Only the latest detail request may update the panel, so a slow
  // earlier response never replaces the record opened last.
  const detailRequest = useRef(0);

  const openDetail = async (invoiceId: string) => {
    const request = ++detailRequest.current;
    setDetail(null);
    setDetailError(null);
    setDetailLoading(true);
    try {
      const result = await getAdminInvoice(invoiceId);
      if (detailRequest.current === request) setDetail(result);
    } catch (error) {
      if (detailRequest.current === request) {
        setDetailError(
          adminErrorMessage(error, "This invoice record could not be loaded. Try again shortly."),
        );
      }
    } finally {
      if (detailRequest.current === request) setDetailLoading(false);
    }
  };

  const closeDetail = () => {
    detailRequest.current += 1;
    setDetail(null);
    setDetailError(null);
    setDetailLoading(false);
  };

  const load = useCallback(
    () =>
      listAdminInvoices({
        q: submittedQuery,
        status: statusFilter,
        limit: PAGE_SIZE,
        offset,
      }),
    [submittedQuery, statusFilter, offset],
  );
  const state = useLoad(load);

  const download = async () => {
    setDownloading(true);
    setNotice(null);
    try {
      const { filename } = await downloadAdminInvoicesCsv({
        q: submittedQuery,
        status: statusFilter,
      });
      setNotice(`Downloaded ${filename}. The export is recorded in the audit log.`);
    } catch (error) {
      setNotice(adminErrorMessage(error, "The export could not be completed. Try again shortly."));
    } finally {
      setDownloading(false);
    }
  };

  return (
    <Panel
      title="Invoice records"
      summary="Invoice rows that already exist, newest first. Billing is off in the free beta and no invoice is issued today, so no records is the expected state. This view only reads records; it creates, charges, voids and sends nothing."
      state={state}
    >
      {(d) => (
        <>
          <form
            className="admin-filter"
            onSubmit={(e) => {
              e.preventDefault();
              setOffset(0);
              setSubmittedQuery(query.trim());
            }}
          >
            <label>
              Search{" "}
              <input
                type="search"
                value={query}
                maxLength={200}
                placeholder="Number, organization or description"
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <label>
              Status{" "}
              <select
                value={statusFilter}
                onChange={(e) => {
                  setOffset(0);
                  setStatusFilter(e.target.value as "" | AdminInvoiceStatus);
                }}
              >
                <option value="">All statuses</option>
                {(Object.keys(STATUS_LABELS) as AdminInvoiceStatus[]).map((status) => (
                  <option key={status} value={status}>
                    {STATUS_LABELS[status]}
                  </option>
                ))}
              </select>
            </label>
            <button type="submit">Search</button>
            <button type="button" onClick={download} disabled={downloading}>
              {downloading ? "Preparing export…" : "Download CSV"}
            </button>
          </form>
          {notice && (
            <p role="status" className="text-sm">
              {notice}
            </p>
          )}
          <p className="text-sm text-muted-foreground">
            {d.total === 0
              ? "No invoice records match."
              : `Showing ${num(offset + 1)}–${num(offset + d.items.length)} of ${num(d.total)} matching records.`}{" "}
            The CSV export carries at most {num(d.export_cap)} records, newest first.
          </p>
          <Table
            columns={[
              "Number",
              "Organization",
              "Status",
              "Amount",
              "Description",
              "Recorded",
              "Detail",
            ]}
            emptyText="No invoices exist. Billing is off in the free beta, so none are issued."
            rows={d.items.map((invoice) => ({
              id: invoice.id,
              cells: [
                invoice.number,
                invoice.organization_name ?? "Unknown organization",
                STATUS_LABELS[invoice.status] ?? invoice.status,
                amount(invoice.amount_cents, invoice.currency),
                invoice.description ?? "—",
                when(invoice.created_at),
                <button
                  key="view"
                  type="button"
                  onClick={() => void openDetail(invoice.id)}
                  aria-label={`View invoice ${invoice.number}`}
                >
                  View
                </button>,
              ],
            }))}
          />
          {detailLoading && (
            <p role="status" className="text-sm">
              Loading invoice record…
            </p>
          )}
          {detailError && (
            <p role="alert" className="text-sm">
              {detailError}{" "}
              <button type="button" onClick={closeDetail}>
                Dismiss
              </button>
            </p>
          )}
          {detail && <InvoiceDetail detail={detail} onClose={closeDetail} />}
          {d.totals.length > 0 && (
            <Table
              columns={["Currency", "Status", "Invoices", "Total"]}
              emptyText="No totals for the current filter."
              rows={d.totals.map((total) => ({
                id: `${total.currency}-${total.status}`,
                cells: [
                  total.currency.toUpperCase(),
                  STATUS_LABELS[total.status as AdminInvoiceStatus] ?? total.status,
                  num(total.count),
                  amount(total.amount_cents, total.currency),
                ],
              }))}
            />
          )}
          {(offset > 0 || offset + d.items.length < d.total) && (
            <p className="text-sm">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                Previous page
              </button>{" "}
              <button
                type="button"
                disabled={offset + d.items.length >= d.total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next page
              </button>
            </p>
          )}
          <p className="text-sm text-muted-foreground">{d.note}</p>
        </>
      )}
    </Panel>
  );
}

function InvoiceDetail({ detail, onClose }: { detail: AdminInvoiceDetail; onClose: () => void }) {
  const subscription = detail.subscription;
  return (
    <section aria-label={`Invoice ${detail.number} detail`}>
      <h3>
        Invoice {detail.number}{" "}
        <button type="button" onClick={onClose}>
          Close
        </button>
      </h3>
      <Table
        columns={["Field", "Value"]}
        emptyText="No fields recorded."
        rows={[
          { id: "status", cells: ["Status", STATUS_LABELS[detail.status] ?? detail.status] },
          {
            id: "amount",
            cells: ["Amount", amount(detail.amount_cents, detail.currency)],
          },
          { id: "description", cells: ["Description", detail.description ?? "—"] },
          {
            id: "organization",
            cells: [
              "Organization",
              `${detail.organization_name ?? "Unknown organization"} (${detail.organization_slug})`,
            ],
          },
          {
            id: "organization-plan",
            cells: [
              "Organization plan",
              detail.organization_deleted
                ? `${detail.organization_plan} — organization deleted`
                : detail.organization_plan,
            ],
          },
          { id: "recorded", cells: ["Recorded", when(detail.created_at)] },
          { id: "updated", cells: ["Last updated", when(detail.updated_at)] },
          { id: "invoice-id", cells: ["Invoice record ID", detail.id] },
        ]}
      />
      <h4>Linked subscription (current state)</h4>
      {subscription ? (
        <Table
          columns={["Field", "Value"]}
          emptyText="No subscription fields recorded."
          rows={[
            {
              id: "plan",
              cells: ["Plan", `${subscription.plan_name} (${subscription.plan_code})`],
            },
            { id: "sub-status", cells: ["Status", subscription.status] },
            { id: "cycle", cells: ["Billing cycle", subscription.billing_cycle] },
            {
              id: "period",
              cells: [
                "Current period",
                `${when(subscription.current_period_start)} – ${when(subscription.current_period_end)}`,
              ],
            },
            {
              id: "cancel",
              cells: ["Cancels at period end", subscription.cancel_at_period_end ? "Yes" : "No"],
            },
          ]}
        />
      ) : (
        <p className="text-sm text-muted-foreground">
          {detail.subscription_linked
            ? "This record names a subscription that no longer exists, so its current state cannot be shown."
            : "This record is not linked to a subscription."}
        </p>
      )}
      <p className="text-sm text-muted-foreground">
        The subscription above is shown as it stands now, not as it stood when this invoice was
        recorded. Provider identifiers and hosted invoice links are never shown in the console.
      </p>
      <h4>All invoice records for this organization</h4>
      <Table
        columns={["Currency", "Status", "Invoices", "Total"]}
        emptyText="No invoice records for this organization."
        rows={detail.organization_invoice_totals.map((total) => ({
          id: `${total.currency}-${total.status}`,
          cells: [
            total.currency.toUpperCase(),
            STATUS_LABELS[total.status as AdminInvoiceStatus] ?? total.status,
            num(total.count),
            amount(total.amount_cents, total.currency),
          ],
        }))}
      />
    </section>
  );
}
