// Team-invitation link parsing, shared by the auth screens and tests.

/** Token from ?token=…, or the last path segment of a pasted invite link. */
export function inviteTokenFrom(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return "";
  try {
    const url = new URL(trimmed);
    const fromQuery = url.searchParams.get("token");
    if (fromQuery) return fromQuery;
    return url.pathname.split("/").filter(Boolean).at(-1) ?? "";
  } catch {
    return trimmed;
  }
}
