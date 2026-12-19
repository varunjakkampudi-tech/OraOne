// Shared layout tokens for the public site. Every section, the header and the footer use
// CONTAINER, so content lines up with the logo on every page.

/** One content width and gutter: 20px mobile, 24px tablet, 32px desktop. */
export const CONTAINER = "mx-auto w-full max-w-[1240px] px-5 sm:px-6 lg:px-8";

/** Vertical rhythm between sections. */
export const SECTION_Y = "py-12 md:py-16";

/**
 * Sign-up is closed until the legal documents are approved, so the primary
 * action is requesting access by email — never a sign-up promise we cannot
 * honour yet. The demo is secondary and always labelled as sample data, so
 * nobody mistakes the sample workspace for a live account. Sign-in stays
 * available for people who already have access.
 */
export const PRIMARY_CTA = { label: "Request access", to: "/contact" } as const;
export const SECONDARY_CTA = { label: "View sample demo", to: "/demo" } as const;
export const SIGN_IN_CTA = { label: "Sign in", to: "/auth/sign-in" } as const;

/**
 * founder@oraone.in is the only confirmed, monitored mailbox. Support, privacy
 * and security questions all route to it (the labels stay, so visitors know
 * what to put in the subject) until separate mailboxes are verified to exist.
 */
export const CONTACT_EMAIL = "founder@oraone.in";
export const SUPPORT_EMAIL = CONTACT_EMAIL;
export const PRIVACY_EMAIL = CONTACT_EMAIL;
export const SECURITY_EMAIL = CONTACT_EMAIL;
