import { useState, useSyncExternalStore } from "react";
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
import { ApiError, messageOf } from "@/lib/api/client";
import {
  acceptInvitation,
  previewInvitation,
  type InviteAcceptResult,
  type InvitePreview,
} from "@/lib/api/team";
import { inviteTokenFrom } from "@/lib/invite-token";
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
    text: "Sign-ups are closed until our legal documents are approved. Existing accounts can sign in with a one-time email code.",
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

// The invitation token may arrive in the URL. It is read as an external
// store (empty on the server, so hydration matches) instead of being copied
// into state by an effect; typing in the field overrides it.
const subscribeNever = () => () => {};
const tokenFromUrl = () => new URLSearchParams(window.location.search).get("token") ?? "";
const tokenOnServer = () => "";

function InvitationPanel() {
  const navigate = useNavigate();
  const urlToken = useSyncExternalStore(subscribeNever, tokenFromUrl, tokenOnServer);
  const [editedToken, setEditedToken] = useState<string | null>(null);
  const token = editedToken ?? urlToken;
  const setToken = setEditedToken;
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [accepted, setAccepted] = useState<InviteAcceptResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [needsSignIn, setNeedsSignIn] = useState(false);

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
      const result = await previewInvitation(value);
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
      const result = await acceptInvitation(value);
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
          className="flex items-start gap-2 rounded-xl border border-border bg-accent px-4 py-3 text-sm"
          role="status"
        >
          <Check className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {accepted.message}
        </p>
        <Button
          type="button"
          className="h-11 w-full text-[15px]"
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
          className="h-11 w-full rounded-lg border border-input bg-card px-3.5 text-base shadow-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40 disabled:cursor-not-allowed disabled:opacity-60"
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
          className="grid gap-1 rounded-xl border border-border bg-accent px-4 py-3 text-sm"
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
        <p
          id="invite-error"
          role="alert"
          className="rounded-lg border border-destructive/40 bg-destructive/5 px-3.5 py-2.5 text-sm font-medium text-destructive"
        >
          {error}
        </p>
      )}
      {needsSignIn ? (
        <Button asChild className="h-11 w-full text-[15px]">
          <a href={signInHref}>
            Sign in to continue
            <ArrowRight aria-hidden="true" />
          </a>
        </Button>
      ) : preview?.valid ? (
        <Button type="button" className="h-11 w-full text-[15px]" disabled={busy} onClick={accept}>
          {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          Accept invitation
          <ArrowRight aria-hidden="true" />
        </Button>
      ) : (
        <Button type="submit" className="h-11 w-full text-[15px]" disabled={busy}>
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
        className="relative hidden flex-col justify-between gap-10 overflow-hidden border-r border-border bg-muted p-10 text-foreground lg:flex xl:p-14"
      >
        <Link
          to="/"
          aria-label="OraOne home"
          className="w-fit rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Brand />
        </Link>
        <div className="grid max-w-xl gap-5">
          <span className="text-xs font-semibold tracking-[0.14em] text-brand-strong uppercase">
            Your OraOne workspace
          </span>
          <h2 className="text-4xl leading-[1.08] font-semibold tracking-[-0.035em] xl:text-5xl">
            More context.
            <br />
            Better conversations.
          </h2>
          <p className="max-w-md text-base leading-relaxed text-muted-foreground">
            Your customers, knowledge and team. One place to bring it all together.
          </p>
          <ul className="grid gap-2 text-sm">
            {[
              "Assistants that answer from your own knowledge",
              "Inbox, leads and escalations in one studio",
              "Passwordless sign-in — no password to leak",
            ].map((line) => (
              <li key={line} className="flex items-start gap-2">
                <Check className="mt-0.5 size-4 shrink-0 text-brand-strong" aria-hidden="true" />
                {line}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-sm text-muted-foreground">© 2026 OraOne</p>
      </aside>

      <div className="flex min-w-0 flex-col">
        <header className="flex items-center justify-between gap-3 border-b border-border bg-card px-5 py-4 sm:px-8 lg:border-b-0 lg:bg-transparent">
          <Link
            to="/"
            aria-label="OraOne home"
            className="rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring lg:invisible"
          >
            <Brand />
          </Link>
          <Link
            to="/help"
            className="inline-flex items-center gap-1 rounded-md text-sm font-medium text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
          >
            Need help?
            <ArrowUpRight className="size-4" aria-hidden="true" />
          </Link>
        </header>
        <main
          id="auth-main"
          tabIndex={-1}
          className="mx-auto grid w-full max-w-md flex-1 content-center gap-4 px-5 py-10 outline-none sm:px-8"
        >
          <div className="grid gap-5 rounded-xl border border-border bg-card p-6 shadow-[var(--shadow)] sm:p-8">
            <span
              className="grid size-11 place-items-center rounded-lg bg-brand-soft text-brand-strong"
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
              <h1 className="text-[28px] leading-tight font-semibold tracking-[-0.03em]">
                {content.title}
              </h1>
              <p className="leading-relaxed text-muted-foreground">{content.text}</p>
            </div>
            {isCodeMode ? (
              <>
                <EmailCodeForm mode={mode} />
                {mode === "sign-in" && import.meta.env.DEV ? <DevSignIn /> : null}
              </>
            ) : mode === "invitation" ? (
              <InvitationPanel />
            ) : (
              <Button asChild className="h-11 w-full text-[15px]">
                <Link to="/auth/sign-in">
                  {content.action}
                  <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
            )}
            <div className="text-sm text-muted-foreground">
              {mode === "sign-in" ? (
                <>
                  New to OraOne? Sign-ups are closed —{" "}
                  <Link
                    to="/contact"
                    className="font-medium text-primary underline-offset-4 hover:underline"
                  >
                    request access
                  </Link>
                </>
              ) : (
                <>
                  Already have an account?{" "}
                  <Link
                    to="/auth/sign-in"
                    className="font-medium text-primary underline-offset-4 hover:underline"
                  >
                    Sign in
                  </Link>
                </>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-dashed border-border bg-card p-4 text-sm">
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
            <Link
              to="/privacy"
              className="rounded-md outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
            >
              Privacy
            </Link>
            <Link
              to="/terms"
              className="rounded-md outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
            >
              Terms
            </Link>
          </div>
        </footer>
      </div>
    </div>
  );
}
