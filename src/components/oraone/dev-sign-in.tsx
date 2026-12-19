import { useState, type FormEvent } from "react";
import { useNavigate } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { devLogin, getIdentity } from "@/lib/api/auth";
import { safeRedirect } from "@/lib/auth-redirect";

/**
 * Password sign-in for local development only.
 *
 * This panel is rendered only in development builds (`import.meta.env.DEV`).
 * The API independently refuses the request outside development, so the panel
 * never grants access in a deployed environment.
 */
const fieldClass =
  "h-11 w-full rounded-lg border border-input bg-card px-3.5 text-base shadow-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40";

export function DevSignIn() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await devLogin({ email: email.trim(), password });
      await getIdentity();
      const target = safeRedirect(new URLSearchParams(window.location.search).get("redirect"));
      navigate({ to: target, replace: true });
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "Email or password is incorrect."
          : "Developer sign-in is unavailable. Check that the local API is running.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="rounded-xl border border-dashed border-border bg-card px-4 py-3">
      <summary className="cursor-pointer rounded-md text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring">
        Developer sign-in (local only)
      </summary>
      <form noValidate onSubmit={submit} className="mt-4 grid gap-3">
        <div className="grid gap-1.5">
          <label htmlFor="dev-email" className="text-sm font-medium">
            Email
          </label>
          <input
            id="dev-email"
            type="email"
            autoComplete="username"
            className={fieldClass}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? "dev-error" : undefined}
          />
        </div>
        <div className="grid gap-1.5">
          <label htmlFor="dev-password" className="text-sm font-medium">
            Password
          </label>
          <input
            id="dev-password"
            type="password"
            autoComplete="current-password"
            className={fieldClass}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? "dev-error" : undefined}
          />
        </div>
        {error && (
          <p
            id="dev-error"
            role="alert"
            className="rounded-lg border border-destructive/40 bg-destructive/5 px-3.5 py-2.5 text-sm font-medium text-destructive"
          >
            {error}
          </p>
        )}
        <Button type="submit" variant="outline" className="h-11 w-full" disabled={busy}>
          Sign in with password
        </Button>
      </form>
    </details>
  );
}
