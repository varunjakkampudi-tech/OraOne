import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MoreTemplate } from "@/components/site/templates-more";
import { sitePage } from "@/content/site";
import { getCaptchaConfig } from "@/lib/api/auth";
import { subscribeNewsletter } from "@/lib/api/contact";
import { ApiError } from "@/lib/api/client";

vi.mock("@tanstack/react-router", async () => {
  const { createElement } = await import("react");
  return {
    Link: ({ children, to }: { children?: ReactNode; to?: string }) =>
      createElement("a", { href: typeof to === "string" ? to : "#" }, children),
    useNavigate: () => vi.fn(),
  };
});

vi.mock("@/lib/api/auth", () => ({ getCaptchaConfig: vi.fn() }));
vi.mock("@/lib/api/contact", () => ({
  submitContact: vi.fn(),
  subscribeNewsletter: vi.fn(),
}));

const configMock = vi.mocked(getCaptchaConfig);
const subscribeMock = vi.mocked(subscribeNewsletter);

function renderPricing() {
  const page = sitePage("/pricing");
  if (page.kind !== "pricing") throw new Error("pricing page must be a pricing page");
  render(<MoreTemplate page={page} />);
  fireEvent.change(screen.getByLabelText(/Work email/), {
    target: { value: "owner@example.com" },
  });
}

afterEach(() => {
  vi.clearAllMocks();
  delete window.turnstile;
});

describe("pricing notify band", () => {
  it("captures the address through the newsletter double opt-in, not mailto", async () => {
    configMock.mockResolvedValue({ enabled: false, site_key: null });
    subscribeMock.mockResolvedValue({
      status: "pending_confirmation",
      message: "Confirmation email on its way.",
    });
    renderPricing();
    fireEvent.click(screen.getByRole("button", { name: /Notify me/ }));
    await waitFor(() => expect(subscribeMock).toHaveBeenCalledWith({ email: "owner@example.com" }));
    const status = await screen.findByRole("status");
    // Double opt-in honesty: pending confirmation, never "subscribed".
    expect(status).toHaveTextContent(/confirmation email is on its way/i);
    expect(status).toHaveTextContent(/within 48 hours/i);
    expect(status).not.toHaveTextContent(/you are subscribed|you're subscribed/i);
  });

  it("passes the Turnstile token when captcha is enabled", async () => {
    configMock.mockResolvedValue({ enabled: true, site_key: "site-key-1" });
    window.turnstile = {
      render: vi.fn((_el: HTMLElement, options: { callback: (token: string) => void }) => {
        options.callback("tok-pricing");
        return "widget-1";
      }),
      remove: vi.fn(),
      reset: vi.fn(),
    };
    subscribeMock.mockResolvedValue({ status: "pending_confirmation", message: "Pending." });
    renderPricing();
    await waitFor(() => expect(window.turnstile?.render).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /Notify me/ }));
    await waitFor(() =>
      expect(subscribeMock).toHaveBeenCalledWith(
        expect.objectContaining({ email: "owner@example.com", turnstile_token: "tok-pricing" }),
      ),
    );
  });

  it("shows an honest error with the direct email fallback when capture fails", async () => {
    configMock.mockResolvedValue({ enabled: false, site_key: null });
    subscribeMock.mockRejectedValue(
      new ApiError(503, "We could not send the confirmation email. Please try again later."),
    );
    renderPricing();
    fireEvent.click(screen.getByRole("button", { name: /Notify me/ }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/could not send the confirmation email/i);
    expect(alert).toHaveTextContent(/founder@oraone\.in/);
    expect(screen.queryByText(/confirmation email is on its way/i)).not.toBeInTheDocument();
  });
});
