import type {
  MarketingCampaign,
  MarketingChannel,
  MarketingRecipientStatus,
} from "@/lib/api/marketing";
import type { Lead } from "@/lib/api/leads";

export const CHANNEL_LABELS: Record<MarketingChannel, string> = {
  email: "Email",
  sms: "SMS",
  whatsapp: "WhatsApp",
};

export const RECIPIENT_GROUPS: ReadonlyArray<{
  status: MarketingRecipientStatus;
  heading: string;
}> = [
  { status: "queued", heading: "Will receive" },
  { status: "sent", heading: "Sent" },
  { status: "failed", heading: "Not sent" },
  { status: "skipped", heading: "Skipped" },
];

export type PendingAction = "send" | "cancel" | null;

// Status values come from the API in lowercase; show them as plain words.
export function statusLabel(status: string): string {
  const text = status.replace(/[_-]+/g, " ").trim();
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : "Unknown";
}

// Only drafts and scheduled campaigns can be sent or cancelled.
export function isEditable(campaign: MarketingCampaign): boolean {
  return campaign.status === "draft" || campaign.status === "scheduled";
}

export function leadLabel(lead: Lead): string {
  return lead.name || lead.email || lead.phone || "Unnamed lead";
}

// The note under the form says what the server adds to each message, so nothing surprises the sender.
export function channelNote(channel: MarketingChannel): string {
  if (channel === "email") {
    return "An unsubscribe link is added to the end of every email automatically. Contacts who use it are added to your do-not-contact list for email.";
  }
  if (channel === "sms") {
    return "“Reply STOP to opt out.” is added to every text. Contacts who reply STOP are not messaged again.";
  }
  return "WhatsApp only reaches people who messaged you in the last 24 hours, or who received an approved template. WhatsApp refuses other free-text messages, and those show as not sent.";
}
