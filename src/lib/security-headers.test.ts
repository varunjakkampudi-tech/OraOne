import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  SECURITY_HEADERS,
  STRICT_TRANSPORT_SECURITY,
  withSecurityHeaders,
} from "./security-headers";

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

  it("stays identical to the Caddyfile header block", () => {
    const caddyfile = readFileSync("Caddyfile", "utf-8");
    for (const [name, value] of Object.entries(SECURITY_HEADERS)) {
      expect(caddyfile, name).toContain(`${name} "${value}"`);
    }
    expect(caddyfile).toContain(`Strict-Transport-Security "${STRICT_TRANSPORT_SECURITY}"`);
  });
});
