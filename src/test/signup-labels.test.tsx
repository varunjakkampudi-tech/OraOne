import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { EmailCodeForm } from "@/components/oraone/email-code";

vi.mock("@tanstack/react-router", () => ({ useNavigate: () => vi.fn() }));
vi.mock("@/components/oraone/use-turnstile", () => ({
  useTurnstile: () => ({ element: null, token: () => undefined }),
}));
vi.mock("@/lib/api/auth", () => ({
  getIdentity: vi.fn(),
  getLegalVersions: vi.fn().mockResolvedValue({ approved: true }),
  requestEmailCode: vi.fn(),
  verifyEmailCode: vi.fn(),
}));

describe("sign-up form accessible labels", () => {
  it("every field is reachable by its visible label, not placeholder alone", async () => {
    render(<EmailCodeForm mode="sign-up" />);
    await waitFor(() => expect(screen.getByLabelText("Your name")).toBeEnabled());
    const name = screen.getByLabelText("Your name");
    const email = screen.getByLabelText("Email address");
    expect(name).toHaveAttribute("autocomplete", "name");
    expect(email).toHaveAttribute("type", "email");
    expect(email).toHaveAttribute("autocomplete", "email");
    // Consent checkboxes carry their full visible text as the label.
    expect(screen.getByLabelText(/I agree to the Terms of Service \(required\)/)).toBeRequired();
    expect(screen.getByLabelText(/I have read the Privacy Policy \(required\)/)).toBeRequired();
    expect(
      screen.getByLabelText(/Send me product news and offers \(optional\)/),
    ).not.toBeRequired();
    // Labels actually drive the fields.
    fireEvent.change(email, { target: { value: "owner@example.com" } });
    expect(email).toHaveValue("owner@example.com");
  });

  it("sign-in shows only the email field, labelled", () => {
    render(<EmailCodeForm mode="sign-in" />);
    expect(screen.getByLabelText("Email address")).toBeInTheDocument();
    expect(screen.queryByLabelText("Your name")).not.toBeInTheDocument();
  });
});
