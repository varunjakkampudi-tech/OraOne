import { useEffect, useState } from "react";
import { RESEND_SECONDS, safeRedirect } from "@/lib/auth-redirect";
import { useNavigate } from "@tanstack/react-router";
import { ArrowRight, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import {
  getIdentity,
  getLegalVersions,
  requestEmailCode,
  verifyEmailCode,
  type LegalVersions,
} from "@/lib/api/auth";
import { useTurnstile } from "./use-turnstile";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/**
 * Passwordless sign-in: request a code, then enter it. New emails create an account,
 * and only after the required Terms of Service and Privacy Policy are accepted.
 */
export function EmailCodeForm({ mode }: { mode: "sign-in" | "sign-up" }) {
  const navigate = useNavigate();
  const [step, setStep] = useState<"email" | "code">("email");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [cooldown, setCooldown] = useState(0);
  const [legal, setLegal] = useState<LegalVersions | null>(null);
  const [legalError, setLegalError] = useState("");
  const [termsOk, setTermsOk] = useState(false);
  const [privacyOk, setPrivacyOk] = useState(false);
  const [marketingOk, setMarketingOk] = useState(false);
  const turnstile = useTurnstile("email-code");

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  useEffect(() => {
    if (mode !== "sign-up") return;
    let active = true;
    getLegalVersions()
      .then((versions) => {
        if (active) setLegal(versions);
      })
      .catch(() => {
        if (active)
          setLegalError(
            "Sign-up availability couldn't be checked right now. Please try again shortly.",
          );
      });
    return () => {
      active = false;
    };
  }, [mode]);

  const target = () => safeRedirect(new URLSearchParams(window.location.search).get("redirect"));
  const signingUp = mode === "sign-up";
  const acceptanceReady = !signingUp || (termsOk && privacyOk && Boolean(legal?.approved));

  async function sendCode() {
    setError("");
    if (!EMAIL.test(email.trim())) {
      setError("Enter a valid email address.");
      return;
    }
    if (signingUp && name.trim().length < 2) {
      setError("Enter your name.");
      return;
    }
    if (signingUp && !legal?.approved) {
      setError("Sign-up is not available yet.");
      return;
    }
    if (signingUp && !(termsOk && privacyOk)) {
      setError("Accept the Terms of Service and the Privacy Policy to create an account.");
      return;
    }
    if (turnstile.guardMessage) {
      setError(turnstile.guardMessage);
      return;
    }
    setBusy(true);
    try {
      await requestEmailCode({
        email: email.trim(),
        ...(signingUp && { name: name.trim() }),
        ...(turnstile.token ? { turnstile_token: turnstile.token } : {}),
      });
      setStep("code");
      setCooldown(RESEND_SECONDS);
      // Tokens are single-use: render a fresh check for any resend.
      turnstile.reset();
    } catch (err) {
      turnstile.reset();
      setError(
        err instanceof ApiError && err.status === 429
          ? err.message
          : "We couldn't send a code right now. Please try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function verify() {
    setError("");
    if (!/^\d{6}$/.test(code.trim())) {
      setError("Enter the code from your email.");
      return;
    }
    setBusy(true);
    try {
      await verifyEmailCode({
        email: email.trim(),
        code: code.trim(),
        // Sent with every verification, so an existing account ignores it and a new one
        // is created only with the versions the person was shown.
        ...(signingUp &&
          legal && {
            terms_accepted: termsOk,
            privacy_accepted: privacyOk,
            marketing_consent: marketingOk,
            terms_version: legal.terms_version,
            privacy_version: legal.privacy_version,
          }),
      });
      // Provision the account's organization and default workspace before entering the app.
      await getIdentity();
      navigate({ to: target(), replace: true });
    } catch (err) {
      setError(
        err instanceof ApiError && (err.status === 400 || err.status === 409 || err.status === 503)
          ? err.message
          : "That code is invalid or has expired. Request a new one.",
      );
    } finally {
      setBusy(false);
    }
  }

  const signupClosed = signingUp && legal !== null && !legal.approved;
  const signupChecking = signingUp && legal === null && !legalError;
  const fieldClass =
    "h-11 w-full rounded-lg border border-input bg-card px-3.5 text-base shadow-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40 disabled:cursor-not-allowed disabled:opacity-60";
  return (
    <form
      noValidate
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (step === "email") void sendCode();
        else void verify();
      }}
    >
      {signupClosed && (
        <div
          role="status"
          className="grid gap-1 rounded-xl border border-border bg-accent px-4 py-3 text-sm"
        >
          <strong>Sign-ups are closed for now.</strong>
          <span className="text-muted-foreground">
            New accounts open once our Terms of Service and Privacy Policy are finalised and
            approved. No account will be created from this page until then. If you already have an
            account, sign in instead.
          </span>
        </div>
      )}
      {signupChecking && (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          Checking whether sign-ups are open…
        </p>
      )}
      {signingUp && legalError && (
        <p
          role="alert"
          className="rounded-lg border border-destructive/40 bg-destructive/5 px-3.5 py-2.5 text-sm font-medium text-destructive"
        >
          {legalError}
        </p>
      )}
      {step === "email" ? (
        <>
          {signingUp && (
            <div className="grid gap-1.5">
              <label htmlFor="auth-name" className="text-sm font-medium">
                Full name
              </label>
              <input
                id="auth-name"
                className={fieldClass}
                value={name}
                onChange={(e) => setName(e.target.value)}
                autoComplete="name"
                placeholder="Your full name"
                disabled={signupClosed}
              />
            </div>
          )}
          <div className="grid gap-1.5">
            <label htmlFor="auth-email" className="text-sm font-medium">
              Email address
            </label>
            <input
              id="auth-email"
              className={fieldClass}
              type="email"
              inputMode="email"
              autoComplete="email"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                if (error) setError("");
              }}
              placeholder="you@company.com"
              disabled={signupClosed}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? "auth-error" : undefined}
            />
          </div>
          {signingUp && (
            <fieldset className="grid gap-2.5">
              <legend className="sr-only">Legal agreements</legend>
              <label className="flex items-start gap-2.5 text-sm">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0 accent-(--primary)"
                  checked={termsOk}
                  onChange={(e) => setTermsOk(e.target.checked)}
                  disabled={signupClosed}
                  required
                />
                <span>
                  I agree to the{" "}
                  <a
                    href="/terms"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="font-medium text-primary underline-offset-4 hover:underline"
                  >
                    Terms of Service
                  </a>{" "}
                  (required)
                </span>
              </label>
              <label className="flex items-start gap-2.5 text-sm">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0 accent-(--primary)"
                  checked={privacyOk}
                  onChange={(e) => setPrivacyOk(e.target.checked)}
                  disabled={signupClosed}
                  required
                />
                <span>
                  I have read the{" "}
                  <a
                    href="/privacy"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="font-medium text-primary underline-offset-4 hover:underline"
                  >
                    Privacy Policy
                  </a>{" "}
                  (required)
                </span>
              </label>
              <label className="flex items-start gap-2.5 text-sm">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0 accent-(--primary)"
                  checked={marketingOk}
                  onChange={(e) => setMarketingOk(e.target.checked)}
                  disabled={signupClosed}
                />
                <span>Send me product news and offers (optional)</span>
              </label>
            </fieldset>
          )}
          <p className="text-sm text-muted-foreground">
            {signingUp
              ? signupClosed
                ? "Sign-ups are closed for now. Request access and we will reply by email."
                : "We'll email you a one-time code to create your account."
              : "We'll email you a one-time sign-in code. No password needed."}
          </p>
        </>
      ) : (
        <>
          <div
            className="rounded-xl border border-border bg-accent px-4 py-3 text-sm"
            role="status"
          >
            If <strong>{email}</strong> can receive mail, a code is on its way. Enter the code from
            that email to sign in.
          </div>
          <div className="grid gap-1.5">
            <label htmlFor="auth-code" className="text-sm font-medium">
              Sign-in code
            </label>
            <input
              id="auth-code"
              className={`${fieldClass} text-center text-lg font-semibold tracking-[0.35em]`}
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              value={code}
              onChange={(e) => {
                setCode(e.target.value.replace(/\D/g, ""));
                if (error) setError("");
              }}
              placeholder="6-digit code"
              aria-invalid={Boolean(error)}
              aria-describedby={error ? "auth-error" : undefined}
              autoFocus
            />
          </div>
        </>
      )}
      {turnstile.element}
      {error && (
        <p
          id="auth-error"
          className="rounded-lg border border-destructive/40 bg-destructive/5 px-3.5 py-2.5 text-sm font-medium text-destructive"
          role="alert"
        >
          {error}
        </p>
      )}
      <Button type="submit" className="h-11 w-full text-[15px]" disabled={busy || !acceptanceReady}>
        {busy ? <Loader2 className="animate-spin" /> : null}
        {step === "email" ? "Email me a code" : "Sign in"}
        <ArrowRight />
      </Button>
      {step === "code" && (
        <div className="flex flex-wrap justify-between gap-2">
          <Button
            type="button"
            variant="ghost"
            className="text-primary"
            disabled={cooldown > 0 || busy}
            onClick={sendCode}
          >
            {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend code"}
          </Button>
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setStep("email");
              setCode("");
              setError("");
            }}
          >
            Use a different email
          </Button>
        </div>
      )}
    </form>
  );
}
