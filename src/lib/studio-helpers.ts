// Timestamp formatting for /studio screens. The shared active-workspace
// store lives in @/lib/studio-workspace.

export const when = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—";
