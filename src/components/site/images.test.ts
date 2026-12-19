import { describe, expect, it } from "vitest";
import { USE_CASES } from "@/content/site/home";
import { USE_CASE_PHOTOS, photoForUseCase } from "./images";

describe("home use-case photos", () => {
  it("has one industry-matched photo for every use case, with no repeats", () => {
    const industries = USE_CASES.map((item) => item.industry);
    expect(Object.keys(USE_CASE_PHOTOS).sort()).toEqual([...industries].sort());

    const srcs = industries.map((industry) => photoForUseCase(industry)?.src);
    expect(srcs).not.toContain(undefined);
    expect(new Set(srcs).size).toBe(industries.length);
  });

  it("gives every photo descriptive alt text", () => {
    for (const photo of Object.values(USE_CASE_PHOTOS)) {
      expect(photo.alt.length).toBeGreaterThan(20);
      expect(photo.src).toMatch(/^\/media\/photos\/.+\.webp$/);
    }
  });
});
