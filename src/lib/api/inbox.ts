import { apiDownload, apiRequest } from "./client";

// Conversations are scoped to the organization. Each row is one chat thread
// with an assistant (agent).

export type ConversationSummary = {
  id: string;
  agent_id: string;
  /** Optional: the channel the conversation came from (e.g. "chat", "whatsapp"). Missing means website. */
  channel?: string | null;
  title: string | null;
  status: string;
  created_at: string;
  updated_at: string;
  last_message_at: string | null;
  is_archived: boolean;
  /** Teammate responsible for follow-up; null/missing means not assigned. */
  assigned_to?: string | null;
};

export type Message = {
  id: string;
  conversation_id: string;
  role: string;
  content: string;
  token_count?: number | null;
  /** Stored extras; grounded assistant replies carry `metadata.sources`. */
  metadata?: Record<string, unknown>;
  created_at: string;
};

export function listConversations(limit = 100, query?: string) {
  const search = query?.trim() ? `&q=${encodeURIComponent(query.trim())}` : "";
  return apiRequest<ConversationSummary[]>(`/conversations?limit=${limit}&sort=recent${search}`);
}

export type InboxReplyResult = {
  message_id: string;
  /** delivered | sent | not_configured | failed — never claim more than this. */
  delivery: string;
  reason?: string | null;
};

/** Reply as the team; the reply is stored first, then delivered on the channel. */
export function replyToConversation(projectId: string, conversationId: string, text: string) {
  return apiRequest<InboxReplyResult>(`/inbox/conversations/${conversationId}/replies`, {
    method: "POST",
    body: { text },
    projectId,
  });
}

export function updateConversationStatus(conversationId: string, status: string) {
  return apiRequest<ConversationSummary>(`/conversations/${conversationId}`, {
    method: "PATCH",
    body: { status },
  });
}

export function getConversation(conversationId: string) {
  return apiRequest<ConversationSummary>(`/conversations/${conversationId}`);
}

export function listMessages(conversationId: string) {
  return apiRequest<Message[]>(`/conversations/${conversationId}/messages?limit=500`);
}

export type ConversationExportFormat = "markdown" | "json";

/**
 * Downloads the transcript the backend renders (GET
 * /conversations/{id}/export). Owner-scoped like the rest of this surface:
 * a conversation the caller does not own answers 404.
 */
export function exportConversation(conversationId: string, format: ConversationExportFormat) {
  return apiDownload(`/conversations/${conversationId}/export?format=${format}`);
}

/**
 * Assigns the conversation to a teammate, or unassigns with null
 * (POST /conversations/{id}/assign). Owner-scoped like the rest of this
 * surface; the backend rejects an assignee who is not an active member of
 * the organization with 422.
 */
export function assignConversation(conversationId: string, userId: string | null) {
  return apiRequest<ConversationSummary>(`/conversations/${conversationId}/assign`, {
    method: "POST",
    body: { user_id: userId },
  });
}

/** Soft-deletes the conversation (DELETE /conversations/{id}, 204). */
export function deleteConversation(conversationId: string) {
  return apiRequest<void>(`/conversations/${conversationId}`, { method: "DELETE" });
}
