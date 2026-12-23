import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import { getMe, type Me } from "@/lib/api/auth";
import { updateProfileName } from "@/lib/api/account";
import { canOpenAdminConsole, useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { GrowthPage } from "./studio-growth-ui";
import { Loading, Notice } from "./studio-ui";
import { AccountDataSection } from "./studio-more-account-data";
import { EmailChangeSection } from "./studio-more-email-change";
import { SessionsSection } from "./studio-more-sessions";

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
      <GrowthPage>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Account</h1>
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
      </GrowthPage>
    </StudioFrame>
  );
}
