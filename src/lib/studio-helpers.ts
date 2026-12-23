// Timestamp formatting for /studio screens. The shared active-workspace
// store lives in @/lib/studio-workspace.

export const when = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—";

/** Plain words for how long a due lead follow-up has been waiting. */
export function overdueLabel(hours: number | undefined): string {
  if (!hours || hours < 1) return "due now";
  if (hours < 24) {
    const whole = Math.floor(hours);
    return `${whole} ${whole === 1 ? "hour" : "hours"} overdue`;
  }
  const days = Math.floor(hours / 24);
  return `${days} ${days === 1 ? "day" : "days"} overdue`;
}
