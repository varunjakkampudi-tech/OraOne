// Shared onboarding draft state: shape, session-storage persistence and the
// field styling / purpose options used by the step panels.

export const PURPOSES = ["Customer support", "Lead qualification", "Customer onboarding", "Other"];
export const DRAFT_KEY = "oraone-onboarding-draft";

export type Draft = {
  name: string;
  jobTitle: string;
  workspaceName: string;
  website: string;
  purpose: string;
  assistantName: string;
  workspaceId: string;
  assistantId: string;
};

export const EMPTY_DRAFT: Draft = {
  name: "",
  jobTitle: "",
  workspaceName: "",
  website: "",
  purpose: "Customer support",
  assistantName: "",
  workspaceId: "",
  assistantId: "",
};

export function parseDraft(raw: string | null): Draft {
  if (!raw) return EMPTY_DRAFT;
  try {
    return { ...EMPTY_DRAFT, ...(JSON.parse(raw) as Partial<Draft>) };
  } catch {
    return EMPTY_DRAFT;
  }
}

// The draft lives in sessionStorage, an external store: components read it
// with useSyncExternalStore (null on the server, so hydration matches) and
// write through writeDraft, which notifies subscribers. Same-tab writes do
// not fire storage events, so the listener set is notified directly.
const draftListeners = new Set<() => void>();

export function subscribeDraft(listener: () => void): () => void {
  draftListeners.add(listener);
  return () => {
    draftListeners.delete(listener);
  };
}

export function draftSnapshot(): string | null {
  try {
    return window.sessionStorage.getItem(DRAFT_KEY);
  } catch {
    return null;
  }
}

export function draftServerSnapshot(): string | null {
  return null;
}

export function loadDraft(): Draft {
  return parseDraft(draftSnapshot());
}

/** Persist the draft. Returns false when storage is blocked. */
export function writeDraft(draft: Draft): boolean {
  try {
    window.sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  } catch {
    return false;
  }
  draftListeners.forEach((listener) => listener());
  return true;
}

export const FIELD_CLASS =
  "h-12 w-full rounded-[10px] border border-[#BEC9C6] bg-white px-3.5 text-base text-[#1C2420] shadow-none outline-none transition-colors placeholder:text-[#6F7977] focus-visible:border-[#0F5C54] focus-visible:ring-2 focus-visible:ring-[#0F5C54]/30";
