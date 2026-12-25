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
import { FIELD, LABEL, TEAL_BUTTON } from "./auth-onboarding-brand";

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

  const [legalAttempt, setLegalAttempt] = useState(0);
  useEffect(() => {
    if (mode !== "sign-up") return;
    let active = true;
    // A hanging availability check must not disable sign-up forever.
    Promise.race([
      getLegalVersions(),
      new Promise<never>((_, reject) =>
        setTimeout(() => reject(new Error("availability check timed out")), 8000),
      ),
    ])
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
  }, [mode, legalAttempt]);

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
  const fieldClass = FIELD;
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
          className="grid gap-1 rounded-[10px] bg-[#FFDCBC]/60 px-4 py-3 text-sm text-[#1C2420]"
        >
          <strong>Sign-ups are closed for now.</strong>
          <span className="text-[#3F4947]">
            New accounts open once our Terms of Service and Privacy Policy are finalised and
            approved. No account will be created from this page until then. If you already have an
            account, sign in instead.
          </span>
        </div>
      )}
      {signupChecking && (
        <div role="status" aria-label="Checking whether sign-ups are open" className="grid gap-2.5">
          <p className="flex items-center gap-2 text-sm text-[#3F4947]">
            <Loader2 className="size-4 animate-spin text-[#0F5C54]" aria-hidden="true" />
            Checking whether sign-ups are open…
          </p>
          <span
            aria-hidden="true"
            className="h-2.5 w-3/5 animate-pulse rounded-full bg-[#E3F0EC]"
          />
        </div>
      )}
      {signingUp && legalError && (
        <div
          role="alert"
          className="grid gap-2 rounded-[10px] border border-[#BA1A1A]/40 bg-[#FFDAD6]/40 px-3.5 py-3 text-sm font-medium text-[#93000A]"
        >
          <p>{legalError}</p>
          <button
            type="button"
            className="w-fit rounded-md font-semibold text-[#0F5C54] underline-offset-4 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50"
            onClick={() => {
              setLegalError("");
              setLegalAttempt((n) => n + 1);
            }}
          >
            Check again
          </button>
        </div>
      )}
      {step === "email" ? (
        <>
          {signingUp && (
            <div className="grid gap-1.5">
              <label htmlFor="auth-name" className={LABEL}>
                Your name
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
            <label htmlFor="auth-email" className={LABEL}>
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
              placeholder="you@yourbusiness.in"
              disabled={signupClosed}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? "auth-error" : undefined}
            />
          </div>
          {signingUp && (
            <fieldset className="grid gap-2.5">
              <legend className="sr-only">Legal agreements</legend>
              <label className="flex min-h-11 items-start gap-3 py-2.5 text-sm leading-5">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0 accent-[#0F5C54]"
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
                    className="font-semibold text-[#0F5C54] underline-offset-4 hover:underline"
                  >
                    Terms of Service
                  </a>{" "}
                  (required)
                </span>
              </label>
              <label className="flex min-h-11 items-start gap-3 py-2.5 text-sm leading-5">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0 accent-[#0F5C54]"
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
                    className="font-semibold text-[#0F5C54] underline-offset-4 hover:underline"
                  >
                    Privacy Policy
                  </a>{" "}
                  (required)
                </span>
              </label>
              <label className="flex min-h-11 items-start gap-3 py-2.5 text-sm leading-5">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0 accent-[#0F5C54]"
                  checked={marketingOk}
                  onChange={(e) => setMarketingOk(e.target.checked)}
                  disabled={signupClosed}
                />
                <span>Send me product news and offers (optional)</span>
              </label>
            </fieldset>
          )}
          <p className="text-sm text-[#3F4947]">
            {signingUp
              ? signupClosed
                ? "Sign-up is temporarily unavailable. Please try again shortly."
                : "No password needed. We email you a 6-digit code to create your account."
              : "No password needed. We email you a 6-digit code."}
          </p>
        </>
      ) : (
        <>
          <div className="grid gap-1 rounded-[10px] bg-[#E3F0EC] px-4 py-3 text-sm" role="status">
            <strong className="text-[#1C2420]">Check your email</strong>
            <span className="text-[#3F4947]">
              If <strong className="text-[#1C2420]">{email}</strong> can receive mail, a 6-digit
              code is on its way. Enter it below to {signingUp ? "create your account" : "sign in"}.
              Can’t find it? Check your spam or promotions folder.
            </span>
          </div>
          <div className="grid gap-1.5">
            <label htmlFor="auth-code" className={LABEL}>
              Sign-in code
            </label>
            <input
              id="auth-code"
              className={`${fieldClass} h-14 text-center text-xl font-semibold tracking-[0.45em] ${error ? "border-[#BA1A1A]" : ""}`}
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
          className="rounded-[10px] border border-[#BA1A1A]/40 bg-[#FFDAD6]/40 px-3.5 py-2.5 text-sm font-medium text-[#93000A]"
          role="alert"
        >
          {error}
        </p>
      )}
      <Button type="submit" className={`w-full ${TEAL_BUTTON}`} disabled={busy || !acceptanceReady}>
        {busy ? <Loader2 className="animate-spin" /> : null}
        {step === "email" ? "Email me a code" : signingUp ? "Create account" : "Sign in"}
        <ArrowRight />
      </Button>
      {step === "code" && (
        <div className="flex flex-wrap justify-between gap-2">
          <Button
            type="button"
            variant="ghost"
            className="font-semibold text-[#0F5C54] hover:bg-[#E3F0EC] hover:text-[#00433D]"
            disabled={cooldown > 0 || busy}
            onClick={sendCode}
          >
            {cooldown > 0
              ? `Resend code in 00:${String(cooldown).padStart(2, "0")}`
              : "Resend code"}
          </Button>
          <Button
            type="button"
            variant="ghost"
            className="text-[#3F4947] hover:bg-[#E3F0EC]"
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
