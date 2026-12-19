import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { ApiError, messageOf } from "@/lib/api/client";
import {
  getMe,
  listSessions,
  logoutAll,
  requestEmailChange,
  revokeSession,
  verifyEmailChange,
  type AuthSession,
  type Me,
} from "@/lib/api/auth";
import { useTurnstile } from "./use-turnstile";
import {
  deleteAccount,
  exportAccountData,
  updateProfileName,
  type DeleteAccountResult,
} from "@/lib/api/account";
import {
  createApiKey,
  deleteApiKey,
  listApiKeys,
  type ApiKey,
  type ScopeOption,
} from "@/lib/api/api-keys";
import { getAnalyticsOverview, type AnalyticsOverview } from "@/lib/api/analytics";
import { canOpenAdminConsole, useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { ErrorNotice, Loading, Notice } from "./studio-ui";
import { when } from "@/lib/studio-helpers";
import { simplifyUserAgent } from "@/lib/session-device";

// API keys, analytics and account screens under /studio. Each reads from or
// writes to the API; nothing is simulated.

export function ApiKeysPage() {
  const workspace = useStudioWorkspace();
  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [scopes, setScopes] = useState<ScopeOption[]>([]);
  const [name, setName] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [created, setCreated] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load(projectId: string) {
    const list = await listApiKeys(projectId);
    setKeys(list.keys);
    setScopes(list.scopes);
  }

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    load(workspace.id).catch((err) => {
      if (!cancelled) setError(messageOf(err, "Couldn't load API keys."));
    });
    return () => {
      cancelled = true;
    };
  }, [workspace.id]);

  function togglePick(scope: string) {
    setPicked((p) => (p.includes(scope) ? p.filter((s) => s !== scope) : [...p, scope]));
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!workspace.id) return;
    setError("");
    setCreated(null);
    if (name.trim().length < 2) return setError("Name the key with at least 2 characters.");
    if (picked.length === 0) return setError("Choose at least one permission.");
    setBusy(true);
    try {
      const result = await createApiKey(workspace.id, { name: name.trim(), scopes: picked });
      setCreated(result.key);
      setName("");
      setPicked([]);
      await load(workspace.id);
    } catch (err) {
      setError(messageOf(err, "Couldn't create the key."));
    } finally {
      setBusy(false);
    }
  }

  async function revoke(key: ApiKey) {
    if (!workspace.id) return;
    if (!window.confirm(`Revoke "${key.name}"? Apps using it will stop working.`)) return;
    setError("");
    try {
      await deleteApiKey(key.id);
      await load(workspace.id);
    } catch (err) {
      setError(messageOf(err, "Couldn't revoke this key."));
    }
  }

  return (
    <StudioFrame>
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">API keys</h1>
      <p className="mt-2 text-muted-foreground">
        For developers only: a key lets another app connect to OraOne. Most businesses never need
        this page. A key is shown once, when created — treat it like a password.
      </p>
      {workspace.error && (
        <div className="mt-4">
          <Notice kind="error">{workspace.error}</Notice>
        </div>
      )}
      {error && (
        <div className="mt-4">
          <Notice kind="error">{error}</Notice>
        </div>
      )}
      {created && (
        <div className="mt-4">
          <Notice>
            Copy this key now. It won't be shown again: <code className="break-all">{created}</code>
          </Notice>
        </div>
      )}
      {workspace.loaded && !workspace.id && !workspace.error && (
        <p className="mt-6 text-muted-foreground">Create a workspace to issue API keys.</p>
      )}
      {workspace.id && (
        <div className="mt-8 grid gap-6 md:grid-cols-[1fr_1.2fr]">
          <form
            onSubmit={create}
            className="grid content-start gap-3 rounded-xl border border-border bg-card p-5 shadow-sm"
          >
            <h2 className="text-xl font-semibold">Create a key</h2>
            <label htmlFor="key-name" className="text-sm">
              Name
            </label>
            <input
              id="key-name"
              className="rounded-md border border-input bg-background px-3 py-2"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Website integration"
            />
            <fieldset className="grid gap-2">
              <legend className="text-sm">Permissions</legend>
              {scopes.map((s) => (
                <label key={s.scope} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={picked.includes(s.scope)}
                    onChange={() => togglePick(s.scope)}
                  />
                  {s.label} <span className="text-muted-foreground">({s.scope})</span>
                </label>
              ))}
            </fieldset>
            <Button type="submit" disabled={busy}>
              Create key
            </Button>
          </form>
          <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
            <h2 className="text-xl font-semibold">Existing keys</h2>
            {keys === null && !error ? (
              <div className="mt-3">
                <Loading label="Loading keys…" />
              </div>
            ) : keys && keys.length === 0 ? (
              <p className="mt-2 text-sm text-muted-foreground">No keys yet.</p>
            ) : keys ? (
              <ul className="mt-3 grid gap-2">
                {keys.map((k) => (
                  <li
                    key={k.id}
                    className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2"
                  >
                    <span>
                      <strong className="block">{k.name}</strong>
                      <span className="text-sm text-muted-foreground">
                        {k.prefix}… · {k.scopes.length} permission(s) · last used{" "}
                        {when(k.last_used_at)}
                      </span>
                    </span>
                    <Button variant="outline" size="sm" onClick={() => revoke(k)}>
                      Revoke
                    </Button>
                  </li>
                ))}
              </ul>
            ) : null}
          </section>
        </div>
      )}
    </StudioFrame>
  );
}

export function AnalyticsPage() {
  const workspace = useStudioWorkspace();
  const [days, setDays] = useState(30);
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [error, setError] = useState("");

  // Clear a previous load error as soon as the workspace/period changes,
  // adjusting state during render instead of inside the effect below.
  const analyticsKey = `${workspace.id}:${days}`;
  const [errorFor, setErrorFor] = useState(analyticsKey);
  if (errorFor !== analyticsKey) {
    setErrorFor(analyticsKey);
    setError("");
  }

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    getAnalyticsOverview(workspace.id, days)
      .then((d) => {
        if (!cancelled) setData(d);
      })
      .catch((err) => {
        if (!cancelled) setError(messageOf(err, "Couldn't load analytics."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, days]);

  const totals = data
    ? ([
        ["Conversations", data.totals.conversations],
        ["Messages", data.totals.messages],
        ["Agents", data.totals.agents],
        ["Documents", data.totals.documents],
        ["Qualified", data.totals.qualified_conversations],
        ["Conversion", `${data.totals.conversion_rate}%`],
      ] as const)
    : [];

  return (
    <StudioFrame>
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Analytics</h1>
      <p className="mt-2 text-muted-foreground">
        Activity for this workspace over the selected period.
      </p>
      {workspace.error && (
        <div className="mt-4">
          <Notice kind="error">{workspace.error}</Notice>
        </div>
      )}
      {error && (
        <div className="mt-4">
          <Notice kind="error">{error}</Notice>
        </div>
      )}
      {workspace.loaded && !workspace.id && !workspace.error && (
        <p className="mt-6 text-muted-foreground">Create a workspace to see analytics.</p>
      )}
      {workspace.id && (
        <div className="mt-6 flex items-center gap-2">
          <label htmlFor="range" className="text-sm">
            Period
          </label>
          <select
            id="range"
            className="rounded-md border border-input bg-background px-3 py-2"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        </div>
      )}
      {workspace.id && !data && !error && (
        <div className="mt-6">
          <Loading label="Loading analytics…" />
        </div>
      )}
      {data && (
        <>
          <dl className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label="Totals">
            {totals.map(([label, value]) => (
              <div key={label} className="rounded-lg border border-border bg-card p-4 shadow-sm">
                <dt className="text-sm text-muted-foreground">{label}</dt>
                <dd className="mt-1 text-2xl font-semibold">{value}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-6 grid gap-6 md:grid-cols-2">
            <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
              <h2 className="text-xl font-semibold">Conversations by status</h2>
              <ul className="mt-3 grid gap-1 text-sm">
                {Object.entries(data.breakdowns.conversations_by_status).map(([k, v]) => (
                  <li key={k} className="flex justify-between">
                    <span>{k}</span>
                    <span>{v}</span>
                  </li>
                ))}
                {Object.keys(data.breakdowns.conversations_by_status).length === 0 && (
                  <li className="text-muted-foreground">No conversations in this period.</li>
                )}
              </ul>
            </section>
            <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
              <h2 className="text-xl font-semibold">Top assistants</h2>
              <ul className="mt-3 grid gap-1 text-sm">
                {data.top_agents.map((a) => (
                  <li key={a.agent_id} className="flex justify-between">
                    <span>{a.name}</span>
                    <span>{a.conversations}</span>
                  </li>
                ))}
                {data.top_agents.length === 0 && (
                  <li className="text-muted-foreground">No assistant activity yet.</li>
                )}
              </ul>
            </section>
          </div>
        </>
      )}
    </StudioFrame>
  );
}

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

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/**
 * Change the account email: a code is emailed to the new address and only
 * verifying it applies the change. The backend revokes every session on
 * verify, so success signs this device out too and returns to sign-in.
 */
export function EmailChangeSection({
  currentEmail,
  onSignedOut,
}: {
  currentEmail: string;
  onSignedOut: () => void;
}) {
  const [step, setStep] = useState<"email" | "code" | "done">("email");
  const [newEmail, setNewEmail] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const turnstile = useTurnstile("email-change");
  const field =
    "rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring";

  useEffect(() => {
    if (step !== "done") return;
    const timer = setTimeout(onSignedOut, 3000);
    return () => clearTimeout(timer);
  }, [step, onSignedOut]);

  async function requestCode(e: FormEvent) {
    e.preventDefault();
    setError("");
    const target = newEmail.trim();
    if (!EMAIL_PATTERN.test(target)) return setError("Enter a valid new email address.");
    if (target.toLowerCase() === currentEmail.trim().toLowerCase())
      return setError("That is already your account email. Enter a different address.");
    if (turnstile.guardMessage) return setError(turnstile.guardMessage);
    setBusy(true);
    try {
      await requestEmailChange({
        new_email: target,
        ...(turnstile.token ? { turnstile_token: turnstile.token } : {}),
      });
      setNewEmail(target);
      setCode("");
      setStep("code");
      turnstile.reset();
    } catch (err) {
      turnstile.reset();
      setError(messageOf(err, "Couldn't send a code to the new address. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  async function verify(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!/^\d{6}$/.test(code.trim())) return setError("Enter the 6-digit code from your email.");
    setBusy(true);
    try {
      await verifyEmailChange({ code: code.trim() });
      setStep("done");
    } catch (err) {
      setError(
        messageOf(err, "That code is invalid or has expired. Request a new code and try again."),
      );
      setBusy(false);
    }
  }

  return (
    <section
      aria-labelledby="acc-email-change-heading"
      className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-sm"
    >
      <h2 id="acc-email-change-heading" className="text-xl font-semibold">
        Change email
      </h2>
      {step === "done" ? (
        <div className="grid gap-3">
          <Notice>
            Your email has been changed to {newEmail}. For your security you have been signed out
            everywhere, including this device. Sign in with your new email address.
          </Notice>
          <Button type="button" className="justify-self-start" onClick={onSignedOut}>
            Go to sign-in
          </Button>
        </div>
      ) : step === "email" ? (
        <form onSubmit={requestCode} className="grid gap-3">
          <p className="text-sm text-muted-foreground">
            We email a one-time code to the new address. Your email only changes after you enter
            that code, and changing it signs out every session.
          </p>
          <label htmlFor="acc-new-email" className="text-sm font-medium">
            New email address
          </label>
          <input
            id="acc-new-email"
            type="email"
            autoComplete="email"
            className={field}
            value={newEmail}
            onChange={(e) => setNewEmail(e.target.value)}
            placeholder="you@company.com"
            aria-invalid={Boolean(error)}
          />
          {turnstile.element}
          {error && <Notice kind="error">{error}</Notice>}
          <Button type="submit" disabled={busy} className="justify-self-start">
            {busy ? "Sending code…" : "Email me a code"}
          </Button>
        </form>
      ) : (
        <form onSubmit={verify} className="grid gap-3">
          <p role="status" className="text-sm text-muted-foreground">
            If <strong className="text-foreground">{newEmail}</strong> can receive mail, a code is
            on its way. Enter it to confirm the change. This signs out every session, including this
            one.
          </p>
          <label htmlFor="acc-email-code" className="text-sm font-medium">
            Code sent to your new email
          </label>
          <input
            id="acc-email-code"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={8}
            className={`${field} max-w-56 text-center text-lg font-semibold tracking-[0.35em]`}
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            placeholder="6-digit code"
            aria-invalid={Boolean(error)}
          />
          {error && <Notice kind="error">{error}</Notice>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={busy}>
              {busy ? "Verifying…" : "Verify and change email"}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={busy}
              onClick={() => {
                setStep("email");
                setCode("");
                setError("");
              }}
            >
              Use a different email
            </Button>
          </div>
        </form>
      )}
    </section>
  );
}

/**
 * Active sessions for the account, with per-session revoke and the
 * sign-out-everywhere control. Load failures degrade to an honest error with
 * retry; the sign-out-everywhere control stays available either way.
 */
export function SessionsSection({ onSignedOut }: { onSignedOut: () => void }) {
  const [sessions, setSessions] = useState<AuthSession[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [status, setStatus] = useState("");
  const [confirmRevokeId, setConfirmRevokeId] = useState<string | null>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [confirmSignOutAll, setConfirmSignOutAll] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  const load = useCallback(() => {
    setLoadError("");
    listSessions()
      .then(setSessions)
      .catch((err) =>
        setLoadError(messageOf(err, "Couldn't load your sessions. Please try again.")),
      );
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function revoke(session: AuthSession) {
    setActionError("");
    setStatus("");
    setRevokingId(session.id);
    try {
      await revokeSession(session.id);
      if (session.current) {
        onSignedOut();
        return;
      }
      setSessions((current) => (current ?? []).filter((item) => item.id !== session.id));
      setConfirmRevokeId(null);
      setStatus("That session has been signed out.");
    } catch (err) {
      setActionError(messageOf(err, "Couldn't sign out that session. Please try again."));
    } finally {
      setRevokingId(null);
    }
  }

  async function signOutEverywhere() {
    setSigningOut(true);
    setActionError("");
    try {
      await logoutAll();
      onSignedOut();
    } catch (err) {
      setActionError(
        messageOf(err, "Couldn't sign out other sessions. You are still signed in here."),
      );
      setSigningOut(false);
      setConfirmSignOutAll(false);
    }
  }

  return (
    <section
      aria-labelledby="acc-sessions-heading"
      className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-sm"
    >
      <h2 id="acc-sessions-heading" className="text-xl font-semibold">
        Sessions
      </h2>
      <p className="text-sm text-muted-foreground">
        OraOne signs you in with an emailed code, so there is no password to change. These are the
        devices currently signed in to your account. Sign out any you do not recognise.
      </p>
      {loadError ? (
        <ErrorNotice message={loadError} onRetry={load} />
      ) : sessions === null ? (
        <Loading label="Loading sessions…" />
      ) : sessions.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No active sessions were returned for this account.
        </p>
      ) : (
        <ul className="grid gap-2">
          {sessions.map((session) => (
            <li key={session.id} className="grid gap-2 rounded-lg border border-border px-3.5 py-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="flex flex-wrap items-center gap-2 font-medium">
                  {simplifyUserAgent(session.user_agent)}
                  {session.current && (
                    <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">
                      Current
                    </span>
                  )}
                </span>
                {confirmRevokeId !== session.id && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setConfirmRevokeId(session.id);
                      setActionError("");
                      setStatus("");
                    }}
                  >
                    Sign out
                  </Button>
                )}
              </div>
              <p className="text-sm text-muted-foreground">
                Signed in {when(session.created_at)} · Last active {when(session.last_seen_at)}
              </p>
              {confirmRevokeId === session.id && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium">
                    {session.current
                      ? "Sign out this device? You will need a new code to sign back in."
                      : "Sign out this session?"}
                  </span>
                  <Button
                    type="button"
                    variant="destructive"
                    size="sm"
                    disabled={revokingId === session.id}
                    onClick={() => revoke(session)}
                  >
                    {revokingId === session.id ? "Signing out…" : "Yes, sign out"}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={revokingId === session.id}
                    onClick={() => setConfirmRevokeId(null)}
                  >
                    Keep session
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {status && (
        <p role="status" className="text-sm">
          {status}
        </p>
      )}
      <div className="border-t border-border pt-3">
        {confirmSignOutAll ? (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">Sign out everywhere, including this device?</span>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={signingOut}
              onClick={signOutEverywhere}
            >
              Yes, sign out everywhere
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={signingOut}
              onClick={() => setConfirmSignOutAll(false)}
            >
              Stay signed in
            </Button>
          </div>
        ) : (
          <Button
            type="button"
            variant="outline"
            className="justify-self-start"
            onClick={() => setConfirmSignOutAll(true)}
          >
            Sign out everywhere
          </Button>
        )}
      </div>
      {actionError && (
        <p role="alert" className="text-sm font-medium text-destructive">
          {actionError}
        </p>
      )}
    </section>
  );
}

export function AccountPage() {
  const navigate = useNavigate();
  const goToSignIn = useCallback(
    () => navigate({ to: "/auth/sign-in", replace: true }),
    [navigate],
  );
  const workspace = useStudioWorkspace();
  const [me, setMe] = useState<Me | null>(null);
  const [name, setName] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [accountDeleted, setAccountDeleted] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getMe()
      .then((m) => {
        if (!cancelled) {
          setMe(m);
          setName(m.name);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(messageOf(err, "Couldn't load your account."));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function save(e: FormEvent) {
    e.preventDefault();
    setStatus("");
    setError("");
    if (name.trim().length < 1) return setError("Enter your name.");
    setBusy(true);
    try {
      const updated = await updateProfileName(name.trim());
      setMe(updated);
      setName(updated.name);
      setStatus("Saved.");
    } catch (err) {
      setError(messageOf(err, "Couldn't save your name."));
    } finally {
      setBusy(false);
    }
  }

  const field =
    "rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring";
  return (
    <StudioFrame>
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Your account</h1>
      <p className="mt-2 max-w-2xl text-muted-foreground">
        Profile, sessions and account controls for the signed-in account
        {workspace.name ? (
          <>
            {" "}
            in workspace <strong className="text-foreground">{workspace.name}</strong>
          </>
        ) : null}
        .
      </p>
      {error && (
        <div className="mt-4">
          <Notice kind="error">{error}</Notice>
        </div>
      )}
      {!me && !error && (
        <div className="mt-6">
          <Loading label="Loading account…" />
        </div>
      )}
      {me && (
        <div className="mt-6 grid max-w-2xl gap-6">
          {!accountDeleted && (
            <form
              key="profile"
              onSubmit={save}
              className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-sm"
            >
              <h2 className="text-xl font-semibold">Profile</h2>
              <label htmlFor="acc-email" className="text-sm font-medium">
                Email
              </label>
              <input
                id="acc-email"
                className={`${field} bg-muted`}
                value={me.email}
                readOnly
                aria-describedby="acc-email-hint"
              />
              <p id="acc-email-hint" className="text-sm text-muted-foreground">
                Sign-in codes go to this address. To use a different address, use Change email
                below.
              </p>
              <label htmlFor="acc-name" className="text-sm font-medium">
                Full name
              </label>
              <input
                id="acc-name"
                className={field}
                value={name}
                maxLength={120}
                onChange={(e) => setName(e.target.value)}
                placeholder="Your full name"
              />
              <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
                <div>
                  <dt className="text-muted-foreground">Workspace role</dt>
                  <dd className="font-medium capitalize">{me.role}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Plan</dt>
                  <dd className="font-medium capitalize">{me.plan}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Account status</dt>
                  <dd className="font-medium capitalize">{me.status}</dd>
                </div>
              </dl>
              {canOpenAdminConsole(me.platform_role) && (
                <p className="text-sm">
                  This account has platform admin access.{" "}
                  <Link to="/admin" className="font-medium underline">
                    Open the admin console
                  </Link>
                  .
                </p>
              )}
              <Button type="submit" disabled={busy} className="justify-self-start">
                Save
              </Button>
              {status && (
                <p role="status" className="text-sm">
                  {status}
                </p>
              )}
            </form>
          )}

          {!accountDeleted && (
            <EmailChangeSection
              key="email-change"
              currentEmail={me.email}
              onSignedOut={goToSignIn}
            />
          )}

          {!accountDeleted && <SessionsSection key="sessions" onSignedOut={goToSignIn} />}

          <AccountDataSection
            key="data"
            email={me.email}
            onDeleted={() => setAccountDeleted(true)}
          />
        </div>
      )}
    </StudioFrame>
  );
}
