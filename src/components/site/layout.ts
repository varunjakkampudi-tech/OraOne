// Shared layout tokens for the public site. Every section, the header and the footer use
// CONTAINER, so content lines up with the logo on every page.

/** One content width and gutter: 20px mobile, 24px tablet, 32px desktop. */
export const CONTAINER = "mx-auto w-full max-w-[1240px] px-5 sm:px-6 lg:px-8";

/** Vertical rhythm between sections. */
export const SECTION_Y = "py-12 md:py-16";

/**
 * One type scale for the public site. Every heading, lead and body size on
 * marketing pages comes from here — no one-off arbitrary sizes in templates,
 * so the home page, landing pages and docs pages read as one system.
 * Colour and weight emphasis stay at the call site where they differ.
 */
export const TYPE = {
  /** Home / landing hero headline. */
  display:
    "text-4xl leading-[1.05] font-bold tracking-[-0.035em] text-balance sm:text-5xl lg:text-[52px]",
  /** Interior page headline (docs, pricing, legal, product pages). */
  pageTitle: "text-4xl leading-[1.08] font-bold tracking-[-0.03em] text-balance md:text-[44px]",
  /** Section headline. */
  sectionTitle: "text-[28px] leading-[1.15] font-bold tracking-[-0.03em] text-balance md:text-4xl",
  /** Docs / article sub-section headline. */
  subTitle: "text-xl leading-snug font-semibold tracking-[-0.02em]",
  /** Card headline. */
  cardTitle: "text-lg leading-snug font-semibold tracking-[-0.02em]",
  /** Large figure (pricing / stat blocks). */
  stat: "text-4xl leading-none font-bold tracking-[-0.03em]",
  /** Standfirst under a headline. */
  lead: "text-[17px] leading-relaxed",
  /** Default body copy. */
  body: "text-base leading-relaxed",
  /** Secondary body copy, nav and footer links, buttons. */
  small: "text-[15px] leading-relaxed",
  /** Eyebrow label above a headline. */
  eyebrow: "text-sm font-semibold tracking-[0.01em]",
  /** Dense product-panel / caption text. */
  caption: "text-[13px] leading-snug",
  /** Avatar initials / badge counts inside product panels. */
  micro: "text-[11px] leading-none",
} as const;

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
