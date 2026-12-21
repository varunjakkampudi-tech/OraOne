import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Public prose must read cleanly: complete sentences end with punctuation,
// and no doubled punctuation or stray space before punctuation slips in.
const proseFields = ["lead", "body", "text", "description", "intro", "summary", "note", "problem"];

function contentFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return contentFiles(full);
    return entry.name.endsWith(".ts") ? [full] : [];
  });
}

describe("public copy punctuation", () => {
  it("ends every prose field with terminal punctuation", () => {
    const offenders: string[] = [];
    for (const file of contentFiles(path.resolve(__dirname, "../content"))) {
      const source = readFileSync(file, "utf8");
      for (const match of source.matchAll(
        new RegExp(`\\b(${proseFields.join("|")}):\\s*"([^"]*)"`, "g"),
      )) {
        const value = match[2] ?? "";
        if (value && !/[.!?…:;”)]$/.test(value)) {
          offenders.push(`${path.basename(file)}: ${match[1]}: ${value}`);
        }
      }
    }
    expect(offenders).toEqual([]);
  });

  it("has no doubled punctuation or space before punctuation in public copy", () => {
    const offenders: string[] = [];
    for (const file of contentFiles(path.resolve(__dirname, "../content"))) {
      const source = readFileSync(file, "utf8");
      for (const match of source.matchAll(/"([^"\n]{12,})"/g)) {
        const value = match[1] ?? "";
        if (/\.\.(?!\.)|,,|;;|::|\s[.,!?;:]/.test(value)) {
          offenders.push(`${path.basename(file)}: ${value}`);
        }
      }
    }
    expect(offenders).toEqual([]);
  });

  it("keeps the docs preview caveat present and punctuated", () => {
    const docs = [
      "../../docs/README.md",
      "../../docs/DECISIONS.md",
      "../../docs/PRODUCT-PORTFOLIO.md",
      "../../CHANGELOG.md",
    ];
    for (const doc of docs) {
      const source = readFileSync(path.resolve(__dirname, doc), "utf8").replace(/\s+/g, " ");
      expect(source).toContain("static frontend preview is live at");
      expect(source).toContain("no production backend");
      const caveat = source.slice(source.indexOf("static frontend preview"));
      expect(caveat.slice(0, 320)).not.toMatch(/\.\.(?!\.)|,,|;;|\s[.,!?;:]/);
    }
  });
});
