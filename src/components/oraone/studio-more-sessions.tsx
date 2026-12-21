import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import { listSessions, logoutAll, revokeSession, type AuthSession } from "@/lib/api/auth";
import { ErrorNotice, Loading } from "./studio-ui";
import { when } from "@/lib/studio-helpers";
import { simplifyUserAgent } from "@/lib/session-device";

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
    listSessions()
      .then((rows) => {
        setSessions(rows);
        setLoadError("");
      })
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
