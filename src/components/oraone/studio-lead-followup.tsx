import { AlarmClockCheck, PhoneCall } from "lucide-react";
import type { Lead } from "@/lib/api/leads";
import { overdueLabel, when } from "@/lib/studio-helpers";

/**
 * Follow-up state for one lead, from the API's computed fields.
 * Due leads get a marigold attention chip; upcoming ones a quiet mint
 * line with the next follow-up time. Closed leads show nothing.
 */
export function FollowUpBadge({ lead }: { lead: Lead }) {
  if (lead.follow_up_due) {
    const callNow = lead.follow_up_action === "call_now";
    return (
      <span className="inline-flex max-w-full flex-wrap items-center gap-1.5 rounded-full bg-[#FBEEDD] px-2.5 py-1 text-xs font-semibold text-[#8A5A12]">
        {callNow ? (
          <PhoneCall className="size-3.5 shrink-0" aria-hidden="true" />
        ) : (
          <AlarmClockCheck className="size-3.5 shrink-0" aria-hidden="true" />
        )}
        {callNow ? "Call now" : "Follow-up due"} · {overdueLabel(lead.follow_up_overdue_hours)}
      </span>
    );
  }
  if (lead.next_follow_up_at) {
    return (
      <span className="inline-flex max-w-full flex-wrap items-center gap-1.5 rounded-full bg-[#E3F0EC] px-2.5 py-1 text-xs font-semibold text-[#0F5C54]">
        <AlarmClockCheck className="size-3.5 shrink-0" aria-hidden="true" />
        Follow up by {when(lead.next_follow_up_at)}
      </span>
    );
  }
  return null;
}
