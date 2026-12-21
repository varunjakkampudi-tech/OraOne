import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import PerformanceChart from "@/components/oraone/performance-chart";

describe("PerformanceChart accessibility", () => {
  it("exposes the trend as a data table for screen readers", () => {
    render(
      <PerformanceChart
        data={[
          { day: "Mon", conversations: 10, resolved: 7 },
          { day: "Tue", conversations: 14, resolved: 11 },
        ]}
      />,
    );
    expect(screen.getByText(/24 conversations, 18 resolved across 2 days/)).toBeTruthy();
    expect(screen.getByRole("table")).toBeTruthy();
    expect(screen.getByRole("rowheader", { name: "Tue" })).toBeTruthy();
    expect(screen.getByRole("cell", { name: "14" })).toBeTruthy();
  });
});
