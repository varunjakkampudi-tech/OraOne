import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  downloadAdminInvoicesCsv,
  listAdminInvoices,
  type AdminInvoiceList,
} from "@/lib/api/admin-invoices";
import { AdminLiveInvoices } from "./admin-invoices";

vi.mock("@/lib/api/admin-invoices", () => ({
  listAdminInvoices: vi.fn(),
  downloadAdminInvoicesCsv: vi.fn(),
}));

const empty: AdminInvoiceList = {
  items: [],
  total: 0,
  limit: 50,
  offset: 0,
  totals: [],
  export_cap: 1000,
  note: "Free beta: billing is off and no invoice is issued to customers today.",
};

const listing: AdminInvoiceList = {
  items: [
    {
      id: "invoice-1",
      number: "INV-00001",
      organization_id: "org-1",
      organization_name: "Acme Clinics",
      amount_cents: 49900,
      currency: "inr",
      status: "paid",
      description: "Starter (monthly)",
      created_at: "2026-12-20T10:00:00Z",
      updated_at: "2026-12-20T10:00:00Z",
    },
  ],
  total: 1,
  limit: 50,
  offset: 0,
  totals: [{ currency: "inr", status: "paid", count: 1, amount_cents: 49900 }],
  export_cap: 1000,
  note: empty.note,
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(listAdminInvoices).mockResolvedValue(empty);
  vi.mocked(downloadAdminInvoicesCsv).mockResolvedValue({
    filename: "oraone-invoices.csv",
  });
});

describe("AdminLiveInvoices", () => {
  it("states the honest empty state while billing is off", async () => {
    render(<AdminLiveInvoices />);
    expect(await screen.findByText("Invoice records")).toBeInTheDocument();
    expect(
      await screen.findByText(/No invoices exist\. Billing is off in the free beta/),
    ).toBeInTheDocument();
    expect(screen.getByText(/No invoice records match\./)).toBeInTheDocument();
    expect(listAdminInvoices).toHaveBeenCalledWith({
      q: "",
      status: "",
      limit: 50,
      offset: 0,
    });
  });

  it("lists records with exact amounts and filtered totals", async () => {
    vi.mocked(listAdminInvoices).mockResolvedValue(listing);
    render(<AdminLiveInvoices />);
    expect(await screen.findByText("INV-00001")).toBeInTheDocument();
    expect(screen.getByText("Acme Clinics")).toBeInTheDocument();
    // Record row and totals row both show the exact amount.
    expect(screen.getAllByText("INR 499.00")).toHaveLength(2);
    expect(screen.getByText(/Showing 1–1 of 1 matching records\./)).toBeInTheDocument();
  });

  it("searches and filters by status through the server", async () => {
    render(<AdminLiveInvoices />);
    await screen.findByText("Invoice records");
    fireEvent.change(screen.getByLabelText(/Search/), { target: { value: "acme" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() =>
      expect(listAdminInvoices).toHaveBeenLastCalledWith({
        q: "acme",
        status: "",
        limit: 50,
        offset: 0,
      }),
    );
    fireEvent.change(screen.getByLabelText(/Status/), { target: { value: "void" } });
    await waitFor(() =>
      expect(listAdminInvoices).toHaveBeenLastCalledWith({
        q: "acme",
        status: "void",
        limit: 50,
        offset: 0,
      }),
    );
  });

  it("downloads the CSV export for the applied filters and reports it", async () => {
    render(<AdminLiveInvoices />);
    await screen.findByText("Invoice records");
    fireEvent.click(screen.getByRole("button", { name: "Download CSV" }));
    await waitFor(() =>
      expect(downloadAdminInvoicesCsv).toHaveBeenCalledWith({ q: "", status: "" }),
    );
    expect(await screen.findByText(/Downloaded oraone-invoices\.csv/)).toBeInTheDocument();
  });
});
