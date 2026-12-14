import { getApiUrl } from "@/lib/api-config";

export const STUDENT_TOKEN_KEY = "mits_student_token";
export const STUDENT_USER_KEY = "mits_student_user";
export const GUEST_TOKEN_KEY = "mits_guest_token";
export const ACTIVE_CONVERSATION_KEY = "mits_active_conversation_id";
export const LEGACY_SAVED_CHATS_KEY = "mits_saved_conversations";

export interface ConversationSummaryDto {
  id: string;
  title: string;
  summary?: string | null;
  message_count: number;
  created_at: string;
  updated_at: string;
  last_message_at?: string | null;
}

export interface ChatMessageDto {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  metadata?: {
    chat_history_id?: string;
    intent?: string;
    model_used?: string;
    confidence?: number;
    citations?: Array<Record<string, unknown>>;
    auth_url?: string;
  } | null;
  token_count: number;
  sequence_num: number;
  created_at: string;
}

export interface ConversationDetailDto {
  conversation: ConversationSummaryDto;
  messages: ChatMessageDto[];
  guest_token?: string | null;
}

export interface ConversationListDto {
  conversations: ConversationSummaryDto[];
  total: number;
  guest_token?: string | null;
}

export function getAuthHeaders(extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = { ...(extra || {}) };
  if (typeof window !== "undefined") {
    const studentToken = localStorage.getItem(STUDENT_TOKEN_KEY);
    if (studentToken) {
      headers["Authorization"] = `Bearer ${studentToken}`;
    }
    const guestToken = localStorage.getItem(GUEST_TOKEN_KEY);
    if (guestToken) {
      headers["X-Guest-Token"] = guestToken;
    }
  }
  return headers;
}

export function persistGuestTokenFromResponse(
  res?: Response | null,
  bodyToken?: string | null
): void {
  if (typeof window === "undefined") return;
  const headerToken = res?.headers?.get("X-Guest-Token");
  const token = bodyToken || headerToken;
  if (token) {
    localStorage.setItem(GUEST_TOKEN_KEY, token);
  }
}

export function getStoredActiveConversationId(): string | null {
  if (typeof window === "undefined") return null;
  const params = new URLSearchParams(window.location.search);
  const fromUrl =
    params.get("c") || params.get("conversation_id") || params.get("session_id");
  if (fromUrl && fromUrl.trim()) {
    return fromUrl.trim();
  }
  const stored = localStorage.getItem(ACTIVE_CONVERSATION_KEY);
  return stored && stored.trim() ? stored.trim() : null;
}

export function setStoredActiveConversationId(conversationId: string | null): void {
  if (typeof window === "undefined") return;
  if (conversationId) {
    localStorage.setItem(ACTIVE_CONVERSATION_KEY, conversationId);
  } else {
    localStorage.removeItem(ACTIVE_CONVERSATION_KEY);
  }
  try {
    const url = new URL(window.location.href);
    if (conversationId) {
      url.searchParams.set("c", conversationId);
    } else {
      url.searchParams.delete("c");
    }
    window.history.replaceState({}, "", url.pathname + (url.search ? url.search : ""));
  } catch {
    // Ignore history API issues in non-standard environments
  }
}

export function clearLocalAuthAndConversationState(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem(STUDENT_USER_KEY);
  localStorage.removeItem(STUDENT_TOKEN_KEY);
  localStorage.removeItem(GUEST_TOKEN_KEY);
  localStorage.removeItem(ACTIVE_CONVERSATION_KEY);
  localStorage.removeItem(LEGACY_SAVED_CHATS_KEY);
  setStoredActiveConversationId(null);
}

export async function fetchConversations(): Promise<ConversationListDto> {
  const res = await fetch(getApiUrl("/chat/conversations"), {
    method: "GET",
    headers: getAuthHeaders(),
    credentials: "include",
  });
  persistGuestTokenFromResponse(res);
  if (!res.ok) {
    throw new Error(`Failed to fetch conversations (${res.status})`);
  }
  const data: ConversationListDto = await res.json();
  persistGuestTokenFromResponse(res, data.guest_token);
  return data;
}

export async function createConversation(
  title = "New Conversation"
): Promise<ConversationDetailDto> {
  const res = await fetch(getApiUrl("/chat/conversations"), {
    method: "POST",
    headers: getAuthHeaders({ "Content-Type": "application/json" }),
    credentials: "include",
    body: JSON.stringify({ title }),
  });
  if (!res.ok) {
    throw new Error(`Failed to create conversation (${res.status})`);
  }
  const data: ConversationDetailDto = await res.json();
  persistGuestTokenFromResponse(res, data.guest_token);
  return data;
}

export async function fetchConversationDetail(
  conversationId: string
): Promise<ConversationDetailDto> {
  const res = await fetch(getApiUrl(`/chat/conversations/${encodeURIComponent(conversationId)}`), {
    method: "GET",
    headers: getAuthHeaders(),
    credentials: "include",
  });
  if (!res.ok) {
    const err = new Error(`Failed to load conversation (${res.status})`) as Error & { status?: number };
    err.status = res.status;
    throw err;
  }
  const data: ConversationDetailDto = await res.json();
  persistGuestTokenFromResponse(res, data.guest_token);
  return data;
}

export async function renameConversation(
  conversationId: string,
  title: string
): Promise<ConversationSummaryDto> {
  const res = await fetch(getApiUrl(`/chat/conversations/${encodeURIComponent(conversationId)}`), {
    method: "PATCH",
    headers: getAuthHeaders({ "Content-Type": "application/json" }),
    credentials: "include",
    body: JSON.stringify({ title }),
  });
  if (!res.ok) {
    throw new Error(`Failed to rename conversation (${res.status})`);
  }
  return await res.json();
}

export async function deleteConversation(conversationId: string): Promise<void> {
  const res = await fetch(getApiUrl(`/chat/conversations/${encodeURIComponent(conversationId)}`), {
    method: "DELETE",
    headers: getAuthHeaders(),
    credentials: "include",
  });
  if (!res.ok && res.status !== 404) {
    throw new Error(`Failed to delete conversation (${res.status})`);
  }
}

export async function claimGuestConversations(): Promise<number> {
  const res = await fetch(getApiUrl("/chat/conversations/claim"), {
    method: "POST",
    headers: getAuthHeaders(),
    credentials: "include",
  });
  if (!res.ok) return 0;
  const data = await res.json();
  return Number(data?.claimed_conversations || 0);
}
