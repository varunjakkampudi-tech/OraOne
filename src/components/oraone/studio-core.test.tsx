import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ComingSoonChip, WeeklyBars } from "./studio-core";

describe("WeeklyBars", () => {
  it("renders Mon-Sun labels with real values and no invented heights when empty", () => {
    render(<WeeklyBars values={[0, 0, 0, 0, 0, 0, 0]} label="Enquiries by day" />);
    for (const day of ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]) {
      expect(screen.getAllByText(day).length).toBeGreaterThan(0);
    }
    expect(screen.getByText(/No enquiries counted this week yet/)).toBeTruthy();
  });

  it("shows the coming soon chip in full", () => {
    render(<ComingSoonChip />);
    expect(screen.getByText("Coming soon")).toBeTruthy();
  });
});
