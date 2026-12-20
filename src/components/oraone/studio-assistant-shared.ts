import type { AgentModelOption } from "@/lib/api/studio";

export type AssistantDraft = {
  name: string;
  purpose: string;
  instructions: string;
  greeting: string;
  language: string;
  model: string;
  status: string;
};

export const INSTRUCTIONS_LIMIT = 4000;
export const GREETING_LIMIT = 500;

export const ASSISTANT_STATUSES = [
  { value: "draft", label: "Draft — not answering visitors" },
  { value: "active", label: "Active — answering visitors" },
  { value: "paused", label: "Paused — temporarily off" },
  { value: "archived", label: "Archived" },
] as const;

export const LANGUAGES = [
  { value: "en-US", label: "English (US)" },
  { value: "en-IN", label: "English (India)" },
  { value: "hi-IN", label: "Hindi (experimental)" },
  { value: "te-IN", label: "Telugu (experimental)" },
  { value: "ta-IN", label: "Tamil (experimental)" },
  { value: "kn-IN", label: "Kannada (experimental)" },
  { value: "ml-IN", label: "Malayalam (experimental)" },
  { value: "mr-IN", label: "Marathi (experimental)" },
  { value: "bn-IN", label: "Bengali (experimental)" },
] as const;

export type ModelOption = AgentModelOption;

export const INPUT_CLASS =
  "rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring";
