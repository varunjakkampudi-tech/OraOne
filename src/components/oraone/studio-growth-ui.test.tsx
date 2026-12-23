import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ComingSoonCard, GrowthChip, GrowthEmpty, GrowthSkeleton } from "./studio-growth-ui";

describe("studio growth UI", () => {
  it("labels roadmap channels as coming soon, never live", () => {
    render(
      <ComingSoonCard
        title="WhatsApp reminders"
        description="Send booking updates on WhatsApp once the channel launches."
      />,
    );
    expect(screen.getByText("Coming soon")).toBeTruthy();
    expect(screen.getByText(/Website AI chat and lead capture are live today/)).toBeTruthy();
    expect(screen.queryByText("Live today")).toBeNull();
  });

  it("renders live chip, empty state and skeleton with accessible labels", () => {
    render(
      <>
        <GrowthChip kind="live">Live today</GrowthChip>
        <GrowthEmpty title="No leads yet" description="Share your website chat link." />
        <GrowthSkeleton label="Loading analytics" rows={2} />
      </>,
    );
    expect(screen.getByText("Live today")).toBeTruthy();
    expect(screen.getByText("No leads yet")).toBeTruthy();
    expect(screen.getByRole("status", { name: "Loading analytics" })).toBeTruthy();
  });
});
