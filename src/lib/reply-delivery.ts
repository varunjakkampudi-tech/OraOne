import type { InboxReplyResult } from "@/lib/api/inbox";

// Honest wording for inbox reply delivery outcomes, shared by the Studio
// inbox thread and its tests.

/** Honest wording for the delivery outcome the backend reports. Never claims "sent" early. */
export function replyDeliveryMessage(result: InboxReplyResult): string {
  switch (result.delivery) {
    case "delivered":
      return "Reply added to the conversation. The visitor reads it in the chat thread.";
    case "sent":
      return "Reply sent. The channel provider accepted it.";
    case "not_configured":
      return `Reply saved in this thread, but not sent to the customer. ${result.reason ?? "That channel is not set up for replies yet."}`;
    case "failed":
      return `Reply saved in this thread, but sending failed. ${result.reason ?? "Try again, or contact the customer directly."}`;
    default:
      return "Reply saved in this thread.";
  }
}
