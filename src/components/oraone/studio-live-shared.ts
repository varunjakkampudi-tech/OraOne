import { LEAD_STATUSES } from "@/lib/api/leads";

// Plain-language names for the lead statuses the API stores in lowercase.
export const LEAD_STATUS_NAME: Record<(typeof LEAD_STATUSES)[number], string> = {
  new: "New",
  contacted: "Contacted",
  qualified: "Qualified",
  won: "Won",
  lost: "Lost",
};

// Channel keys as the API stores them, with the names shown in Studio. A missing channel is the website.
export const CHANNEL_LABEL: Record<string, string> = {
  chat: "Website",
  whatsapp: "WhatsApp",
  instagram: "Instagram",
  voice: "Voice",
  sms: "SMS",
  telegram: "Telegram",
  email: "Email",
};
export const CHANNEL_FILTERS = [
  "chat",
  "whatsapp",
  "instagram",
  "voice",
  "sms",
  "telegram",
  "email",
] as const;

export const CONVERSATION_STATUSES = [
  "active",
  "completed",
  "qualified",
  "failed",
  "lost",
] as const;

export function channelKey(channel: string | null | undefined): string {
  return channel ? channel.toLowerCase() : "chat";
}

export function channelLabel(channel: string | null | undefined): string {
  const key = channelKey(channel);
  return CHANNEL_LABEL[key] ?? key.charAt(0).toUpperCase() + key.slice(1);
}

export const FIELD_CLASS =
  "w-full min-w-0 rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring sm:text-sm";
