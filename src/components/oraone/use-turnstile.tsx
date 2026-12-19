import { useCallback, useState, type ReactNode } from "react";
import { TurnstileWidget } from "./turnstile";

export type UseTurnstile = {
  /** Current token, or null when disabled, not yet completed, or expired. */
  token: string | null;
  /** True only when the backend enabled the check for this form. */
  required: boolean;
  /** True when the check is enabled but its script could not load. */
  loadFailed: boolean;
  /** Render this inside the form; it is empty when the check is disabled. */
  element: ReactNode;
  /** Message to show instead of submitting, or "" when submission may proceed. */
  guardMessage: string;
  /** Discard the token and render a fresh widget (tokens are single-use). */
  reset: () => void;
};

export function useTurnstile(action?: string): UseTurnstile {
  const [token, setToken] = useState<string | null>(null);
  const [required, setRequired] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [resetKey, setResetKey] = useState(0);

  const reset = useCallback(() => {
    setToken(null);
    setLoadFailed(false);
    setResetKey((key) => key + 1);
  }, []);

  const element = (
    <TurnstileWidget
      key={resetKey}
      {...(action ? { action } : {})}
      onToken={setToken}
      onRequired={setRequired}
      onLoadError={setLoadFailed}
    />
  );

  const guardMessage =
    required && !token
      ? loadFailed
        ? "The security check couldn't load. Use “Retry security check” above, then submit again."
        : "Complete the security check above, then submit again."
      : "";

  return { token, required, loadFailed, element, guardMessage, reset };
}
