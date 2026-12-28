/**
 * Quick-reply starters for the team inbox.
 *
 * Competitor evidence (December 2026): canned replies are a praised,
 * everyday inbox feature on mature WhatsApp/helpdesk tools, and slow
 * human replies are a top complaint theme when automation hands over.
 * These starters only fill the reply box — a person edits and sends.
 * Nothing is sent automatically, and bracketed parts are prompts for
 * the team member to replace with the real detail before sending.
 */
export interface QuickReply {
  id: string;
  label: string;
  text: string;
}

export const QUICK_REPLIES: readonly QuickReply[] = [
  {
    id: "checking",
    label: "Checking for you",
    text: "Thank you for your message. I am checking this for you and will reply here shortly.",
  },
  {
    id: "ask-phone",
    label: "Ask for phone number",
    text: "Thank you. Could you please share your phone number so our team can call you back?",
  },
  {
    id: "timing",
    label: "Share timing",
    text: "We are open [days] from [opening time] to [closing time]. Please let us know if you plan to visit.",
  },
  {
    id: "price-follow-up",
    label: "Price follow-up",
    text: "Thank you for asking. The price depends on [what it depends on]. If you share [detail needed], I can confirm the exact price for you.",
  },
  {
    id: "booking",
    label: "Confirm booking",
    text: "Your booking is noted for [date] at [time]. We will confirm here if anything changes.",
  },
  {
    id: "closing",
    label: "Polite closing",
    text: "Thank you for contacting us. Please message here any time if you need anything else.",
  },
] as const;

/** Reply box limit, matching the inbox textarea maxLength. */
export const REPLY_MAX_LENGTH = 4000;

/**
 * Insert a quick reply into the current draft. An empty draft is
 * replaced; a non-empty draft keeps its text and gains the starter
 * after a blank line, so a half-written reply is never lost. The
 * result is capped at the reply box limit.
 */
export function applyQuickReply(draft: string, starter: string): string {
  const text = starter.trim();
  if (!text) return draft.slice(0, REPLY_MAX_LENGTH);
  const base = draft.trimEnd();
  const combined = base ? `${base}\n\n${text}` : text;
  return combined.slice(0, REPLY_MAX_LENGTH);
}
