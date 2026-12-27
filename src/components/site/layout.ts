// Shared layout tokens for the public site. Every section, the header and the footer use
// CONTAINER, so content lines up with the logo on every page.

/** One content width and gutter: 20px mobile, 24px tablet, 32px desktop. */
export const CONTAINER = "mx-auto w-full max-w-[1280px] px-5 sm:px-6 lg:px-8";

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
    "text-[32px] leading-[1.08] font-bold tracking-[-0.03em] text-balance sm:text-[40px] lg:text-[48px]",
  /** Interior page headline (docs, pricing, legal, product pages). */
  pageTitle: "text-[30px] leading-[1.12] font-bold tracking-[-0.03em] text-balance md:text-[38px]",
  /** Section headline. */
  sectionTitle: "text-2xl leading-[1.18] font-bold tracking-[-0.025em] text-balance md:text-[32px]",
  /** Docs / article sub-section headline. */
  subTitle: "text-xl leading-snug font-semibold tracking-[-0.02em]",
  /** Card headline. */
  cardTitle: "text-base leading-snug font-semibold tracking-[-0.02em]",
  /** Large figure (pricing / stat blocks). */
  stat: "text-4xl leading-none font-bold tracking-[-0.03em]",
  /** Standfirst under a headline. */
  lead: "text-[15px] md:text-base leading-relaxed",
  /** Default body copy. */
  body: "text-[15px] leading-relaxed",
  /** Secondary body copy, nav and footer links, buttons. */
  small: "text-sm leading-relaxed",
  /** Eyebrow label above a headline. */
  eyebrow: "text-xs uppercase tracking-[0.08em] font-semibold",
  /** Dense product-panel / caption text. */
  caption: "text-[13px] leading-snug",
  /** Avatar initials / badge counts inside product panels. */
  micro: "text-[11px] leading-none",
} as const;

/**
 * Sign-up is open: a one-time email code creates the free-beta account.
 * The demo stays secondary and labelled as sample data, so nobody mistakes
 * the sample workspace for a live account.
 */
export const PRIMARY_CTA = { label: "Get started", to: "/auth/sign-up" } as const;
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

/** Hide an eyebrow that only repeats the headline below it (e.g. "Features" over "Features"). */
export function showEyebrow(eyebrow: string | undefined, title: string): boolean {
  if (!eyebrow?.trim()) return false;
  const e = eyebrow.trim().toLowerCase();
  const t = title.trim().toLowerCase();
  return e !== t && !t.startsWith(`${e} `) && !t.startsWith(`${e} |`);
}
