import { apiRequest } from "./client";

// Passwordless sign-in: an emailed one-time code is exchanged for a session
// cookie. The backend never reveals whether an address already has an account.

export type Me = {
  userId: string;
  email: string;
  name: string;
  role: string;
  platform_role: string;
  plan: string;
  status: string;
};

export type Identity = {
  user: { id: string; email: string; full_name: string | null };
  organization: { id: string; name: string; slug: string; plan: string };
  membership: { organization_id: string; role: string; status: string };
  is_new_user: boolean;
};

export function requestEmailCode(input: {
  email: string;
  name?: string;
  turnstile_token?: string;
}) {
  return apiRequest<{ message: string }>("/auth/email-code/request", {
    method: "POST",
    body: input,
  });
}

/**
 * Bot-check configuration. When `enabled` is false (or the endpoint is absent)
 * no captcha is rendered and forms submit exactly as before.
 */
export type CaptchaConfig = { enabled: boolean; site_key: string | null };

export async function getCaptchaConfig(): Promise<CaptchaConfig> {
  const raw = await apiRequest<{ enabled?: unknown; site_key?: unknown; siteKey?: unknown }>(
    "/auth/captcha-config",
  );
  const siteKey =
    typeof raw?.site_key === "string" && raw.site_key
      ? raw.site_key
      : typeof raw?.siteKey === "string" && raw.siteKey
        ? raw.siteKey
        : null;
  return { enabled: raw?.enabled === true && siteKey !== null, site_key: siteKey };
}

/** Ask for a code at the new address; nothing changes until it is verified. */
export function requestEmailChange(input: { new_email: string; turnstile_token?: string }) {
  return apiRequest<{ message: string }>("/auth/email-change/request", {
    method: "POST",
    body: input,
  });
}

/** Verify the code sent to the new address. Revokes every session. */
export function verifyEmailChange(input: { code: string }) {
  return apiRequest<{ message?: string }>("/auth/email-change/verify", {
    method: "POST",
    body: input,
  });
}

export type AuthSession = {
  id: string;
  created_at: string | null;
  last_seen_at: string | null;
  user_agent: string | null;
  current: boolean;
};

export async function listSessions(): Promise<AuthSession[]> {
  const raw = await apiRequest<AuthSession[] | { items?: AuthSession[]; sessions?: AuthSession[] }>(
    "/auth/sessions",
  );
  if (Array.isArray(raw)) return raw;
  if (Array.isArray(raw?.items)) return raw.items;
  if (Array.isArray(raw?.sessions)) return raw.sessions;
  return [];
}

/** End one session. Revoking the current session signs this device out. */
export function revokeSession(id: string) {
  return apiRequest<{ message?: string }>(`/auth/sessions/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

/** Signup acceptance, sent only when the code creates a new account. */
export type SignupAcceptance = {
  terms_accepted: boolean;
  privacy_accepted: boolean;
  marketing_consent: boolean;
  terms_version: string;
  privacy_version: string;
};

export function verifyEmailCode(
  input: { email: string; code: string } & Partial<SignupAcceptance>,
) {
  return apiRequest<{ token_type: string; expires_in: number }>("/auth/email-code/verify", {
    method: "POST",
    body: input,
  });
}

/**
 * Development-only password sign-in. The backend answers 404 outside development,
 * so this is only ever usable on a local machine with the seeded accounts.
 */
export function devLogin(input: { email: string; password: string }) {
  return apiRequest<{ token_type: string; expires_in: number }>("/auth/dev-login", {
    method: "POST",
    body: input,
  });
}

export function getMe() {
  return apiRequest<Me>("/auth/me");
}

/** Idempotent: provisions the user's organization and default workspace on first call. */
export function getIdentity() {
  return apiRequest<Identity>("/auth/identity");
}

/** Revoke every session for the caller, signing out every device. */
export function logoutAll() {
  return apiRequest<{ message: string }>("/auth/logout-all", { method: "POST", body: {} });
}

export function logout() {
  return apiRequest<{ message: string }>("/auth/logout", { method: "POST", body: {} });
}

/** Signup document versions currently in force. Sign-up sends back exactly these versions. */
export type LegalVersions = {
  terms_version: string;
  privacy_version: string;
  marketing_version: string;
  approved: boolean;
};

export function getLegalVersions() {
  return apiRequest<LegalVersions>("/auth/legal");
}

/** Legal gate status: versions in force plus whether sign-ups may open. */
export type LegalStatus = LegalVersions;

export function getLegalStatus() {
  return getLegalVersions();
}
