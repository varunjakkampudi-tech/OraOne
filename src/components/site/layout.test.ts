import { describe, expect, it } from "vitest";
import { solutionImage, solutionPhoto } from "./images";
import { showEyebrow } from "./layout";

describe("eyebrow visibility", () => {
  it("hides a missing or blank eyebrow", () => {
    expect(showEyebrow(undefined, "Features")).toBe(false);
    expect(showEyebrow("", "Features")).toBe(false);
    expect(showEyebrow("   ", "Features")).toBe(false);
  });

  it("hides an eyebrow that only repeats the headline", () => {
    expect(showEyebrow("Features", "Features")).toBe(false);
    expect(showEyebrow("features", "FEATURES")).toBe(false);
    expect(showEyebrow("  Pricing  ", "Pricing plans for small teams")).toBe(false);
    expect(showEyebrow("OraOne", "OraOne | AI front desk")).toBe(false);
  });

  it("shows an eyebrow that adds information the headline does not repeat", () => {
    expect(showEyebrow("For clinics", "Never miss a patient enquiry")).toBe(true);
    // A shared prefix inside a longer word is not a repeat.
    expect(showEyebrow("Price", "Priceless support, honest plans")).toBe(true);
    expect(showEyebrow("Features", "Feature-rich inbox")).toBe(true);
  });
});

describe("solution photos", () => {
  it("returns the image path for each known solution page", () => {
    for (const path of [
      "/solutions/customer-support",
      "/solutions/lead-generation",
      "/solutions/sales",
      "/solutions/small-business",
    ]) {
      expect(solutionImage(path)).toBe(solutionPhoto(path)?.src);
      expect(solutionImage(path)).toMatch(/^\/media\/photos\/.+\.webp$/);
    }
  });

  it("returns nothing for an unknown page instead of a mismatched picture", () => {
    expect(solutionImage("/solutions/unknown")).toBeUndefined();
    expect(solutionImage("")).toBeUndefined();
    expect(solutionImage("/solutions/customer-support/")).toBeUndefined();
  });
});
