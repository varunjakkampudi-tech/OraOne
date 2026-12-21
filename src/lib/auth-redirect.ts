// Helpers shared by the sign-in screens. Kept out of components so Fast Refresh works.

export const RESEND_SECONDS = 60;

const FALLBACK = "/studio";
// Dummy origin used only to resolve the candidate the way a browser would.
// String prefix checks are not enough: browsers treat "/\host", "/\/host"
// and "/<tab>/host" as protocol-relative URLs to another site.
const RESOLUTION_ORIGIN = "https://oraone.invalid";

export function safeRedirect(value: unknown): string {
  if (typeof value !== "string" || !value.startsWith("/")) return FALLBACK;
  try {
    const url = new URL(value, RESOLUTION_ORIGIN);
    if (url.origin !== RESOLUTION_ORIGIN) return FALLBACK;
    return `${url.pathname}${url.search}${url.hash}`;
  } catch {
    return FALLBACK;
  }
}
