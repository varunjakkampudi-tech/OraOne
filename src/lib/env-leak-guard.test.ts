import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

/**
 * Environment-leak guards for the web bundle (28 Dec 2026 audit).
 *
 * Everything under VITE_ is inlined into the public browser bundle, and
 * published source maps would hand visitors the client source layout.
 * The Vite config must keep refusing secret-named VITE_ variables and
 * keep source maps off; the Docker contexts must keep credential files
 * out of image builds.
 */
describe("env leak guards", () => {
  const viteConfig = readFileSync("vite.config.ts", "utf-8");

  it("refuses secret-named VITE_ variables at build time", () => {
    expect(viteConfig).toContain("Refusing to build");
    expect(viteConfig).toMatch(/SECRET\|TOKEN\|PASSWORD\|PRIVATE\|API_KEY/);
  });

  it("pins source maps off", () => {
    expect(viteConfig).toContain("sourcemap: false");
  });

  it("keeps credential files out of both Docker build contexts", () => {
    for (const path of [".dockerignore", "backend/.dockerignore"]) {
      const ignore = readFileSync(path, "utf-8");
      for (const pattern of ["*.pem", "*.key", "*.p12", "id_rsa*", ".env"]) {
        expect(ignore, `${path} ${pattern}`).toContain(pattern);
      }
    }
  });
});
