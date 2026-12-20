import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import { getWidgetAnalytics, setWidgetPublished, type Widget } from "@/lib/api/widgets";
import { Notice } from "./studio-ui";
import { when } from "@/lib/studio-helpers";

export function Publishing({
  widget,
  onChange,
}: {
  widget: Widget;
  onChange: (w: Widget) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const live = widget.status === "published";

  async function toggle() {
    setBusy(true);
    setError("");
    try {
      onChange(await setWidgetPublished(widget.id, !live));
    } catch (err) {
      setError(messageOf(err, "Couldn't change the status. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border p-5">
      <div>
        <p className="font-semibold">{live ? "Live on your website" : "Not live yet"}</p>
        <p className="text-sm text-muted-foreground">
          {live
            ? "Visitors on allowed websites can chat with this assistant."
            : "Publish when the code is installed. Visitors see nothing until then."}
        </p>
      </div>
      <Button variant={live ? "outline" : "default"} onClick={toggle} disabled={busy}>
        {live ? "Pause widget" : "Publish widget"}
      </Button>
      {error && <Notice kind="error">{error}</Notice>}
    </div>
  );
}

// Verification comes from the server: "installed" only after the widget loader has
// recorded a real visit. Until then the page says it is waiting, and it polls.
export function InstallCheck({ widget }: { widget: Widget }) {
  const [lastLoaded, setLastLoaded] = useState<string | null | undefined>(undefined);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const verified = Boolean(lastLoaded);

  useEffect(() => {
    if (verified) return;
    let cancelled = false;
    const run = () => {
      setChecking(true);
      getWidgetAnalytics(widget.id)
        .then((analytics) => {
          if (cancelled) return;
          setLastLoaded(analytics.last_loaded_at);
          setError("");
        })
        .catch((err) => {
          if (!cancelled) setError(messageOf(err, "Couldn't check for visits. Try again."));
        })
        .finally(() => {
          if (!cancelled) setChecking(false);
        });
    };
    run();
    const timer = window.setInterval(run, 15000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [widget.id, reloadKey, verified]);

  return (
    <section className="space-y-4">
      <h2 className="text-xl font-semibold">Step 4 · Verify the install</h2>
      {verified ? (
        <Notice>{`Installed. The widget loaded on your website ${when(lastLoaded)}.`}</Notice>
      ) : (
        <div className="space-y-3 rounded-xl border border-border p-5">
          <p className="font-semibold" role="status">
            {lastLoaded === undefined && !error
              ? "Checking for visits…"
              : "Waiting for first visit"}
          </p>
          <p className="text-sm text-muted-foreground">
            {widget.status === "published"
              ? "Open a page where you pasted the code. This check runs every 15 seconds and reports success only after a real visit is recorded."
              : "Publish the widget in Step 3. Visits are only recorded for live widgets."}
          </p>
          <Button
            variant="outline"
            size="sm"
            disabled={checking}
            onClick={() => setReloadKey((k) => k + 1)}
          >
            {checking ? "Checking…" : "Check again"}
          </Button>
        </div>
      )}
      {error && <Notice kind="error">{error}</Notice>}
    </section>
  );
}
