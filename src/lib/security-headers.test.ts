import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  PRIVATE_HTML_CACHE_CONTROL,
  PUBLIC_HTML_CACHE_CONTROL,
  SECURITY_HEADERS,
  STRICT_TRANSPORT_SECURITY,
  withSecurityHeaders,
} from "./security-headers";

function htmlResponse(init?: ResponseInit): Response {
  return new Response("<html></html>", {
    ...init,
    headers: { "content-type": "text/html; charset=utf-8", ...init?.headers },
  });
}

describe("withSecurityHeaders", () => {
  it("adds CSP and clickjacking protection to an HTML response", async () => {
    const response = withSecurityHeaders(
      new Response("<html></html>", { headers: { "content-type": "text/html" } }),
    );
    expect(response.headers.get("content-security-policy")).toContain("frame-ancestors 'none'");
    expect(response.headers.get("x-frame-options")).toBe("DENY");
    expect(response.headers.get("x-content-type-options")).toBe("nosniff");
    expect(await response.text()).toBe("<html></html>");
  });

  it("keeps header values the edge proxy already set", () => {
    const response = withSecurityHeaders(
      new Response("ok", { headers: { "x-frame-options": "SAMEORIGIN" } }),
    );
    expect(response.headers.get("x-frame-options")).toBe("SAMEORIGIN");
    expect(response.headers.get("content-security-policy")).toBeTruthy();
  });

  it("sets HSTS only over HTTPS", () => {
    const secure = withSecurityHeaders(new Response("ok"), "https://oraone.in/");
    expect(secure.headers.get("strict-transport-security")).toContain("max-age=63072000");
    const plain = withSecurityHeaders(new Response("ok"), "http://localhost:5173/");
    expect(plain.headers.get("strict-transport-security")).toBeNull();
  });

  it("short-caches public marketing HTML only", () => {
    for (const url of [
      "https://oraone.in/",
      "https://oraone.in/pricing",
      "https://oraone.in/demo",
    ]) {
      const response = withSecurityHeaders(htmlResponse(), url);
      expect(response.headers.get("cache-control"), url).toBe(PUBLIC_HTML_CACHE_CONTROL);
    }
  });

  it("never lets a cache store signed-in, account or admin HTML", () => {
    for (const path of [
      "/studio",
      "/studio/leads",
      "/admin",
      "/admin/logs",
      "/app",
      "/auth/sign-in",
      "/onboarding",
      "/reset-password",
    ]) {
      const response = withSecurityHeaders(htmlResponse(), `https://oraone.in${path}`);
      expect(response.headers.get("cache-control"), path).toBe(PRIVATE_HTML_CACHE_CONTROL);
    }
  });

  it("leaves non-HTML, redirects and preset cache policies untouched", () => {
    const asset = withSecurityHeaders(
      new Response("js", { headers: { "content-type": "text/javascript" } }),
      "https://oraone.in/assets/app.js",
    );
    expect(asset.headers.get("cache-control")).toBeNull();
    const redirect = withSecurityHeaders(htmlResponse({ status: 307 }), "https://oraone.in/auth");
    expect(redirect.headers.get("cache-control")).toBeNull();
    const preset = withSecurityHeaders(
      htmlResponse({ headers: { "cache-control": "public, max-age=300" } }),
      "https://oraone.in/",
    );
    expect(preset.headers.get("cache-control")).toBe("public, max-age=300");
  });

  it("stays identical to the Caddyfile header block", () => {
    const caddyfile = readFileSync("Caddyfile", "utf-8");
    for (const [name, value] of Object.entries(SECURITY_HEADERS)) {
      expect(caddyfile, name).toContain(`${name} "${value}"`);
    }
    expect(caddyfile).toContain(`Strict-Transport-Security "${STRICT_TRANSPORT_SECURITY}"`);
  });
});
