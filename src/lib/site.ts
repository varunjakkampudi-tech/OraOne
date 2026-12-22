// The public origin of the marketing site, used for canonical links, the sitemap and
// robots.txt. Override with VITE_SITE_URL for staging or previews.
export const SITE_URL = (import.meta.env["VITE_SITE_URL"] || "https://oraone.in").replace(
  /\/+$/,
  "",
);

// The one homepage title/tagline, shared by the root head, the home route,
// page content and social previews so a shared link never shows a mismatch.
export const SITE_TAGLINE = "OraOne — AI front desk for Indian small businesses.";

// Last date public page content materially changed; used as sitemap
// <lastmod>. Update it with content changes — never auto-stamp builds,
// which would claim freshness that did not happen.
export const SITE_CONTENT_UPDATED = "2026-12-21";
