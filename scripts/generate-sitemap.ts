/**
 * Writes public/sitemap.xml and the matching robots.txt from the route inventory.
 *
 * A path is listed only when it is indexable (see isIndexablePath) and has no
 * dynamic segment, so the sample workspace (/app), the signed-in studio, admin,
 * auth screens and unapproved legal drafts never reach search engines. robots.txt
 * also disallows those private areas outright, as a second line of defence.
 * Run automatically before every build.
 *
 *   bun scripts/generate-sitemap.ts
 */
import { writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { isIndexablePath } from "../src/lib/oraone";
import { SITE_CONTENT_UPDATED, SITE_URL } from "../src/lib/site";
import routeManifest from "../src/lib/route-manifest.json";

/** Private areas: never in the sitemap, always disallowed in robots.txt. */
const PRIVATE_PREFIXES = ["/app", "/studio", "/admin", "/auth", "/onboarding"];

const isPrivatePath = (path: string) =>
  PRIVATE_PREFIXES.some((prefix) => path === prefix || path.startsWith(`${prefix}/`));

const paths = [...new Set(["/", ...routeManifest.map((route) => route.path)])]
  .filter((path) => !path.includes("$") && !isPrivatePath(path) && isIndexablePath(path))
  .sort((a, b) => a.localeCompare(b));

const urls = paths.map(
  (path) => `  <url><loc>${SITE_URL}${path}</loc><lastmod>${SITE_CONTENT_UPDATED}</lastmod></url>`,
);
const xml = [
  '<?xml version="1.0" encoding="UTF-8"?>',
  '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
  ...urls,
  "</urlset>",
  "",
].join("\n");

writeFileSync(resolve(import.meta.dirname, "../public/sitemap.xml"), xml, "utf-8");
const robotsPath = resolve(import.meta.dirname, "../public/robots.txt");
const robots = [
  "User-agent: *",
  "Allow: /",
  ...PRIVATE_PREFIXES.flatMap((prefix) => [`Disallow: ${prefix}`, `Disallow: ${prefix}/`]),
  "Disallow: /reset-password",
  "",
  `Sitemap: ${SITE_URL}/sitemap.xml`,
  "",
].join("\n");
writeFileSync(robotsPath, robots, "utf-8");
console.log(`sitemap: ${paths.length} indexable pages for ${SITE_URL}`);
