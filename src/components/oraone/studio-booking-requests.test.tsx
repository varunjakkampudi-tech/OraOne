import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/client";
import {
  listBookingRequests,
  updateBookingRequest,
  type BookingRequest,
} from "@/lib/api/booking-requests";
import { BookingRequestsPage } from "./studio-booking-requests";

vi.mock("./studio", async () => {
  const { createElement, Fragment } = await import("react");
  return {
    StudioFrame: ({ children }: { children?: ReactNode }) =>
      createElement(Fragment, null, children),
  };
});

vi.mock("@/lib/studio-workspace", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/studio-workspace")>();
  return {
    ...actual,
    useStudioWorkspace: () => ({
      id: "ws-1",
      name: "Workspace One",
      workspaces: [{ id: "ws-1", name: "Workspace One" }],
      error: "",
      loaded: true,
    }),
  };
});

vi.mock("@/lib/api/booking-requests", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/booking-requests")>();
  return {
    ...actual,
    listBookingRequests: vi.fn(),
    updateBookingRequest: vi.fn(),
  };
});

const requested: BookingRequest = {
  id: "booking-1",
  organization_id: "org-1",
  project_id: "ws-1",
  widget_id: null,
  conversation_id: null,
  lead_id: null,
  service_name: "Haircut",
  preferred_at: "2026-12-26T04:30:00Z",
  preferred_text: "Saturday morning",
  scheduled_at: null,
  contact_name: "Asha",
  contact_email: "asha@example.test",
  contact_phone: "+91 90000 00000",
  notes: "Please keep it short.",
  status: "requested",
  owner_note: null,
  status_changed_at: null,
  status_changed_by: null,
  source: "widget",
  created_at: "2026-12-24T10:00:00Z",
  updated_at: "2026-12-24T10:00:00Z",
};

const confirmed: BookingRequest = {
  ...requested,
  id: "booking-2",
  service_name: "Beard trim",
  contact_name: "Ravi",
  status: "confirmed",
  scheduled_at: "2026-12-26T05:30:00Z",
};

describe("BookingRequestsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listBookingRequests).mockResolvedValue([requested, confirmed]);
  });

  it("shows waiting requests with visitor details and tab counts", async () => {
    render(<BookingRequestsPage />);

    expect(await screen.findByRole("heading", { name: "Haircut" })).toBeInTheDocument();
    expect(screen.getByText(/Asha/)).toBeInTheDocument();
    expect(screen.getByText(/Customer note: Please keep it short\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /\+91 90000 00000/ })).toHaveAttribute(
      "href",
      "tel:+919000000000",
    );
    expect(screen.getByRole("tab", { name: /Requested/ })).toHaveTextContent("1");
    expect(screen.getByRole("tab", { name: /Confirmed/ })).toHaveTextContent("1");
    // The confirmed booking is under its own tab, not the waiting list.
    expect(screen.queryByRole("heading", { name: "Beard trim" })).not.toBeInTheDocument();
  });

  it("confirms only after the confirm step, with the agreed time", async () => {
    vi.mocked(updateBookingRequest).mockResolvedValue({
      ...requested,
      status: "confirmed",
      scheduled_at: requested.preferred_at,
    });
    render(<BookingRequestsPage />);

    fireEvent.click(await screen.findByRole("button", { name: "Confirm booking" }));
    expect(updateBookingRequest).not.toHaveBeenCalled();
    expect(screen.getByRole("heading", { name: "Confirm this booking?" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Yes, confirm booking" }));

    await waitFor(() =>
      expect(updateBookingRequest).toHaveBeenCalledWith(
        "ws-1",
        "booking-1",
        expect.objectContaining({
          status: "confirmed",
          scheduled_at: "2026-12-26T04:30:00.000Z",
        }),
      ),
    );
    expect(await screen.findByText(/Booking confirmed for Asha/)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Confirmed/ })).toHaveTextContent("2");
  });

  it("declines, cancels a confirmed booking, and reopens from the right tabs", async () => {
    vi.mocked(updateBookingRequest)
      .mockResolvedValueOnce({ ...requested, status: "declined" })
      .mockResolvedValueOnce({ ...confirmed, status: "cancelled" })
      .mockResolvedValueOnce({ ...confirmed, status: "requested", scheduled_at: null });
    render(<BookingRequestsPage />);

    fireEvent.click(await screen.findByRole("button", { name: "Decline" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, decline request" }));
    await waitFor(() =>
      expect(updateBookingRequest).toHaveBeenCalledWith(
        "ws-1",
        "booking-1",
        expect.objectContaining({ status: "declined" }),
      ),
    );

    fireEvent.click(screen.getByRole("tab", { name: /Confirmed/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Cancel booking" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, cancel booking" }));
    await waitFor(() =>
      expect(updateBookingRequest).toHaveBeenCalledWith(
        "ws-1",
        "booking-2",
        expect.objectContaining({ status: "cancelled" }),
      ),
    );

    fireEvent.click(screen.getByRole("tab", { name: /Cancelled/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Reopen request" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, reopen request" }));
    await waitFor(() =>
      expect(updateBookingRequest).toHaveBeenCalledWith(
        "ws-1",
        "booking-2",
        expect.objectContaining({ status: "requested" }),
      ),
    );
  });

  it("shows a 409 clash plainly and sends override only after the owner chooses it", async () => {
    vi.mocked(updateBookingRequest)
      .mockRejectedValueOnce(new ApiError(409, "Another confirmed booking already uses this time."))
      .mockResolvedValueOnce({ ...requested, status: "confirmed" });
    render(<BookingRequestsPage />);

    fireEvent.click(await screen.findByRole("button", { name: "Confirm booking" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, confirm booking" }));

    expect(
      await screen.findByText("Another confirmed booking already uses this time."),
    ).toBeInTheDocument();
    expect(updateBookingRequest).toHaveBeenCalledTimes(1);
    expect(vi.mocked(updateBookingRequest).mock.calls[0]?.[2]).not.toHaveProperty(
      "override_slot_conflict",
    );

    fireEvent.click(screen.getByRole("button", { name: "Confirm booking anyway" }));

    await waitFor(() => expect(updateBookingRequest).toHaveBeenCalledTimes(2));
    expect(vi.mocked(updateBookingRequest).mock.calls[1]?.[2]).toMatchObject({
      status: "confirmed",
      override_slot_conflict: true,
    });
    expect(await screen.findByText(/Booking confirmed for Asha/)).toBeInTheDocument();
  });

  it("keeps the request as it is when the owner backs out of a clash", async () => {
    vi.mocked(updateBookingRequest).mockRejectedValueOnce(
      new ApiError(409, "Another confirmed booking already uses this time."),
    );
    render(<BookingRequestsPage />);

    fireEvent.click(await screen.findByRole("button", { name: "Confirm booking" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, confirm booking" }));
    fireEvent.click(await screen.findByRole("button", { name: "Keep as is" }));

    expect(screen.queryByText(/already uses this time/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm booking" })).toBeInTheDocument();
    expect(updateBookingRequest).toHaveBeenCalledTimes(1);
  });

  it("shows a plain load error with retry instead of crashing on a bad answer", async () => {
    vi.mocked(listBookingRequests).mockRejectedValueOnce(
      new Error("Booking request response was incomplete."),
    );
    render(<BookingRequestsPage />);

    expect(await screen.findByText(/Couldn't load booking requests/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Haircut" })).toBeInTheDocument();
  });

  it("shows an honest empty state when nobody has asked yet", async () => {
    vi.mocked(listBookingRequests).mockResolvedValue([]);
    render(<BookingRequestsPage />);

    expect(await screen.findByText("No booking requests waiting")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Requested/ })).toHaveTextContent("0");
  });
});
