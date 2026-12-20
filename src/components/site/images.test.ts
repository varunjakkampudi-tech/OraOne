import { existsSync, readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { USE_CASES } from "@/content/site/home";
import { USE_CASE_PHOTOS, photoForUseCase, solutionPhoto } from "./images";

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

  it("gives every solution photo descriptive alt text", () => {
    for (const path of [
      "/solutions/customer-support",
      "/solutions/lead-generation",
      "/solutions/sales",
      "/solutions/small-business",
    ]) {
      const photo = solutionPhoto(path);
      expect(photo?.alt.length).toBeGreaterThan(20);
      expect(photo?.src).toMatch(/^\/media\/photos\/.+\.webp$/);
    }
  });

  it("ships no unreferenced public media", () => {
    // Every deployed photo must be referenced from images.ts, and the old
    // generated-image set must stay deleted (docs/operations/MEDIA-REVIEW.md).
    const source = readFileSync("src/components/site/images.ts", "utf8");
    for (const file of readdirSync("public/media/photos")) {
      expect(source).toContain(file);
    }
    expect(existsSync("public/media/generated")).toBe(false);
    expect(existsSync("scripts/generate-images.ts")).toBe(false);
  });
});
