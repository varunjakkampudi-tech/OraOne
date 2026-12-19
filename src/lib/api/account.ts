import { apiRequest } from "./client";
import type { Me } from "./auth";

/** Updates the signed-in user's display name. */
export function updateProfileName(fullName: string) {
  return apiRequest<Me>("/auth/profile", { method: "PATCH", body: { full_name: fullName } });
}

/** The caller's own account data export (scope/exclusions stated in the payload). */
export type AccountExport = {
  format_version: number;
  exported_at: string;
  account: {
    id: string;
    email: string;
    full_name: string | null;
    avatar_url: string | null;
    role: string;
    status: string;
    is_email_verified: boolean;
    created_at: string | null;
    last_login_at: string | null;
  };
  signup_consents: {
    document: string;
    version: string;
    granted: boolean;
    recorded_at: string;
  }[];
  organizations: {
    id: string;
    name: string;
    slug: string;
    plan: string;
    is_owner: boolean;
    membership_role: string;
    membership_status: string;
    joined_at: string | null;
    created_at: string | null;
    projects: {
      id: string;
      name: string;
      slug: string;
      status: string;
      is_default: boolean;
      created_at: string | null;
    }[];
  }[];
  scope: string[];
  excluded: string[];
};

/** Downloads the signed-in user's own account export as JSON. */
export function exportAccountData() {
  return apiRequest<AccountExport>("/auth/account/export");
}

export type DeleteAccountResult = {
  message: string;
  deleted_at: string;
  organizations_deleted: number;
  memberships_removed: number;
  api_keys_revoked: number;
  invitations_revoked: number;
  retention_note: string;
};

/**
 * Deletes the signed-in user's own account. The backend requires the account
 * email re-typed plus the word DELETE, and refuses while the caller owns a
 * workspace with other active members.
 */
export function deleteAccount(confirmEmail: string) {
  return apiRequest<DeleteAccountResult>("/auth/account", {
    method: "DELETE",
    body: { confirm_email: confirmEmail, confirmation: "DELETE" },
  });
}
