import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import { requestEmailChange, verifyEmailChange } from "@/lib/api/auth";
import { useTurnstile } from "./use-turnstile";
import { Notice } from "./studio-ui";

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
