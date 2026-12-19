import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { getCaptchaConfig } from "@/lib/api/auth";

// Cloudflare Turnstile bot check, driven by GET /api/auth/captcha-config.
// When the backend reports it disabled (or the endpoint is absent) nothing is
// rendered and forms submit exactly as before. When enabled, the widget is
// rendered explicitly, its token is handed to the parent form, and a script
// load failure is shown with a retry instead of silently breaking the form.

type TurnstileApi = {
  render: (
    container: HTMLElement,
    options: {
      sitekey: string;
      action?: string;
      theme?: "light" | "dark" | "auto";
      callback: (token: string) => void;
      "expired-callback"?: () => void;
      "error-callback"?: () => void;
      "timeout-callback"?: () => void;
    },
  ) => string;
  remove: (widgetId: string) => void;
  reset: (widgetId: string) => void;
};

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

const SCRIPT_SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

let scriptPromise: Promise<void> | null = null;

function loadTurnstileScript(): Promise<void> {
  if (typeof window !== "undefined" && window.turnstile?.render) return Promise.resolve();
  if (scriptPromise) return scriptPromise;
  scriptPromise = new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT_SRC;
    script.async = true;
    script.defer = true;
    script.dataset["oraoneTurnstile"] = "true";
    script.addEventListener("load", () => {
      if (window.turnstile?.render) resolve();
      else {
        script.remove();
        scriptPromise = null;
        reject(new Error("Turnstile script loaded without the widget API."));
      }
    });
    script.addEventListener("error", () => {
      script.remove();
      scriptPromise = null;
      reject(new Error("Turnstile script failed to load."));
    });
    document.head.appendChild(script);
  });
  return scriptPromise;
}

type WidgetCallbacks = {
  onToken: (token: string | null) => void;
  onRequired: (required: boolean) => void;
  onLoadError: (failed: boolean) => void;
};

export function TurnstileWidget({
  action,
  onToken,
  onRequired,
  onLoadError,
}: { action?: string } & WidgetCallbacks) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const callbacksRef = useRef<WidgetCallbacks>({ onToken, onRequired, onLoadError });
  // Keep the latest callbacks for the widget/fetch handlers, which only
  // run asynchronously. Updating the ref in an effect (not during render)
  // is the React Compiler-safe pattern; it runs before the effects below.
  useEffect(() => {
    callbacksRef.current = { onToken, onRequired, onLoadError };
  });
  const [siteKey, setSiteKey] = useState<string | null>(null);
  // Script failure is tagged with the attempt that produced it, so a
  // retry (or a new site key/action) derives "not failed" for the new
  // attempt without resetting state inside the loading effect.
  const [scriptFailure, setScriptFailure] = useState<string | null>(null);
  const [challengeFailed, setChallengeFailed] = useState(false);
  const [retryCount, setRetryCount] = useState(0);
  const widgetIdRef = useRef<string | null>(null);
  const attempt = `${siteKey ?? ""}:${action ?? ""}:${retryCount}`;
  const scriptFailed = scriptFailure === attempt;

  // Ask the backend whether the check is on. Any failure here means "absent":
  // render nothing and let the form work as it did before Turnstile existed.
  useEffect(() => {
    let active = true;
    getCaptchaConfig()
      .then((config) => {
        if (!active) return;
        if (config.enabled && config.site_key) {
          callbacksRef.current.onRequired(true);
          setSiteKey(config.site_key);
        } else {
          callbacksRef.current.onRequired(false);
          callbacksRef.current.onToken(null);
        }
      })
      .catch(() => {
        if (!active) return;
        callbacksRef.current.onRequired(false);
        callbacksRef.current.onToken(null);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!siteKey) return;
    let active = true;
    loadTurnstileScript()
      .then(() => {
        if (!active || !containerRef.current || !window.turnstile) return;
        setChallengeFailed(false);
        widgetIdRef.current = window.turnstile.render(containerRef.current, {
          sitekey: siteKey,
          ...(action ? { action } : {}),
          theme: "light",
          callback: (token) => {
            setChallengeFailed(false);
            callbacksRef.current.onToken(token);
          },
          "expired-callback": () => callbacksRef.current.onToken(null),
          "error-callback": () => {
            callbacksRef.current.onToken(null);
            setChallengeFailed(true);
          },
          "timeout-callback": () => {
            callbacksRef.current.onToken(null);
            setChallengeFailed(true);
          },
        });
      })
      .catch(() => {
        if (!active) return;
        setScriptFailure(attempt);
        callbacksRef.current.onToken(null);
        callbacksRef.current.onLoadError(true);
      });
    return () => {
      active = false;
      if (widgetIdRef.current && window.turnstile) {
        try {
          window.turnstile.remove(widgetIdRef.current);
        } catch {
          // The widget may already be gone if the script was torn down.
        }
      }
      widgetIdRef.current = null;
    };
  }, [siteKey, action, retryCount, attempt]);

  if (!siteKey) return null;

  if (scriptFailed) {
    return (
      <div
        role="alert"
        className="grid gap-2 rounded-lg border border-destructive/40 bg-destructive/5 px-3.5 py-3 text-sm"
      >
        <p className="font-medium text-destructive">
          The security check couldn't load, so this form can't be submitted yet. Check your
          connection and try again.
        </p>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="justify-self-start"
          onClick={() => {
            onLoadError(false);
            setRetryCount((count) => count + 1);
          }}
        >
          Retry security check
        </Button>
      </div>
    );
  }

  return (
    <div className="grid gap-2">
      <div
        ref={containerRef}
        role="group"
        aria-label="Security check"
        className="min-h-[65px] max-w-full"
      />
      {challengeFailed && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium text-destructive">
            The security check didn't complete. Please try it again.
          </span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setChallengeFailed(false);
              if (widgetIdRef.current && window.turnstile) {
                window.turnstile.reset(widgetIdRef.current);
              } else {
                setRetryCount((count) => count + 1);
              }
            }}
          >
            Retry security check
          </Button>
        </div>
      )}
    </div>
  );
}
