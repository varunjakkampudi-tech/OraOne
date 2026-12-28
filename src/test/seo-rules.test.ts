import { existsSync, readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { isIndexablePath, PAGE_DESCRIPTIONS, pageHead } from "@/lib/oraone";
import { SITE_CONTENT_UPDATED, SITE_TAGLINE } from "@/lib/site";
import {
  DOCS_TREE,
  FOOTER_GROUPS,
  LEGAL_LINKS,
  PRODUCT_LINKS,
  SOLUTION_LINKS,
  TOP_LINKS,
} from "@/content/site/navigation";
import { Route as RootRoute } from "@/routes/__root";
import routeManifest from "@/lib/route-manifest.json";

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
  it("describes sign-up as sign-up, not sign-in", () => {
    const descriptionOf = (title: string, path: string) =>
      pageHead(title, path).meta.find((entry) => "name" in entry && entry.name === "description")
        ?.content;
    expect(descriptionOf("Sign Up · Auth", "/auth/sign-up")).toBe(
      "Create your free OraOne account with a one-time email code. No password.",
    );
    expect(descriptionOf("Sign In · Auth", "/auth/sign-in")).toBe(
      "Sign in to OraOne with a one-time email code. No password.",
    );
  });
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

  it("matches the route manifest exactly, with no stale or duplicate entries", () => {
    // The generator derives the sitemap from the manifest; pin the committed
    // file to that same set so a stale, duplicated or hand-added URL (or a
    // manifest route that never reached the sitemap) fails here instead of
    // reaching search engines.
    const expected = [
      ...new Set([
        "/",
        ...routeManifest
          .map((route) => route.path)
          .filter((path) => !path.includes("$") && isIndexablePath(path)),
      ]),
    ].sort();
    const sitemap = readFileSync("public/sitemap.xml", "utf8");
    const listed = [...sitemap.matchAll(/<loc>https:\/\/oraone\.in([^<]*)<\/loc>/g)].map(
      (match) => match[1] || "/",
    );
    expect([...listed].sort()).toEqual(expected);
    expect(new Set(listed).size).toBe(listed.length);
    // Canonical domain only: every loc is on oraone.in, never a staging host.
    const locs = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1] ?? "");
    expect(locs).toHaveLength(listed.length);
    for (const loc of locs) expect(loc.startsWith("https://oraone.in/")).toBe(true);
  });

  it("keeps robots.txt aligned with the private areas and the sitemap", () => {
    const robots = readFileSync("public/robots.txt", "utf8");
    for (const prefix of ["/app", "/studio", "/admin", "/auth", "/onboarding"]) {
      expect(robots).toContain(`Disallow: ${prefix}\n`);
      expect(robots).toContain(`Disallow: ${prefix}/\n`);
    }
    expect(robots).toContain("Disallow: /reset-password");
    expect(robots).toContain("Sitemap: https://oraone.in/sitemap.xml");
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

describe("public page metadata exactness", () => {
  const sitemapPaths = [
    ...readFileSync("public/sitemap.xml", "utf8").matchAll(
      /<loc>https:\/\/oraone\.in([^<]*)<\/loc>/g,
    ),
  ].map((match) => match[1] || "/");

  it("gives every sitemap page a unique title, canonical and og:url", () => {
    const titles = new Set<string>();
    for (const path of sitemapPaths) {
      const head = pageHead(path === "/" ? SITE_TAGLINE : "Placeholder", path);
      const meta = new Map(
        head.meta.map((entry) => [
          "title" in entry ? "title" : "name" in entry ? entry.name : entry.property,
          "title" in entry ? entry.title : entry.content,
        ]),
      );
      const title = meta.get("title") ?? "";
      expect(title.length, path).toBeGreaterThan(10);
      expect(title.length, path).toBeLessThanOrEqual(70);
      expect(title, path).not.toContain("· Docs ·");
      expect(title, path).not.toContain("if applicable");
      titles.add(title);
      expect(meta.get("description"), path).toBe(PAGE_DESCRIPTIONS[path]);
      expect(meta.get("og:title"), path).toBe(title);
      expect(meta.get("twitter:title"), path).toBe(title);
      expect(meta.get("og:description"), path).toBe(PAGE_DESCRIPTIONS[path]);
      expect(meta.get("robots"), path).toBe("index, follow");
      const url = `https://oraone.in${path}`;
      expect(meta.get("og:url"), path).toBe(url);
      expect(head.links, path).toEqual([{ rel: "canonical", href: url }]);
    }
    expect(titles.size).toBe(sitemapPaths.length);
  });

  it("breadcrumbs nested pages through their parent level", () => {
    const crumbs = (path: string) =>
      JSON.parse(pageHead("Placeholder", path).scripts[0]?.children ?? "{}").itemListElement;
    expect(crumbs("/docs/api")).toEqual([
      { "@type": "ListItem", position: 1, name: "OraOne", item: "https://oraone.in/" },
      { "@type": "ListItem", position: 2, name: "Documentation", item: "https://oraone.in/docs" },
      { "@type": "ListItem", position: 3, name: "REST API", item: "https://oraone.in/docs/api" },
    ]);
    expect(crumbs("/solutions/sales").map((c: { name: string }) => c.name)).toEqual([
      "OraOne",
      "Solutions",
      "Sales",
    ]);
    expect(crumbs("/products/ai-chat").map((c: { name: string }) => c.name)).toEqual([
      "OraOne",
      "Capabilities",
      "AI Chat",
    ]);
    expect(crumbs("/help/contact").map((c: { name: string }) => c.name)).toEqual([
      "OraOne",
      "Help centre",
      "Contact support",
    ]);
    expect(crumbs("/pricing")).toHaveLength(2);
  });

  it("lists exactly the sitemap pages in llms.txt", () => {
    const llms = readFileSync("public/llms.txt", "utf8");
    const listed = [...llms.matchAll(/\(https:\/\/oraone\.in([^)]*)\)/g)].map(
      (match) => match[1] || "/",
    );
    expect([...listed].sort()).toEqual([...sitemapPaths].sort());
  });

  it("links every sitemap page from the header, footer or docs navigation", () => {
    const linked = new Set<string>([
      "/",
      ...TOP_LINKS.map((link) => link.to),
      ...PRODUCT_LINKS.map((link) => link.to),
      ...SOLUTION_LINKS.map((link) => link.to),
      ...FOOTER_GROUPS.flatMap((group) => group.links.map((link) => link.to)),
      ...LEGAL_LINKS.map((link) => link.to),
      ...DOCS_TREE.flatMap((group) => group.links.map((link) => link.to)),
    ]);
    expect(sitemapPaths.filter((path) => !linked.has(path))).toEqual([]);
  });

  it("keeps the manifest icons real and correctly sized", () => {
    const manifest = JSON.parse(readFileSync("public/manifest.webmanifest", "utf8"));
    expect(manifest.name).toBe("OraOne");
    expect(manifest.start_url).toBe("/");
    for (const icon of manifest.icons) {
      expect(existsSync(`public${icon.src}`), icon.src).toBe(true);
      // The 512 icon is a full-bleed circle, not maskable-safe artwork.
      expect(icon.purpose, icon.src).not.toContain("maskable");
      if (icon.type === "image/png") {
        const png = readFileSync(`public${icon.src}`);
        const size = `${png.readUInt32BE(16)}x${png.readUInt32BE(20)}`;
        expect(icon.sizes, icon.src).toBe(size);
      }
    }
  });

  it("serves a private noindex head for the client-rendered studio", async () => {
    const head = await RootRoute.options.head?.({
      matches: [{ routeId: "/_authenticated/studio/", status: "success" }],
    } as never);
    const meta = new Map(
      ((head?.meta ?? []) as Array<Record<string, string>>).map((entry) => [
        entry["title"] !== undefined ? "title" : (entry["name"] ?? entry["property"]),
        entry["title"] ?? entry["content"],
      ]),
    );
    expect(meta.get("title")).toBe("OraOne Studio · OraOne");
    expect(meta.get("description")).toBe("Sign in to OraOne.");
    expect(meta.get("robots")).toBe("noindex, follow");
    expect(head?.scripts).toEqual([]);
    const publicHead = await RootRoute.options.head?.({
      matches: [{ routeId: "/", status: "success" }],
    } as never);
    expect(publicHead?.scripts).toHaveLength(1);
  });
});
