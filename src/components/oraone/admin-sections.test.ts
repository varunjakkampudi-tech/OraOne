import { describe, expect, it } from "vitest";
import { sections, tableDefinitions } from "./admin-sections";

describe("admin sections", () => {
  it("has unique paths under /admin", () => {
    const paths = sections.map((s) => s.path);
    expect(new Set(paths).size).toBe(paths.length);
    expect(paths.every((p) => p.startsWith("/admin"))).toBe(true);
  });
  it("defines tables with columns", () => {
    for (const def of Object.values(tableDefinitions)) {
      expect(def.columns.length).toBeGreaterThan(0);
    }
  });
});
