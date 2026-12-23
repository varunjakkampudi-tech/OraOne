import { useState, useSyncExternalStore } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Check,
  Clock3,
  Loader2,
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
import { ChannelStatus, FIELD, LABEL, OraBrand, TEAL_BUTTON } from "./auth-onboarding-brand";
import { EmailCodeForm } from "./email-code";
import { DevSignIn } from "./dev-sign-in";

// Auth screens. Sign-in and sign-up are passwordless (emailed one-time code);
// sign-up creates a free-beta account after Terms/Privacy acceptance; the
// email-code form reads from the server and states plainly. The invitation
// screen talks to the real team-invite endpoints. Every other mode is an
// honest explanation with a way back — no fake forms, no simulated success.

const descriptions: Record<string, { title: string; text: string; action: string }> = {
  "sign-in": {
    title: "Welcome back",
    text: "Sign in to your OraOne front desk.",
    action: "Sign in",
  },
  "sign-up": {
    title: "Create your account",
    text: "Set up your OraOne AI front desk in minutes.",
    action: "Create account",
  },
  "verify-email": {
    title: "Check your email",
    text: "OraOne verifies your email with the same 6-digit code used to sign in. Request a code on the sign-in page and enter it there.",
    action: "Go to sign in",
  },
  mfa: {
    title: "Confirm it’s you",
    text: "OraOne does not use a separate authenticator step yet. Your emailed 6-digit code is the sign-in check.",
    action: "Go to sign in",
  },
  callback: {
    title: "Sign-in connection unavailable",
    text: "OraOne does not sign you in through an external provider callback. Use the emailed one-time code instead.",
    action: "Return to sign in",
  },
  invitation: {
    title: "Join your workspace",
    text: "Review the invitation, then accept it to join the workspace. You must be signed in with the invited email address.",
    action: "Review invitation",
  },
  "session-expired": {
    title: "Your session has expired",
    text: "For your security, you were signed out after being away. Sign in again with a 6-digit email code.",
    action: "Sign in again",
  },
  error: {
    title: "We couldn’t sign you in",
    text: "That sign-in code or link didn’t work, and no session was created. Request a fresh 6-digit code to your email.",
    action: "Try again",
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
          className="flex items-start gap-2 rounded-[10px] bg-[#E3F0EC] px-4 py-3 text-sm text-[#1C2420]"
          role="status"
        >
          <Check className="mt-0.5 size-4 shrink-0 text-[#0F5C54]" aria-hidden="true" />
          {accepted.message}
        </p>
        <Button
          type="button"
          className={`w-full ${TEAL_BUTTON}`}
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
        <label htmlFor="invite-token" className={LABEL}>
          Invitation link or code
        </label>
        <input
          id="invite-token"
          className={FIELD}
          value={token}
          onChange={(e) => {
            setToken(e.target.value);
            setPreview(null);
            setError("");
          }}
          placeholder="Paste your invitation link"
          autoComplete="off"
          aria-invalid={Boolean(error)}
          aria-describedby={error ? "invite-error" : "invite-hint"}
        />
        <p id="invite-hint" className="text-sm text-[#3F4947]">
          Checking an invitation does not accept it. You confirm on the next step.
        </p>
      </div>
      {preview?.valid && (
        <div
          className="grid gap-1 rounded-[10px] bg-[#E3F0EC] px-4 py-3 text-sm text-[#1C2420]"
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
            <p className="text-[#3F4947]">
              Invitation sent to {preview.email}. Sign in with that address to accept.
            </p>
          )}
        </div>
      )}
      {error && (
        <p
          id="invite-error"
          role="alert"
          className="rounded-[10px] border border-[#BA1A1A]/40 bg-[#FFDAD6]/40 px-3.5 py-2.5 text-sm font-medium text-[#93000A]"
        >
          {error}
        </p>
      )}
      {needsSignIn ? (
        <Button asChild className={`w-full ${TEAL_BUTTON}`}>
          <a href={signInHref}>
            Sign in to continue
            <ArrowRight aria-hidden="true" />
          </a>
        </Button>
      ) : preview?.valid ? (
        <Button type="button" className={`w-full ${TEAL_BUTTON}`} disabled={busy} onClick={accept}>
          {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          Accept invitation
          <ArrowRight aria-hidden="true" />
        </Button>
      ) : (
        <Button type="submit" className={`w-full ${TEAL_BUTTON}`} disabled={busy}>
          {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          Check invitation
          <ArrowRight aria-hidden="true" />
        </Button>
      )}
    </form>
  );
}

const badges: Record<string, string> = {
  "verify-email": "Email verification",
  mfa: "Extra verification",
  callback: "Passwordless account",
  invitation: "Team invitation",
  "session-expired": "Session ended",
  error: "Sign-in problem",
};

export function AuthPage({ title, pagePath }: { title: string; pagePath: string }) {
  const mode = pagePath.split("/").at(-1) || "sign-in";
  const content = descriptions[mode] || {
    title,
    text: "Continue with your OraOne account.",
    action: "Continue",
  };
  const isCodeMode = mode === "sign-in" || mode === "sign-up";
  const isSignIn = mode === "sign-in";
  // Sign-in, sign-up and invitation share the Stitch photo-left / card-right
  // frame; the remaining modes are centred state cards (icon, title, action).
  const hasPhoto = isCodeMode || mode === "invitation";
  const isState = !hasPhoto;
  return (
    <div className="flex min-h-dvh flex-col bg-[#FAF7F2] text-[#1C2420]">
      <a
        href="#auth-main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-[#0F5C54] focus:px-4 focus:py-2 focus:font-medium focus:text-white focus:outline-none"
      >
        Skip to sign-in form
      </a>
      <header className="mx-auto flex h-[72px] w-full max-w-6xl shrink-0 items-center justify-between gap-3 px-5 sm:px-8">
        <Link
          to="/"
          aria-label="OraOne home"
          className="rounded-md outline-none focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50"
        >
          <OraBrand />
        </Link>
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-[#1C2420] outline-none hover:text-[#0F5C54] focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50"
        >
          <ArrowLeft className="size-4" aria-hidden="true" />
          Back to Home
        </Link>
      </header>

      <main
        id="auth-main"
        tabIndex={-1}
        className={`mx-auto grid w-full flex-1 content-center gap-5 px-5 pt-2 pb-8 outline-none sm:px-8 lg:gap-12 ${
          hasPhoto ? "max-w-6xl lg:grid-cols-[1.1fr_1fr] lg:items-stretch" : "max-w-lg"
        }`}
      >
        {hasPhoto && (
          <figure className="relative overflow-hidden rounded-2xl">
            <img
              src="/media/photos/india-premium-store.webp"
              alt="An Indian business owner welcoming customers in her store"
              className="h-40 w-full object-cover object-[72%_center] sm:h-52 lg:h-full lg:min-h-[560px]"
              loading="eager"
            />
            <figcaption className="absolute bottom-4 left-4 flex items-center gap-2 rounded-full bg-white/95 px-4 py-2 text-sm font-medium text-[#0F5C54] shadow-sm">
              <span className="size-2 rounded-full bg-[#0F5C54]" aria-hidden="true" />
              Website AI chat live today
            </figcaption>
          </figure>
        )}

        <div className="grid content-center gap-5">
          <section
            className={`grid gap-5 rounded-2xl border border-[#E7E0D4] bg-white p-6 shadow-[0_2px_8px_rgba(28,36,34,0.04),0_1px_2px_rgba(28,36,34,0.03)] sm:p-8 ${
              isState
                ? "justify-items-center px-6 py-10 text-center sm:px-10 sm:py-12 [&>*]:w-full"
                : ""
            }`}
          >
            {!isCodeMode && (
              <span
                className={`inline-flex items-center gap-1.5 font-semibold ${
                  isState
                    ? `size-16 max-w-16 justify-center justify-self-center rounded-full ${
                        mode === "error" || mode === "session-expired"
                          ? "bg-[#FFDCBC] text-[#6B3F00]"
                          : "bg-[#E3F0EC] text-[#0F5C54]"
                      }`
                    : "w-fit rounded-full bg-[#E3F0EC] px-3 py-1 text-xs text-[#0F5C54]"
                }`}
              >
                {mode === "error" ? (
                  <TriangleAlert className={isState ? "size-7" : "size-3.5"} aria-hidden="true" />
                ) : mode === "session-expired" ? (
                  <Clock3 className={isState ? "size-7" : "size-3.5"} aria-hidden="true" />
                ) : mode === "invitation" ? (
                  <Users className="size-3.5" aria-hidden="true" />
                ) : mode === "verify-email" ? (
                  <Mail className={isState ? "size-7" : "size-3.5"} aria-hidden="true" />
                ) : (
                  <ShieldCheck className={isState ? "size-7" : "size-3.5"} aria-hidden="true" />
                )}
                {isState ? (
                  <span className="sr-only">{badges[mode] ?? "OraOne account"}</span>
                ) : (
                  (badges[mode] ?? "OraOne account")
                )}
              </span>
            )}
            <div className={`grid gap-2 ${isState ? "justify-items-center" : ""}`}>
              <h1 className="text-[28px] leading-tight font-bold tracking-[-0.025em] sm:text-[30px]">
                {content.title}
              </h1>
              <p className="max-w-md leading-relaxed text-[#3F4947]">{content.text}</p>
            </div>
            {isCodeMode ? (
              <>
                <EmailCodeForm mode={mode} />
                {isSignIn && import.meta.env.DEV ? <DevSignIn /> : null}
              </>
            ) : mode === "invitation" ? (
              <InvitationPanel />
            ) : (
              <>
                {(mode === "verify-email" || mode === "callback") && <ChannelStatus />}
                <Button asChild className={`w-full ${TEAL_BUTTON}`}>
                  <Link to="/auth/sign-in">
                    {content.action}
                    <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              </>
            )}
            <p className="text-center text-sm text-[#3F4947]">
              {isSignIn ? (
                <>
                  New to OraOne?{" "}
                  <Link
                    to="/auth/sign-up"
                    className="font-semibold text-[#0F5C54] underline-offset-4 hover:underline"
                  >
                    Create an account
                  </Link>
                </>
              ) : (
                <>
                  Already have an account?{" "}
                  <Link
                    to="/auth/sign-in"
                    className="font-semibold text-[#0F5C54] underline-offset-4 hover:underline"
                  >
                    Sign in
                  </Link>
                </>
              )}
            </p>
            <div className="border-t border-[#E7E0D4] pt-4">
              <p className="text-center text-[13px] leading-relaxed text-[#3F4947]">
                Passwordless email sign-in • Website AI chat live today • WhatsApp &amp; voice calls
                Coming soon
              </p>
              {isSignIn && (
                <p className="mt-2 text-center text-[13px] text-[#3F4947]">
                  Need help signing in? OraOne has no password to reset — request a fresh code
                  above, or{" "}
                  <Link
                    to="/help"
                    className="font-medium text-[#0F5C54] underline-offset-4 hover:underline"
                  >
                    visit the help center
                  </Link>
                  .
                </p>
              )}
            </div>
          </section>
          <p className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-sm text-[#3F4947]">
            <span>Just looking?</span>
            <Link
              to="/app"
              className="inline-flex items-center gap-1 font-semibold text-[#0F5C54] underline-offset-4 hover:underline"
            >
              Explore the sample workspace
              <ArrowUpRight className="size-4" aria-hidden="true" />
            </Link>
          </p>
        </div>
      </main>

      <footer className="mx-auto flex w-full max-w-6xl items-center justify-between gap-3 px-5 pb-6 text-sm text-[#3F4947] sm:px-8">
        <span>© 2026 OraOne</span>
        <div className="flex gap-4">
          <Link
            to="/privacy"
            className="rounded-md outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50"
          >
            Privacy
          </Link>
          <Link
            to="/terms"
            className="rounded-md outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50"
          >
            Terms
          </Link>
        </div>
      </footer>
    </div>
  );
}
