import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  FeedbackBanner,
  MaintenanceState,
  NotFoundState,
  ServerErrorState,
  SUPPORT_EMAIL,
} from "./system-states";

// The router Link needs a router context; these tests check wording and
// actions, so render links as plain anchors.
vi.mock("@tanstack/react-router", () => ({
  Link: ({ to, children, ...rest }: { to: string; children: React.ReactNode }) => (
    <a href={to} {...rest}>
      {children}
    </a>
  ),
}));

describe("system states wording", () => {
  it("404 shows the confirmed support mailbox and a way home", () => {
    render(<NotFoundState />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: SUPPORT_EMAIL })).toHaveAttribute(
      "href",
      `mailto:${SUPPORT_EMAIL}`,
    );
    expect(SUPPORT_EMAIL).toBe("founder@oraone.in");
    expect(document.body.textContent).not.toContain("support@oraone.in");
  });

  it("server error never claims the team was notified or a workspace is unaffected", () => {
    render(<ServerErrorState onRetry={() => {}} />);
    expect(screen.getByRole("heading", { name: "Something went wrong" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/has been notified|continues to work/i);
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("maintenance shows no invented return time", () => {
    render(<MaintenanceState />);
    expect(screen.getByRole("heading", { name: "Quick maintenance" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\d{1,2}:\d{2}\s*(AM|PM)|expected return/i);
    expect(screen.getByRole("button", { name: "Check status" })).toBeInTheDocument();
  });

  it("feedback banner is announced and dismissible", () => {
    const onDismiss = vi.fn();
    render(
      <FeedbackBanner kind="success" onDismiss={onDismiss}>
        Saved.
      </FeedbackBanner>,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Saved.");
    screen.getByRole("button", { name: "Dismiss message" }).click();
    expect(onDismiss).toHaveBeenCalledOnce();
  });
});
