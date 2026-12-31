// Legal versions and recorded signup consent for platform administrators.
// The server returns aggregates only: current document version stamps and
// per-version granted/declined counts. No account identities are included,
// and accounts created before consent recording began are not counted.

import { apiRequest } from "./client";

export type AdminLegalDocumentVersion = {
  version: string;
  is_current: boolean;
  granted: number;
  declined: number;
  first_recorded_at: string | null;
  last_recorded_at: string | null;
};

export type AdminLegalDocument = {
  document: string;
  label: string;
  path: string | null;
  current_version: string;
  current_version_approved: boolean;
  required_at_signup: boolean;
  recorded_accounts: number;
  granted: number;
  declined: number;
  on_current_version: number;
  on_older_versions: number;
  versions: AdminLegalDocumentVersion[];
};

export type AdminLegalOverview = {
  generated_at: string;
  versions_approved: boolean;
  accounts_with_consent_records: number;
  documents: AdminLegalDocument[];
  notes: string[];
};

export function getAdminLegalOverview(): Promise<AdminLegalOverview> {
  return apiRequest<AdminLegalOverview>("/super-admin/legal");
}
