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

  it("keeps the docs live-beta status present and punctuated", () => {
    const docs = [
      "../../docs/README.md",
      "../../docs/DECISIONS.md",
      "../../docs/PRODUCT-PORTFOLIO.md",
    ];
    for (const doc of docs) {
      const source = readFileSync(path.resolve(__dirname, doc), "utf8").replace(/\s+/g, " ");
      expect(source).toContain("free beta is live at");
      const caveat = source.slice(source.indexOf("free beta is live at"));
      expect(caveat.slice(0, 320)).not.toMatch(/\.\.(?!\.)|,,|;;|\s[.,!?;:]/);
    }
    // The changelog header states the current free-beta status instead of
    // the preview caveat; keep it present and cleanly punctuated.
    const changelog = readFileSync(path.resolve(__dirname, "../../CHANGELOG.md"), "utf8").replace(
      /\s+/g,
      " ",
    );
    expect(changelog).toContain("OraOne is in free beta. The free beta is live at");
    const header = changelog.slice(0, changelog.indexOf("## [Unreleased]"));
    expect(header).not.toMatch(/\.\.(?!\.)|,,|;;|\s[.,!?;:]/);
  });
});
