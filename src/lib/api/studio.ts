import { apiRequest } from "./client";
import type { Citation } from "@/lib/citations";

export type { Citation };

// Studio maps onto the backend's tenancy model:
//   workspace  -> project (scoped per organization)
//   assistant  -> agent of type "chat", scoped to a project
//   playground -> conversation with that agent

export type Project = {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  status: string;
  is_default: boolean;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type Agent = {
  id: string;
  organization_id: string;
  name: string;
  description: string | null;
  type: string;
  status: string;
  model: string;
  system_prompt: string | null;
  temperature: number;
  language: string;
  greeting: string | null;
  max_tokens: number;
  avatar_url?: string | null;
  website_url?: string | null;
  voice?: string | null;
  /** Explicit knowledge binding; null/omitted means all active knowledge. */
  knowledge_base_ids?: string[] | null;
  is_ready?: boolean;
  created_at?: string;
  updated_at?: string;
};

/** Fields accepted by POST /agents and PUT /agents/{id} (AgentCreate/AgentUpdate). */
export type AgentInput = {
  name?: string;
  type?: string;
  description?: string;
  status?: string;
  system_prompt?: string;
  /** Model id from listAgentModels(); omitted leaves the current model unchanged. */
  model?: string;
  greeting?: string;
  language?: string;
  /** Omitted leaves the binding unchanged; an explicit list (even empty) replaces it. */
  knowledge_base_ids?: string[] | null;
  temperature?: number;
  voice?: string;
  max_tokens?: number;
  avatar_url?: string;
  website_url?: string;
  assistant_profile?: string;
};

export type AgentModelOption = { id: string; label: string; vendor: string; tier: string };
export type AgentModels = { models: AgentModelOption[]; default_model: string };

/** Models this organization may assign to an assistant. */
export function listAgentModels() {
  return apiRequest<AgentModels>("/agents/models");
}

export function deleteAgent(agentId: string) {
  return apiRequest<void>(`/agents/${agentId}`, { method: "DELETE" });
}

export type ChatMessage = {
  id: string;
  conversation_id: string;
  role: string;
  content: string;
  token_count?: number | null;
  /** Stored extras; grounded replies carry `metadata.sources` citations. */
  metadata?: Record<string, unknown>;
  created_at: string;
};

export type Conversation = { id: string; agent_id: string; title: string | null };

export type SendMessageResult = {
  conversation_id: string;
  title?: string | null;
  user_message?: ChatMessage;
  assistant_message: ChatMessage;
  usage?: Record<string, number>;
  context_used?: number;
  /** Citations for the retrieved context (document, page, section, score). */
  sources?: Citation[];
  /** False when the reply is a fallback because no model produced it. */
  generated?: boolean;
};

export function listProjects() {
  return apiRequest<{ items: Project[]; total: number }>("/projects?limit=100");
}

export function createProject(input: { name: string }) {
  return apiRequest<Project>("/projects", { method: "POST", body: input });
}

export function updateProjectSettings(projectId: string, settings: Record<string, unknown>) {
  return apiRequest<Project>(`/projects/${projectId}`, { method: "PATCH", body: { settings } });
}

export function listAgents(projectId: string) {
  return apiRequest<{ items: Agent[]; total: number }>("/agents?limit=100&sort=-created_at", {
    projectId,
  });
}

export function createAgent(projectId: string, input: AgentInput & { name: string; type: string }) {
  return apiRequest<Agent>("/agents", { method: "POST", body: input, projectId });
}

export function getAgent(agentId: string) {
  return apiRequest<Agent>(`/agents/${agentId}`);
}

export function updateAgent(agentId: string, input: AgentInput, projectId?: string) {
  return apiRequest<Agent>(`/agents/${agentId}`, {
    method: "PUT",
    body: input,
    ...(projectId ? { projectId } : {}),
  });
}

export function createConversation(agentId: string, title: string) {
  return apiRequest<Conversation>("/conversations", {
    method: "POST",
    body: { agent_id: agentId, title },
  });
}

export function sendMessage(conversationId: string, content: string) {
  return apiRequest<SendMessageResult>(`/conversations/${conversationId}/messages`, {
    method: "POST",
    body: { content },
  });
}
