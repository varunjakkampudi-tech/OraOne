import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { isIndexablePath, PAGE_DESCRIPTIONS, pageHead } from "@/lib/oraone";
import { SITE_CONTENT_UPDATED, SITE_TAGLINE } from "@/lib/site";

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
    "includes published policy %s",
    (path) => {
      expect(isIndexablePath(path)).toBe(true);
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

  it("gives every sitemap page a unique, page-specific description", () => {
    const sitemap = readFileSync("public/sitemap.xml", "utf8");
    const listed = [...sitemap.matchAll(/<loc>https:\/\/oraone\.in([^<]*)<\/loc>/g)].map(
      (match) => match[1] || "/",
    );
    const descriptions = listed.map((path) => PAGE_DESCRIPTIONS[path]);
    expect(descriptions.filter((d) => !d)).toEqual([]);
    expect(new Set(descriptions).size).toBe(listed.length);
    for (const description of descriptions) {
      expect(description).not.toContain("workspace preview");
      expect(description).not.toContain("sample experience");
    }
  });

  it("never describes a public page as a workspace preview", () => {
    for (const path of ["/integrations", "/security", "/products", "/docs/integrations"]) {
      const head = pageHead("Anything", path);
      const description = head.meta.find((m) => "name" in m && m.name === "description");
      expect(description && "content" in description ? description.content : "").toBe(
        PAGE_DESCRIPTIONS[path],
      );
    }
  });
});

describe("wedge and discovery files", () => {
  it("positions OraOne as the AI front desk for Indian small businesses", () => {
    expect(SITE_TAGLINE).toContain("AI front desk for Indian small businesses");
    expect(PAGE_DESCRIPTIONS["/"]).toContain("Indian small businesses");
    expect(PAGE_DESCRIPTIONS["/solutions/small-business"]).toContain("Indian small businesses");
  });

  it("keeps llms.txt aligned with open sign-up and the honest roadmap", () => {
    const llms = readFileSync("public/llms.txt", "utf8").toLowerCase();
    expect(llms).toContain("sign up free");
    expect(llms).not.toContain("sign-up is closed");
    expect(llms).not.toContain("access is by request");
    expect(llms).toContain("whatsapp, voice calls and telugu chat are");
    expect(llms).toContain("roadmap, not live features");
  });

  it("stamps sitemap lastmod from the content-updated constant, not build time", () => {
    const sitemap = readFileSync("public/sitemap.xml", "utf8");
    const mods = [...sitemap.matchAll(/<lastmod>([^<]+)<\/lastmod>/g)].map((m) => m[1]);
    expect(mods.length).toBeGreaterThan(0);
    expect(new Set(mods)).toEqual(new Set([SITE_CONTENT_UPDATED]));
  });

  it("emits breadcrumb structured data on public pages only", () => {
    const head = pageHead("Pricing", "/pricing");
    expect(head.scripts).toHaveLength(1);
    expect(head.scripts[0]?.children).toContain("BreadcrumbList");
    expect(pageHead("Sign in", "/auth/sign-in").scripts).toEqual([]);
  });

  it("keeps every public description within search-result length", () => {
    for (const description of Object.values(PAGE_DESCRIPTIONS)) {
      expect(description.length).toBeGreaterThanOrEqual(60);
      expect(description.length).toBeLessThanOrEqual(170);
    }
  });
});
