import { useEffect, useState } from "react";
import { ApiError, messageOf } from "@/lib/api/client";

// Non-component helpers for the live admin panels: endpoint loading and
// shared formatting/error wording. Split out of admin-live.tsx as a pure
// refactor; behaviour is unchanged.

export type LoadState<T> =
  { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; data: T };

/** Server error wording shared by loads and writes; never hides a refusal. */
export function adminErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.status === 403)
    return "The server refused this request: this account does not have platform administrator access to it.";
  if (error instanceof ApiError && error.status === 401)
    return "Your session ended. Sign in again to continue.";
  return messageOf(error, fallback);
}

/**
 * Load one admin endpoint. The loader must be referentially stable
 * (a module-level function or useCallback): its identity is the request
 * key, so a new loader means "load again" and the previous result is
 * never shown for it. Tagging the result with its loader derives the
 * loading state instead of setting it synchronously inside the effect.
 */
export function useLoad<T>(load: () => Promise<T>): LoadState<T> {
  const [result, setResult] = useState<{
    load: () => Promise<T>;
    state: LoadState<T>;
  } | null>(null);
  useEffect(() => {
    let active = true;
    load()
      .then((data) => {
        if (active) setResult({ load, state: { kind: "ready", data } });
      })
      .catch((error: unknown) => {
        if (!active) return;
        setResult({
          load,
          state: {
            kind: "error",
            message: adminErrorMessage(error, "This data could not be loaded. Try again shortly."),
          },
        });
      });
    return () => {
      active = false;
    };
  }, [load]);
  return result?.load === load ? result.state : { kind: "loading" };
}

export function when(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "—";
}

export function num(value: number): string {
  return value.toLocaleString();
}
