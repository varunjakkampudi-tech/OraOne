import { apiRequest } from "./client";

// Team members and invitations belong to the organization, not a workspace.
// Roles are lowercase on the wire: owner, admin, member, viewer.

export const TEAM_ROLES = ["owner", "admin", "member", "viewer"] as const;
export type TeamRole = (typeof TEAM_ROLES)[number];

export type TeamMember = {
  id: string;
  user_id: string;
  email: string;
  full_name: string | null;
  role: TeamRole | string;
  status: string;
  joined_at: string | null;
  last_login_at: string | null;
  is_you: boolean;
};

export type MemberList = { items: TeamMember[]; total: number; limit?: number; offset?: number };

export type Invitation = {
  id: string;
  email: string;
  role: TeamRole | string;
  status: string;
  invited_by: string | null;
  invite_url: string | null;
  expires_at: string;
  created_at: string;
  accepted_at: string | null;
};

export type InvitationList = {
  items: Invitation[];
  total: number;
  limit?: number;
  offset?: number;
};

export type PageParams = { limit?: number; offset?: number };

const PAGE_SIZE = 100;

/**
 * Members are paginated server-side (default page 100, max 200). With no
 * params this pages through every page so existing screens still see the
 * whole team; pass explicit params to fetch a single page.
 */
export async function listMembers(page?: PageParams): Promise<MemberList> {
  if (page) {
    const q = new URLSearchParams({
      limit: String(page.limit ?? PAGE_SIZE),
      offset: String(page.offset ?? 0),
    });
    return apiRequest<MemberList>(`/team/members?${q}`);
  }
  const first = await listMembers({ limit: PAGE_SIZE, offset: 0 });
  const items = [...first.items];
  while (items.length < first.total) {
    const next = await listMembers({ limit: PAGE_SIZE, offset: items.length });
    if (next.items.length === 0) break;
    items.push(...next.items);
  }
  return { items, total: first.total, limit: items.length, offset: 0 };
}

export function changeMemberRole(memberId: string, role: TeamRole) {
  return apiRequest<TeamMember>(`/team/members/${memberId}`, {
    method: "PATCH",
    body: { role },
  });
}

export function removeMember(memberId: string) {
  return apiRequest<unknown>(`/team/members/${memberId}`, { method: "DELETE" });
}

export async function listInvitations(page?: PageParams): Promise<InvitationList> {
  if (page) {
    const q = new URLSearchParams({
      limit: String(page.limit ?? PAGE_SIZE),
      offset: String(page.offset ?? 0),
    });
    return apiRequest<InvitationList>(`/team/invitations?${q}`);
  }
  const first = await listInvitations({ limit: PAGE_SIZE, offset: 0 });
  const items = [...first.items];
  while (items.length < first.total) {
    const next = await listInvitations({ limit: PAGE_SIZE, offset: items.length });
    if (next.items.length === 0) break;
    items.push(...next.items);
  }
  return { items, total: first.total, limit: items.length, offset: 0 };
}

export function createInvitation(input: { email: string; role: TeamRole }) {
  return apiRequest<{ invitation: Invitation; message: string }>("/team/invitations", {
    method: "POST",
    body: input,
  });
}

export function revokeInvitation(invitationId: string) {
  return apiRequest<unknown>(`/team/invitations/${invitationId}`, { method: "DELETE" });
}

export type InvitePreview = {
  valid: boolean;
  organization_name?: string | null;
  email?: string | null;
  role?: string | null;
  status?: string | null;
  reason?: string | null;
};

export type InviteAcceptResult = {
  organization_id: string;
  organization_name: string;
  role: string;
  message: string;
};

/** Check an invitation without accepting it. Requires a signed-in session. */
export function previewInvitation(token: string) {
  return apiRequest<InvitePreview>(`/team/invite/preview?token=${encodeURIComponent(token)}`);
}

/** Accept an invitation for the signed-in account. */
export function acceptInvitation(token: string) {
  return apiRequest<InviteAcceptResult>("/team/invite/accept", {
    method: "POST",
    body: { token },
  });
}
