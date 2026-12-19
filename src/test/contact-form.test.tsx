import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MoreTemplate } from "@/components/site/templates-more";
import { sitePage } from "@/content/site";
import { getCaptchaConfig } from "@/lib/api/auth";
import { submitContact } from "@/lib/api/contact";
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
vi.mock("@/lib/api/contact", () => ({ submitContact: vi.fn() }));

const configMock = vi.mocked(getCaptchaConfig);
const submitMock = vi.mocked(submitContact);

function renderContact() {
  const page = sitePage("/contact");
  if (page.kind !== "form") throw new Error("contact page must be a form page");
  render(<MoreTemplate page={page} />);
  fireEvent.change(screen.getByLabelText(/Full name/), { target: { value: "Test Person" } });
  fireEvent.change(screen.getByLabelText(/Work email/), {
    target: { value: "person@example.com" },
  });
  fireEvent.change(screen.getByLabelText(/Your message/), {
    target: { value: "Please give my business beta access." },
  });
}

afterEach(() => {
  vi.clearAllMocks();
  delete window.turnstile;
});

describe("contact form", () => {
  it("submits to the contact endpoint without a token when captcha is disabled", async () => {
    configMock.mockResolvedValue({ enabled: false, site_key: null });
    submitMock.mockResolvedValue({ message: "Thanks! We'll be in touch shortly.", id: "c1" });
    renderContact();
    fireEvent.click(screen.getByRole("button", { name: /Send message/ }));
    await waitFor(() =>
      expect(submitMock).toHaveBeenCalledWith({
        name: "Test Person",
        email: "person@example.com",
        message: "Please give my business beta access.",
        type: "contact",
      }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(/Message received/i);
  });

  it("passes the Turnstile token when captcha is enabled", async () => {
    configMock.mockResolvedValue({ enabled: true, site_key: "site-key-1" });
    window.turnstile = {
      render: vi.fn((_el: HTMLElement, options: { callback: (token: string) => void }) => {
        options.callback("tok-contact");
        return "widget-1";
      }),
      remove: vi.fn(),
      reset: vi.fn(),
    };
    submitMock.mockResolvedValue({ message: "Thanks!", id: "c2" });
    renderContact();
    await waitFor(() => expect(window.turnstile?.render).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /Send message/ }));
    await waitFor(() =>
      expect(submitMock).toHaveBeenCalledWith(
        expect.objectContaining({ type: "contact", turnstile_token: "tok-contact" }),
      ),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(/Message received/i);
  });

  it("shows an honest error with the direct email fallback when sending fails", async () => {
    configMock.mockResolvedValue({ enabled: false, site_key: null });
    submitMock.mockRejectedValue(new ApiError(503, "Contact submissions are unavailable."));
    renderContact();
    fireEvent.click(screen.getByRole("button", { name: /Send message/ }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/unavailable/i);
    expect(alert).toHaveTextContent(/founder@oraone\.in/);
    expect(screen.queryByText(/Message received/i)).not.toBeInTheDocument();
  });
});
