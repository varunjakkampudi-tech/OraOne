// Invoice records for platform administrators, on the Billing page.
//
// Read-only views of invoice rows that already exist. Free beta
// collects no payment and issues no invoice, so an empty list is the
// expected state today; nothing here creates, charges, voids or sends
// an invoice. Amounts stay in exact minor units (amount_cents) with
// their currency; provider identifiers and hosted invoice URLs are
// never returned by the server.

import { apiDownload, apiRequest } from "./client";

export type AdminInvoiceStatus = "paid" | "open" | "void";

export type AdminInvoice = {
  id: string;
  number: string;
  organization_id: string;
  organization_name: string | null;
  amount_cents: number;
  currency: string;
  status: AdminInvoiceStatus;
  description: string | null;
  created_at: string | null;
  updated_at: string | null;
};

export type AdminInvoiceTotal = {
  currency: string;
  status: string;
  count: number;
  amount_cents: number;
};

export type AdminInvoiceList = {
  items: AdminInvoice[];
  total: number;
  limit: number;
  offset: number;
  totals: AdminInvoiceTotal[];
  export_cap: number;
  note: string;
};

export type AdminInvoiceFilters = {
  q?: string;
  status?: AdminInvoiceStatus | "";
};

/**
 * One invoice record with its organization and subscription link.
 * The subscription block is the linked subscription as it stands now,
 * not as it stood when the invoice was recorded. It is null when the
 * record names no subscription, or when the named subscription row no
 * longer exists (`subscription_linked` tells the two apart).
 */
export type AdminInvoiceDetail = AdminInvoice & {
  organization_slug: string;
  organization_plan: string;
  organization_deleted: boolean;
  subscription_linked: boolean;
  subscription: {
    id: string;
    plan_name: string;
    plan_code: string;
    status: string;
    billing_cycle: string;
    current_period_start: string | null;
    current_period_end: string | null;
    cancel_at_period_end: boolean;
  } | null;
  organization_invoice_totals: AdminInvoiceTotal[];
  note: string;
};

export function getAdminInvoice(invoiceId: string): Promise<AdminInvoiceDetail> {
  return apiRequest<AdminInvoiceDetail>(`/super-admin/invoices/${encodeURIComponent(invoiceId)}`);
}

function filterQuery(filters: AdminInvoiceFilters): URLSearchParams {
  const params = new URLSearchParams();
  const q = filters.q?.trim();
  if (q) params.set("q", q);
  if (filters.status) params.set("status", filters.status);
  return params;
}

export function listAdminInvoices(
  filters: AdminInvoiceFilters & { limit?: number; offset?: number } = {},
): Promise<AdminInvoiceList> {
  const params = filterQuery(filters);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  return apiRequest<AdminInvoiceList>(`/super-admin/invoices?${params.toString()}`);
}

/**
 * Downloads the CSV export for the same filters and hands it to the
 * browser as a save. The server caps the export and audit-logs it;
 * the object URL is released straight after the click.
 */
export async function downloadAdminInvoicesCsv(
  filters: AdminInvoiceFilters = {},
): Promise<{ filename: string }> {
  const params = filterQuery(filters);
  const query = params.toString();
  const { blob, filename } = await apiDownload(
    `/super-admin/invoices/export.csv${query ? `?${query}` : ""}`,
  );
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename ?? "oraone-invoices.csv";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
  return { filename: anchor.download };
}
