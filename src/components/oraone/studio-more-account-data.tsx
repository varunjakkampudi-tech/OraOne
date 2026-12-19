import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { ApiError, messageOf } from "@/lib/api/client";
import { deleteAccount, exportAccountData, type DeleteAccountResult } from "@/lib/api/account";
import { Notice } from "./studio-ui";

/**
 * Self-serve account data controls: JSON export download and confirmed
 * account deletion, wired to GET /api/auth/account/export and
 * DELETE /api/auth/account. Copy states the backend's real scope and
 * retention behaviour — no hard-erasure claim.
 */
export function AccountDataSection({
  email,
  onDeleted,
}: {
  email: string;
  onDeleted?: () => void;
}) {
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  const [exportStatus, setExportStatus] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [confirmEmail, setConfirmEmail] = useState("");
  const [confirmWord, setConfirmWord] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [deleteBlocked, setDeleteBlocked] = useState(false);
  const [deleted, setDeleted] = useState<DeleteAccountResult | null>(null);

  const field =
    "rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring";
  const emailMatches = confirmEmail.trim().toLowerCase() === email.trim().toLowerCase();
  const canDelete = emailMatches && confirmWord === "DELETE" && !deleting;

  async function downloadExport() {
    setExportError("");
    setExportStatus("");
    setExporting(true);
    try {
      const data = await exportAccountData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "oraone-account-export.json";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setExportStatus("Your account export has downloaded as oraone-account-export.json.");
    } catch (err) {
      setExportError(messageOf(err, "Couldn't prepare your export. Please try again."));
    } finally {
      setExporting(false);
    }
  }

  async function confirmDelete(e: FormEvent) {
    e.preventDefault();
    if (!canDelete) return;
    setDeleteError("");
    setDeleteBlocked(false);
    setDeleting(true);
    try {
      const result = await deleteAccount(confirmEmail.trim());
      setDeleted(result);
      onDeleted?.();
    } catch (err) {
      // 409 means a real blocker (workspace with other active members, or
      // last platform super-admin); the backend message says what to do first.
      setDeleteBlocked(err instanceof ApiError && err.status === 409);
      setDeleteError(messageOf(err, "Couldn't delete your account. Please try again."));
      setDeleting(false);
    }
  }

  return (
    <section
      aria-labelledby="acc-data-heading"
      className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-sm"
    >
      <h2 id="acc-data-heading" className="text-xl font-semibold">
        Your data
      </h2>
      {deleted ? (
        <div className="grid gap-3">
          <Notice>
            {deleted.message} {deleted.retention_note}
          </Notice>
          <p className="text-sm text-muted-foreground">
            Workspaces deleted: {deleted.organizations_deleted} · Memberships removed:{" "}
            {deleted.memberships_removed} · API keys revoked: {deleted.api_keys_revoked} ·
            Invitations revoked: {deleted.invitations_revoked}. Every session has been signed out.
          </p>
          <Button asChild className="justify-self-start">
            <a href="/auth/sign-in">Go to sign-in</a>
          </Button>
        </div>
      ) : (
        <>
          <div className="grid gap-1">
            <h3 className="text-base font-semibold">Export your data</h3>
            <p className="text-sm text-muted-foreground">
              Download a JSON file with your account profile, your recorded signup consents, and the
              workspaces and projects you belong to. It never includes secrets (password hash,
              session tokens, API keys or provider credentials), other members' personal data, or
              workspace content such as conversations, leads and knowledge documents — the file
              states its own scope and exclusions.
            </p>
            <Button
              type="button"
              variant="outline"
              className="mt-1 justify-self-start"
              disabled={exporting}
              onClick={downloadExport}
            >
              {exporting ? "Preparing export…" : "Download my data (JSON)"}
            </Button>
            {exportStatus && (
              <p role="status" className="text-sm">
                {exportStatus}
              </p>
            )}
            {exportError && (
              <div className="mt-1">
                <Notice kind="error">{exportError}</Notice>
              </div>
            )}
          </div>
          <div className="grid gap-1 border-t border-border pt-3">
            <h3 className="text-base font-semibold">Delete your account</h3>
            <p className="text-sm text-muted-foreground">
              Deleting removes your sign-in identity and revokes every session. Workspaces only you
              belong to are deleted and become inaccessible, your memberships are removed, and API
              keys and pending invitations tied to you are revoked. Signup-consent and audit records
              are retained without your name or email; permanent erasure of retained records and
              backups follows the retention policy, so this is not a claim that every copy is
              hard-erased instantly.
            </p>
            <p className="text-sm text-muted-foreground">
              Deletion is refused while you own a workspace with other active members, or while you
              are the only active platform super-admin — transfer ownership, remove the other
              members, or appoint another super-admin first.
            </p>
            {deleteOpen ? (
              <form onSubmit={confirmDelete} className="mt-2 grid gap-3">
                <label htmlFor="acc-delete-email" className="text-sm font-medium">
                  Type your account email to confirm
                </label>
                <input
                  id="acc-delete-email"
                  type="email"
                  autoComplete="off"
                  className={field}
                  value={confirmEmail}
                  onChange={(e) => setConfirmEmail(e.target.value)}
                  placeholder="Your account email"
                  aria-describedby="acc-delete-hint"
                />
                <label htmlFor="acc-delete-word" className="text-sm font-medium">
                  Type DELETE to confirm
                </label>
                <input
                  id="acc-delete-word"
                  autoComplete="off"
                  className={field}
                  value={confirmWord}
                  onChange={(e) => setConfirmWord(e.target.value)}
                  placeholder="DELETE"
                  aria-describedby="acc-delete-hint"
                />
                <p id="acc-delete-hint" className="text-sm text-muted-foreground">
                  Both must match exactly before the delete button works. This cannot be undone from
                  here.
                </p>
                {deleteError && (
                  <Notice kind="error">
                    {deleteBlocked ? `Deletion blocked: ${deleteError}` : deleteError}
                  </Notice>
                )}
                <div className="flex flex-wrap gap-2">
                  <Button type="submit" variant="destructive" disabled={!canDelete}>
                    {deleting ? "Deleting…" : "Delete my account"}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={deleting}
                    onClick={() => {
                      setDeleteOpen(false);
                      setConfirmEmail("");
                      setConfirmWord("");
                      setDeleteError("");
                      setDeleteBlocked(false);
                    }}
                  >
                    Keep my account
                  </Button>
                </div>
              </form>
            ) : (
              <Button
                type="button"
                variant="outline"
                className="mt-1 justify-self-start"
                onClick={() => setDeleteOpen(true)}
              >
                Delete my account…
              </Button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
