import { apiRequest } from "./client";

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
