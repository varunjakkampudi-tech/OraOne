import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import manifest from "@/lib/route-manifest.json";

/**
 * The route manifest is the inventory behind the sitemap, the static
 * preview prerender list, workspace search and page-head title lookup.
 * It must name every page route exactly once: a route file added without
 * a manifest entry silently drops out of those surfaces (the studio,
 * three admin leaves, the home page and the redirect-only entry routes
 * were missing this way), and a stale entry advertises a page that no
 * longer exists.
 *
 * Paths follow TanStack file routing, mirroring e2e/route-health.spec.ts:
 * dotted names become segments, `index` is the parent path, a trailing
 * `_` escapes the parent layout, `_`-prefixed directories (for example
 * `_authenticated/`) are pathless, and `__root.tsx` / `route.tsx`
 * layouts are not URLs. Layout files that share their index leaf's path
 * (for example app.tsx beside app.index.tsx) collapse to one entry.
 */
function walk(dir: string, prefix = ""): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
    if (entry.isDirectory()) return walk(resolve(dir, entry.name), rel);
    return entry.name.endsWith(".tsx") ? [rel] : [];
  });
}

function routePathFor(file: string): string | null {
  const name = file.split("/").pop() ?? "";
  if (name.startsWith("__") || name === "route.tsx") return null;
  const segments = name
    .replace(/\.tsx$/, "")
    .split(".")
    .filter((segment) => segment !== "index")
    .map((segment) => segment.replace(/_$/, ""));
  return "/" + segments.join("/");
}

const routeFilePaths = new Set(
  walk(resolve(process.cwd(), "src/routes"))
    .map(routePathFor)
    .filter((path): path is string => path !== null),
);

function expectedFamily(path: string): string {
  if (path === "/studio" || path.startsWith("/studio/")) return "studio";
  if (path === "/admin" || path.startsWith("/admin/")) return "admin";
  if (path === "/app" || path.startsWith("/app/")) return "workspace";
  if (path === "/auth" || path.startsWith("/auth/") || path === "/reset-password") return "auth";
  if (path === "/onboarding" || path.startsWith("/onboarding/")) return "onboarding";
  return "public";
}

describe("route manifest", () => {
  it("names every page route file exactly once, with no stale entries", () => {
    const manifestPaths = manifest.map((route) => route.path);
    expect(new Set(manifestPaths).size).toBe(manifestPaths.length);
    expect(manifestPaths.filter((path) => !routeFilePaths.has(path))).toEqual([]);
    expect([...routeFilePaths].filter((path) => !manifestPaths.includes(path))).toEqual([]);
  });

  it("labels each route with the family its path belongs to", () => {
    for (const route of manifest) {
      expect(route.family, route.path).toBe(expectedFamily(route.path));
      expect(route.title.trim(), route.path).not.toBe("");
    }
  });
});
