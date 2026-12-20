import type { Citation } from "@/lib/citations";
import type { Agent, Project } from "@/lib/api/studio";

export type Workspace = { id: string; name: string; website: string | null };
export type Assistant = {
  id: string;
  name: string;
  purpose: string;
  /** Card subtitle: the stored description when there is one, never a bare "Other". */
  summary: string;
  status: string;
  instructions: string;
};
export type ChatTurn = {
  role: "user" | "assistant";
  content: string;
  generated?: boolean;
  citations?: Citation[];
};

export const FALLBACK_REPLY_NOTICE =
  "This reply was a fallback because the AI model is not available right now.";

// Assistant purpose is stored as the agent description so no backend field is invented.
export const PURPOSES = ["Customer support", "Lead qualification", "Customer onboarding", "Other"];

export const toWorkspace = (p: Project): Workspace => ({
  id: p.id,
  name: p.name,
  website: typeof p.settings["website"] === "string" ? (p.settings["website"] as string) : null,
});

export const toAssistant = (a: Agent): Assistant => ({
  id: a.id,
  name: a.name,
  purpose: PURPOSES.includes(a.description ?? "") ? (a.description as string) : "Other",
  // Assistants created outside the purpose picker carry a free-text description;
  // show that text on the card instead of collapsing it to "Other".
  summary: a.description?.trim() ? a.description.trim() : "Website assistant",
  status: a.status,
  instructions: a.system_prompt ?? "",
});
