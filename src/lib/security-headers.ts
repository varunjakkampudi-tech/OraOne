/**
 * Security headers for every response the web app serves.
 *
 * Caddy sets the same headers at the edge (see Caddyfile), but the proxy
 * keeps its loaded config in memory and a deploy that only recreates the
 * app containers leaves a stale proxy config in place — HTML then ships
 * without CSP or clickjacking protection. Setting the headers here too is
 * defence in depth: the app is never framable and never loads foreign
 * script/style/font origins, whichever layer a request passes through.
 * Keep this policy identical to the Caddyfile header block.
 */
export const SECURITY_HEADERS: Readonly<Record<string, string>> = {
  // script-src/style-src keep 'unsafe-inline': the TanStack Start streaming
  // bootstrap is inline with per-route hashes, and React style props emit
  // style attributes. Everything else is same-origin only.
  "Content-Security-Policy":
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data: blob: https:; media-src 'self' blob:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
  "X-Frame-Options": "DENY",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Cross-Origin-Opener-Policy": "same-origin",
  "Permissions-Policy":
    "camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), bluetooth=(), browsing-topics=()",
};

/** HSTS value, identical to the Caddyfile; only sent over HTTPS. */
export const STRICT_TRANSPORT_SECURITY = "max-age=63072000; includeSubDomains";

/**
 * Return the response with any missing security headers added. Existing
 * header values win (the edge proxy may legitimately be stricter), and the
 * body stream is passed through untouched. HSTS is added only when the
 * request arrived over HTTPS, where browsers honour it.
 */
export function withSecurityHeaders(response: Response, requestUrl?: string): Response {
  const wanted: Record<string, string> = { ...SECURITY_HEADERS };
  if (requestUrl?.startsWith("https://")) {
    wanted["Strict-Transport-Security"] = STRICT_TRANSPORT_SECURITY;
  }
  const missing = Object.entries(wanted).filter(([name]) => !response.headers.has(name));
  if (missing.length === 0) return response;
  try {
    for (const [name, value] of missing) response.headers.set(name, value);
    return response;
  } catch {
    // Immutable headers (e.g. a response constructed from a fetch): rebuild.
    const headers = new Headers(response.headers);
    for (const [name, value] of missing) headers.set(name, value);
    return new Response(response.body, {
      status: response.status,
      statusText: response.statusText,
      headers,
    });
  }
}
