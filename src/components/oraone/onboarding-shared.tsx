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

export function loadDraft(): Draft {
  try {
    const raw = window.sessionStorage.getItem(DRAFT_KEY);
    if (!raw) return EMPTY_DRAFT;
    return { ...EMPTY_DRAFT, ...(JSON.parse(raw) as Partial<Draft>) };
  } catch {
    return EMPTY_DRAFT;
  }
}

export const FIELD_CLASS =
  "h-11 w-full rounded-lg border border-input bg-card px-3.5 text-base shadow-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40";
