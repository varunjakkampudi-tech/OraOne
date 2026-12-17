import { useEffect, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowRight,
  ArrowUpRight,
  Check,
  Loader2,
  LockKeyhole,
  Mail,
  ShieldCheck,
  TriangleAlert,
  Users,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError, apiRequest, messageOf } from "@/lib/api/client";
import { Brand } from "./shell";
import { EmailCodeForm } from "./email-code";
import { DevSignIn } from "./dev-sign-in";

// Auth screens. Sign-in and sign-up are passwordless (emailed one-time code);
// sign-up stays closed until the legal documents are approved, which the
// email-code form reads from the server and states plainly. The invitation
// screen talks to the real team-invite endpoints. Every other mode is an
// honest explanation with a way back — no fake forms, no simulated success.

const descriptions: Record<string, { title: string; text: string; action: string }> = {
  "sign-in": {
    title: "Welcome back",
    text: "Sign in with a one-time code sent to your email. No password needed.",
    action: "Sign in",
  },
  "sign-up": {
    title: "Create your OraOne account",
    text: "Create your account using a one-time email code.",
    action: "Create account",
  },
  "verify-email": {
    title: "Verify your email",
    text: "OraOne verifies your email with the same one-time code used to sign in. Request a code on the sign-in page and enter it there.",
    action: "Go to sign in",
  },
  mfa: {
    title: "A little extra security",
    text: "OraOne does not use a separate authenticator step yet. Your emailed one-time code is the sign-in check.",
    action: "Go to sign in",
  },
  callback: {
    title: "Sign-in connection unavailable",
    text: "OraOne does not sign you in through an external provider callback. Use the emailed one-time code instead.",
    action: "Return to sign in",
  },
  invitation: {
    title: "You’re invited to OraOne",
    text: "Review the invitation, then accept it to join the workspace. You must be signed in with the invited email address.",
    action: "Review invitation",
  },
  "session-expired": {
    title: "Your session has expired",
    text: "Sign in again with a fresh email code to return to your workspace.",
    action: "Sign in again",
  },
  error: {
    title: "We couldn’t complete sign-in",
    text: "Something interrupted sign-in and no session was created. Try again, or visit the help center.",
    action: "Return to sign in",
  },
};

type InvitePreview = {
  valid: boolean;
  organization_name?: string | null;
  email?: string | null;
  role?: string | null;
  status?: string | null;
  reason?: string | null;
};

type InviteAccept = {
  organization_id: string;
  organization_name: string;
  role: string;
  message: string;
};

/** Token from ?token=…, or the last path segment of a pasted invite link. */
export function inviteTokenFrom(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return "";
  try {
    const url = new URL(trimmed);
    const fromQuery = url.searchParams.get("token");
    if (fromQuery) return fromQuery;
    return url.pathname.split("/").filter(Boolean).at(-1) ?? "";
  } catch {
    return trimmed;
  }
}

function InvitationPanel() {
  const navigate = useNavigate();
  const [token, setToken] = useState("");
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [accepted, setAccepted] = useState<InviteAccept | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [needsSignIn, setNeedsSignIn] = useState(false);

  useEffect(() => {
    const fromUrl = new URLSearchParams(window.location.search).get("token");
    if (fromUrl) setToken(fromUrl);
  }, []);

  async function review(e: React.FormEvent) {
    e.preventDefault();
    const value = inviteTokenFrom(token);
    if (!value) {
      setError("Paste the invitation link or code from your email.");
      return;
    }
    setBusy(true);
    setError("");
    setNeedsSignIn(false);
    setPreview(null);
    try {
      const result = await apiRequest<InvitePreview>(
        `/team/invite/preview?token=${encodeURIComponent(value)}`,
      );
      setPreview(result);
      if (!result.valid) {
        setError(
          result.reason ?? "This invitation is not valid. It may have expired or been revoked.",
        );
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setNeedsSignIn(true);
        setError("Sign in first, then open this invitation again. Nothing was accepted yet.");
      } else {
        setError(messageOf(err, "The invitation couldn't be checked. Please try again."));
      }
    } finally {
      setBusy(false);
    }
  }

  async function accept() {
    const value = inviteTokenFrom(token);
    if (!value || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await apiRequest<InviteAccept>("/team/invite/accept", {
        method: "POST",
        body: { token: value },
      });
      setAccepted(result);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setNeedsSignIn(true);
        setError("Your session ended. Sign in again, then accept the invitation.");
      } else {
        setError(messageOf(err, "The invitation couldn't be accepted. Nothing was changed."));
      }
    } finally {
      setBusy(false);
    }
  }

  if (accepted) {
    return (
      <div className="grid gap-4">
        <p
          className="flex items-start gap-2 rounded-lg border border-border bg-muted px-4 py-3 text-sm"
          role="status"
        >
          <Check className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {accepted.message}
        </p>
        <Button
          type="button"
          className="w-full"
          onClick={() => navigate({ to: "/studio", replace: true })}
        >
          Open your workspace
          <ArrowRight aria-hidden="true" />
        </Button>
      </div>
    );
  }

  const signInHref = `/auth/sign-in?redirect=${encodeURIComponent(
    `/auth/invitation${token ? `?token=${encodeURIComponent(inviteTokenFrom(token))}` : ""}`,
  )}`;
  return (
    <form onSubmit={review} className="grid gap-4" noValidate>
      <div className="grid gap-1.5">
        <label htmlFor="invite-token" className="text-sm font-medium">
          Invitation link or code
        </label>
        <input
          id="invite-token"
          className="rounded-md border border-input bg-background px-3 py-2.5 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring"
          value={token}
          onChange={(e) => {
            setToken(e.target.value);
            setPreview(null);
            setError("");
          }}
          placeholder="Paste the link from your invitation email"
          autoComplete="off"
          aria-invalid={Boolean(error)}
          aria-describedby={error ? "invite-error" : "invite-hint"}
        />
        <p id="invite-hint" className="text-sm text-muted-foreground">
          Checking an invitation does not accept it. You confirm on the next step.
        </p>
      </div>
      {preview?.valid && (
        <div
          className="grid gap-1 rounded-lg border border-border bg-muted px-4 py-3 text-sm"
          role="status"
        >
          <p>
            Join <strong>{preview.organization_name ?? "the workspace"}</strong>
            {preview.role ? (
              <>
                {" "}
                as <strong className="capitalize">{preview.role}</strong>
              </>
            ) : null}
            .
          </p>
          {preview.email && (
            <p className="text-muted-foreground">
              Invitation sent to {preview.email}. Sign in with that address to accept.
            </p>
          )}
        </div>
      )}
      {error && (
        <p id="invite-error" role="alert" className="text-sm font-medium text-destructive">
          {error}
        </p>
      )}
      {needsSignIn ? (
        <Button asChild className="w-full">
          <a href={signInHref}>
            Sign in to continue
            <ArrowRight aria-hidden="true" />
          </a>
        </Button>
      ) : preview?.valid ? (
        <Button type="button" className="w-full" disabled={busy} onClick={accept}>
          {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          Accept invitation
          <ArrowRight aria-hidden="true" />
        </Button>
      ) : (
        <Button type="submit" className="w-full" disabled={busy}>
          {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          Check invitation
          <ArrowRight aria-hidden="true" />
        </Button>
      )}
    </form>
  );
}

export function AuthPage({ title, pagePath }: { title: string; pagePath: string }) {
  const mode = pagePath.split("/").at(-1) || "sign-in";
  const content = descriptions[mode] || {
    title,
    text: "Continue with your OraOne account.",
    action: "Continue",
  };
  const isCodeMode = mode === "sign-in" || mode === "sign-up";
  return (
    <div className="grid min-h-dvh bg-background text-foreground lg:grid-cols-[1.05fr_1fr]">
      <a
        href="#auth-main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-primary focus:px-4 focus:py-2 focus:font-medium focus:text-primary-foreground focus:outline-none"
      >
        Skip to sign-in form
      </a>
      <aside
        aria-label="OraOne workspace"
        className="relative hidden flex-col justify-between gap-10 overflow-hidden bg-foreground p-10 text-background lg:flex xl:p-14"
      >
        <Link
          to="/"
          aria-label="OraOne home"
          className="w-fit rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Brand />
        </Link>
        <div className="grid max-w-xl gap-5">
          <span className="text-xs font-semibold tracking-[0.18em] uppercase opacity-70">
            Your OraOne workspace
          </span>
          <h2 className="text-4xl leading-tight font-semibold tracking-tight xl:text-5xl">
            More context.
            <br />
            Better conversations.
          </h2>
          <p className="max-w-md text-base opacity-80">
            Your customers, knowledge and team. One place to bring it all together.
          </p>
          <ul className="grid gap-2 text-sm">
            {[
              "Assistants that answer from your own knowledge",
              "Inbox, leads and escalations in one studio",
              "Passwordless sign-in — no password to leak",
            ].map((line) => (
              <li key={line} className="flex items-start gap-2">
                <Check className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                {line}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-sm opacity-60">© 2026 OraOne</p>
      </aside>

      <div className="flex min-w-0 flex-col">
        <header className="flex items-center justify-between gap-3 px-5 py-4 sm:px-8">
          <Link
            to="/"
            aria-label="OraOne home"
            className="rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring lg:invisible"
          >
            <Brand />
          </Link>
          <Link
            to="/help"
            className="inline-flex items-center gap-1 rounded-md text-sm font-medium outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
          >
            Need help?
            <ArrowUpRight className="size-4" aria-hidden="true" />
          </Link>
        </header>
        <main
          id="auth-main"
          tabIndex={-1}
          className="mx-auto grid w-full max-w-md flex-1 content-center gap-5 px-5 py-10 outline-none sm:px-8"
        >
          <span
            className="grid size-11 place-items-center rounded-full bg-accent text-accent-foreground"
            aria-hidden="true"
          >
            {mode === "error" ? (
              <TriangleAlert className="size-5" />
            ) : mode === "invitation" ? (
              <Users className="size-5" />
            ) : mode === "verify-email" ? (
              <Mail className="size-5" />
            ) : mode === "sign-in" || mode === "session-expired" ? (
              <LockKeyhole className="size-5" />
            ) : (
              <ShieldCheck className="size-5" />
            )}
          </span>
          <div className="grid gap-2">
            <h1 className="text-3xl font-semibold tracking-tight">{content.title}</h1>
            <p className="text-muted-foreground">{content.text}</p>
          </div>
          {isCodeMode ? (
            <>
              <EmailCodeForm mode={mode} />
              {mode === "sign-in" && import.meta.env.DEV ? <DevSignIn /> : null}
            </>
          ) : mode === "invitation" ? (
            <InvitationPanel />
          ) : (
            <Button asChild className="w-full">
              <Link to="/auth/sign-in">
                {content.action}
                <ArrowRight aria-hidden="true" />
              </Link>
            </Button>
          )}
          <div className="text-sm text-muted-foreground">
            {mode === "sign-in" ? (
              <>
                New to OraOne?{" "}
                <Link to="/auth/sign-up" className="font-medium text-foreground underline">
                  Create an account
                </Link>
              </>
            ) : (
              <>
                Already have an account?{" "}
                <Link to="/auth/sign-in" className="font-medium text-foreground underline">
                  Sign in
                </Link>
              </>
            )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-dashed border-border p-4 text-sm">
            <span className="text-muted-foreground">
              Just looking? The sample workspace needs no account.
            </span>
            <Button asChild variant="outline" size="sm">
              <Link to="/app">
                Explore sample workspace
                <ArrowUpRight aria-hidden="true" />
              </Link>
            </Button>
          </div>
        </main>
        <footer className="flex items-center justify-between gap-3 px-5 py-4 text-sm text-muted-foreground sm:px-8">
          <span className="lg:invisible">© 2026 OraOne</span>
          <div className="flex gap-4">
            <Link to="/privacy" className="hover:underline">
              Privacy
            </Link>
            <Link to="/terms" className="hover:underline">
              Terms
            </Link>
          </div>
        </footer>
      </div>
    </div>
  );
}
