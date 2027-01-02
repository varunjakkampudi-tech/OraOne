import { existsSync, readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { USE_CASES } from "@/content/site/home";
import {
  LANDING_PHOTOS,
  USE_CASE_PHOTOS,
  photoForUseCase,
  photoSrcSet,
  solutionPhoto,
} from "./images";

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
      // 480w responsive variants are derived from their referenced source.
      const base = file.replace(/-480\.webp$/, ".webp");
      expect(source, file).toContain(base);
    }
    expect(existsSync("public/media/generated")).toBe(false);
    expect(existsSync("scripts/generate-images.ts")).toBe(false);
  });

  it("ships a real, smaller 480w variant for every photo", () => {
    for (const file of readdirSync("public/media/photos")) {
      if (file.endsWith("-480.webp")) continue;
      const variant = file.replace(/\.webp$/, "-480.webp");
      const small = readFileSync(`public/media/photos/${variant}`);
      const full = readFileSync(`public/media/photos/${file}`);
      expect(small.readUInt16LE(26) & 0x3fff, variant).toBe(480);
      expect(small.length, variant).toBeLessThan(full.length);
    }
    expect(photoSrcSet({ src: "/media/photos/cafe-counter.webp", width: 960 })).toBe(
      "/media/photos/cafe-counter-480.webp 480w, /media/photos/cafe-counter.webp 960w",
    );
    expect(photoSrcSet({ src: "/media/photos/cafe-counter.webp", width: 480 })).toBeUndefined();
  });

  it("declares the intrinsic dimensions of every photo file", () => {
    // Lossy WebP (VP8 ) stores 14-bit width/height at bytes 26/28. The
    // declared dimensions drive width/height attributes, so a mismatch
    // (880x680 and 960x696 files once declared 960x640) distorts the
    // reserved aspect ratio.
    const photos = [
      ...Object.values(USE_CASE_PHOTOS),
      ...Object.values(LANDING_PHOTOS),
      ...[
        "/solutions/customer-support",
        "/solutions/lead-generation",
        "/solutions/sales",
        "/solutions/small-business",
      ].map((path) => solutionPhoto(path)!),
    ];
    for (const photo of photos) {
      const file = readFileSync(`public${photo.src}`);
      expect(file.subarray(12, 16).toString("ascii"), photo.src).toBe("VP8 ");
      expect(file.readUInt16LE(26) & 0x3fff, photo.src).toBe(photo.width);
      expect(file.readUInt16LE(28) & 0x3fff, photo.src).toBe(photo.height);
    }
  });
});
