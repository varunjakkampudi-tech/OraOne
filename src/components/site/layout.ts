// Shared layout tokens for the public site. Every section, the header and the footer use
// CONTAINER, so content lines up with the logo on every page.

/** One content width and gutter: 16px mobile, 24px tablet, 32px desktop. */
export const CONTAINER = "mx-auto w-full max-w-[1200px] px-4 sm:px-6 lg:px-8";

/** Vertical rhythm between sections. */
export const SECTION_Y = "py-12 md:py-20";

/**
 * Primary action is sign-up. The demo is secondary and always labelled as sample data,
 * so nobody mistakes the sample workspace for a live account. Sign-in stays available
 * for people who already have access.
 */
export const PRIMARY_CTA = { label: "Sign up free", to: "/auth/sign-up" } as const;
export const SECONDARY_CTA = { label: "View sample demo", to: "/demo" } as const;
export const SIGN_IN_CTA = { label: "Sign in", to: "/auth/sign-in" } as const;

/** Real, monitored mailboxes. The contact form composes an email to the founder inbox. */
export const CONTACT_EMAIL = "founder@oraone.in";
export const SUPPORT_EMAIL = "support@oraone.in";
export const PRIVACY_EMAIL = "privacy@oraone.in";
export const SECURITY_EMAIL = "security@oraone.in";
