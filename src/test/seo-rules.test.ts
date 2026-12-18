import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { isIndexablePath, pageHead } from "@/lib/oraone";

describe("OraOne indexing boundaries", () => {
  it.each([
    "/app",
    "/app/customers",
    "/admin",
    "/admin/users",
    "/auth/sign-in",
    "/onboarding",
    "/reset-password",
  ])("excludes private preview %s", (path) => {
    expect(isIndexablePath(path)).toBe(false);
  });
  it.each(["/privacy", "/terms", "/cookies", "/acceptable-use", "/refund-policy"])(
    "excludes unapproved policy %s",
    (path) => {
      expect(isIndexablePath(path)).toBe(false);
    },
  );
  it.each(["/", "/platform", "/products/ai-chat", "/contact"])(
    "allows public destination %s",
    (path) => {
      expect(isIndexablePath(path)).toBe(true);
    },
  );
  it("canonical references the leaf page rather than the homepage", () => {
    expect(pageHead("Contact", "/contact").links).toEqual([
      { rel: "canonical", href: "https://oraone.in/contact" },
    ]);
  });
});

describe("sitemap completeness", () => {
  it("lists every indexable file route", () => {
    // Derive the public routes from the route files themselves, so a new page
    // cannot silently miss the sitemap (as /docs/integrations once did).
    const routePaths = readdirSync("src/routes")
      .filter((file) => file.endsWith(".tsx"))
      .flatMap((file) => {
        const source = readFileSync(`src/routes/${file}`, "utf8");
        const match = source.match(/createFileRoute\("([^"]+)"\)/);
        return match?.[1] ? [match[1].replace(/\/$/, "") || "/"] : [];
      });
    const indexable = [...new Set(routePaths)].filter(
      (path) => !path.includes("$") && isIndexablePath(path),
    );
    expect(indexable).toContain("/docs/integrations");
    const sitemap = readFileSync("public/sitemap.xml", "utf8");
    const listed = new Set(
      [...sitemap.matchAll(/<loc>https:\/\/oraone\.in([^<]*)<\/loc>/g)].map(
        (match) => match[1] || "/",
      ),
    );
    expect(indexable.filter((path) => !listed.has(path))).toEqual([]);
  });
});
