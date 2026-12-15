import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { expect, it } from "vitest";

it("advertises the sitemap generated for the configured public origin", () => {
  const root = mkdtempSync(join(tmpdir(), "oraone-search-discovery-"));
  try {
    for (const file of [
      "scripts/generate-sitemap.ts",
      "src/lib/site.ts",
      "src/lib/oraone.ts",
      "src/lib/route-manifest.json",
      "public/robots.txt",
    ]) {
      mkdirSync(dirname(join(root, file)), { recursive: true });
      copyFileSync(file, join(root, file));
    }

    const origin = "https://staging.example.invalid";
    execFileSync("bun", ["scripts/generate-sitemap.ts"], {
      cwd: root,
      env: { ...process.env, VITE_SITE_URL: `${origin}/` },
    });
    const robots = readFileSync(join(root, "public/robots.txt"), "utf8");
    const sitemap = readFileSync(join(root, "public/sitemap.xml"), "utf8");
    const urls = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1] ?? "");
    expect(robots.match(/^Sitemap: .+$/gm)).toEqual([`Sitemap: ${origin}/sitemap.xml`]);
    expect(urls).toContain(`${origin}/`);
    expect(urls.every((url) => new URL(url).origin === origin)).toBe(true);
    expect(robots).toContain("User-agent: *\nAllow: /\n");
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
