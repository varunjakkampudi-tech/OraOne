import { describe, expect, it } from "vitest";
import { citationLabel, citationsFromMetadata, normalizeCitations } from "./citations";

describe("normalizeCitations", () => {
  it("reads chat sources with the legacy document title key", () => {
    expect(
      normalizeCitations([
        {
          document: "Refund policy",
          title: "Refund policy",
          url: null,
          page: 3,
          section: "Returns",
          score: 0.9,
        },
        { title: "Help centre", url: "https://example.com/help", page: null },
      ]),
    ).toEqual([
      { title: "Refund policy", url: null, page: 3, section: "Returns", score: 0.9 },
      {
        title: "Help centre",
        url: "https://example.com/help",
        page: null,
        section: null,
        score: null,
      },
    ]);
  });

  it("drops unusable and duplicate entries instead of inventing sources", () => {
    expect(normalizeCitations(undefined)).toEqual([]);
    expect(normalizeCitations("nope")).toEqual([]);
    expect(normalizeCitations([null, 42, {}, { page: 2 }])).toEqual([]);
    expect(
      normalizeCitations([
        { title: "Guide", page: 1 },
        { title: "Guide", page: 1 },
      ]),
    ).toHaveLength(1);
  });
});

describe("citationsFromMetadata", () => {
  it("reads metadata.sources from a stored message", () => {
    expect(citationsFromMetadata({ sources: [{ document: "Guide", page: 2 }] })).toEqual([
      { title: "Guide", url: null, page: 2, section: null, score: null },
    ]);
    expect(citationsFromMetadata(undefined)).toEqual([]);
    expect(citationsFromMetadata({})).toEqual([]);
  });
});

describe("citationLabel", () => {
  it("joins title, page and section", () => {
    expect(
      citationLabel({ title: "Guide", url: null, page: 2, section: "Setup", score: null }),
    ).toBe("Guide · p. 2 · Setup");
  });
});
