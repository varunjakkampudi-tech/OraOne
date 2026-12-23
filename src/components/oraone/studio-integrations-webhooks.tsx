import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import {
  createWebhook,
  deleteWebhook,
  listWebhookDeliveries,
  listWebhooks,
  rotateWebhookSecret,
  testWebhook,
  updateWebhook,
  type Webhook,
  type WebhookDelivery,
  type WebhookEventInfo,
  type WebhookWithSecret,
} from "@/lib/api/webhooks";
import { Loading, Notice } from "./studio-ui";
import { when } from "@/lib/studio-helpers";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { GrowthPage } from "./studio-growth-ui";
import { StatusPill, WorkspaceGate } from "./studio-integrations-shared";

function SecretBox({ secret, onDismiss }: { secret: string; onDismiss: () => void }) {
  return (
    <div className="mt-4 rounded-lg border border-border bg-muted p-4 text-sm" role="status">
      <p className="font-medium">Signing secret — copy it now. It won&apos;t be shown again.</p>
      <code className="mt-2 block break-all rounded bg-background p-2">{secret}</code>
      <Button variant="outline" size="sm" className="mt-3" onClick={onDismiss}>
        I&apos;ve saved it
      </Button>
    </div>
  );
}

export function WebhooksPage() {
  const workspace = useStudioWorkspace();
  const [hooks, setHooks] = useState<Webhook[] | null>(null);
  const [events, setEvents] = useState<WebhookEventInfo[]>([]);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [secret, setSecret] = useState<{ id: string; value: string } | null>(null);
  const [testResult, setTestResult] = useState<{ id: string; delivery: WebhookDelivery } | null>(
    null,
  );
  const [openDeliveries, setOpenDeliveries] = useState<string | null>(null);
  const [deliveries, setDeliveries] = useState<WebhookDelivery[] | null>(null);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [confirmRotateId, setConfirmRotateId] = useState<string | null>(null);

  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    listWebhooks(workspace.id)
      .then((res) => {
        if (cancelled) return;
        setHooks(res.webhooks);
        setEvents(res.events);
        setError("");
      })
      .catch((err) => {
        if (!cancelled) setError(messageOf(err, "Couldn't load webhooks."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, reloadKey]);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace.id || picked.length === 0) return;
    setCreating(true);
    setCreateError("");
    try {
      const res: WebhookWithSecret = await createWebhook(workspace.id, {
        url: url.trim(),
        events: picked,
        description: description.trim() || undefined,
      });
      setSecret({ id: res.webhook.id, value: res.secret });
      setUrl("");
      setDescription("");
      setPicked([]);
      setReloadKey((k) => k + 1);
    } catch (err) {
      setCreateError(messageOf(err, "Couldn't create this endpoint."));
    } finally {
      setCreating(false);
    }
  }

  async function run(id: string, action: () => Promise<unknown>, fallback: string) {
    setBusy(id);
    setError("");
    try {
      await action();
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(messageOf(err, fallback));
    } finally {
      setBusy(null);
    }
  }

  async function rotate(hook: Webhook) {
    setBusy(hook.id);
    setError("");
    try {
      const res = await rotateWebhookSecret(hook.id);
      setSecret({ id: hook.id, value: res.secret });
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(messageOf(err, "Couldn't rotate the signing secret."));
    } finally {
      setBusy(null);
    }
  }

  async function test(hook: Webhook) {
    setBusy(hook.id);
    setError("");
    try {
      const delivery = await testWebhook(hook.id);
      setTestResult({ id: hook.id, delivery });
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(messageOf(err, "The test delivery couldn't be sent."));
    } finally {
      setBusy(null);
    }
  }

  async function toggleDeliveries(hook: Webhook) {
    if (openDeliveries === hook.id) {
      setOpenDeliveries(null);
      return;
    }
    setOpenDeliveries(hook.id);
    setDeliveries(null);
    try {
      setDeliveries(await listWebhookDeliveries(hook.id));
    } catch (err) {
      setDeliveries([]);
      setError(messageOf(err, "Couldn't load recent deliveries."));
    }
  }

  return (
    <StudioFrame>
      <GrowthPage>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Webhooks</h1>
        <p className="mt-2 text-muted-foreground">
          Send workspace events to your own systems. Each request is signed with the endpoint&apos;s
          secret.
        </p>
        <WorkspaceGate workspace={workspace}>
          {error && (
            <div className="mt-4">
              <Notice kind="error">{error}</Notice>
            </div>
          )}
          {secret && <SecretBox secret={secret.value} onDismiss={() => setSecret(null)} />}

          <form
            onSubmit={create}
            className="mt-6 grid max-w-2xl gap-3 rounded-lg border border-border p-4"
          >
            <h2 className="font-semibold">Add endpoint</h2>
            <label className="grid gap-1 text-sm">
              Endpoint URL
              <input
                type="url"
                required
                maxLength={2048}
                placeholder="https://example.com/webhooks/oraone"
                className="rounded-md border border-input bg-background px-3 py-2"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            </label>
            <label className="grid gap-1 text-sm">
              Description (optional)
              <input
                maxLength={255}
                className="rounded-md border border-input bg-background px-3 py-2"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </label>
            <fieldset className="grid gap-2 text-sm">
              <legend className="mb-1">Events (choose at least one)</legend>
              {events.map((ev) => (
                <label key={ev.event} className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={picked.includes(ev.event)}
                    onChange={(e) =>
                      setPicked((cur) =>
                        e.target.checked ? [...cur, ev.event] : cur.filter((x) => x !== ev.event),
                      )
                    }
                  />
                  <span>
                    <code className="text-sm">{ev.event}</code>
                    <span className="block text-muted-foreground">{ev.description}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            {createError && <Notice kind="error">{createError}</Notice>}
            <div>
              <Button type="submit" disabled={creating || picked.length === 0 || !url.trim()}>
                {creating ? "Adding…" : "Add endpoint"}
              </Button>
            </div>
          </form>

          <div className="mt-5">
            {hooks === null && !error ? (
              <Loading label="Loading webhooks…" />
            ) : hooks && hooks.length === 0 ? (
              <p className="text-muted-foreground">No webhook endpoints yet.</p>
            ) : hooks ? (
              <ul className="grid gap-3" aria-label="Webhook endpoints">
                {hooks.map((hook) => {
                  const active = hook.status === "active";
                  const isBusy = busy === hook.id;
                  return (
                    <li
                      key={hook.id}
                      className="rounded-lg border border-border bg-card p-4 shadow-sm"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="break-all font-medium">{hook.url}</p>
                          {hook.description && (
                            <p className="text-sm text-muted-foreground">{hook.description}</p>
                          )}
                          <p className="mt-1 text-sm text-muted-foreground">
                            {hook.events.length} event{hook.events.length === 1 ? "" : "s"} ·{" "}
                            {hook.failure_count} recent failure{hook.failure_count === 1 ? "" : "s"}{" "}
                            · Last delivery {when(hook.last_delivery_at)}
                            {hook.last_status ? ` · ${hook.last_status}` : ""}
                          </p>
                        </div>
                        <StatusPill tone={active ? "ok" : "warn"}>{hook.status}</StatusPill>
                      </div>
                      <div className="mt-3 flex flex-wrap gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={isBusy || hook.status === "disabled"}
                          onClick={() =>
                            run(
                              hook.id,
                              () =>
                                updateWebhook(hook.id, { status: active ? "paused" : "active" }),
                              "Couldn't change this endpoint.",
                            )
                          }
                        >
                          {active ? "Pause" : "Resume"}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={isBusy}
                          onClick={() => test(hook)}
                        >
                          Send test
                        </Button>
                        {confirmRotateId === hook.id ? (
                          <>
                            <Button
                              variant="destructive"
                              size="sm"
                              disabled={isBusy}
                              onClick={() => {
                                setConfirmRotateId(null);
                                rotate(hook);
                              }}
                            >
                              Confirm rotate — old secret stops working
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => setConfirmRotateId(null)}
                            >
                              Cancel
                            </Button>
                          </>
                        ) : (
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={isBusy}
                            onClick={() => setConfirmRotateId(hook.id)}
                          >
                            Rotate secret
                          </Button>
                        )}
                        <Button variant="outline" size="sm" onClick={() => toggleDeliveries(hook)}>
                          {openDeliveries === hook.id ? "Hide deliveries" : "Recent deliveries"}
                        </Button>
                        {confirmId === hook.id ? (
                          <>
                            <Button
                              variant="destructive"
                              size="sm"
                              disabled={isBusy}
                              onClick={() =>
                                run(
                                  hook.id,
                                  () => deleteWebhook(hook.id),
                                  "Couldn't delete this endpoint.",
                                ).then(() => setConfirmId(null))
                              }
                            >
                              Confirm delete
                            </Button>
                            <Button variant="outline" size="sm" onClick={() => setConfirmId(null)}>
                              Cancel
                            </Button>
                          </>
                        ) : (
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={isBusy}
                            onClick={() => setConfirmId(hook.id)}
                          >
                            Delete
                          </Button>
                        )}
                      </div>
                      {testResult?.id === hook.id && (
                        <p className="mt-3 text-sm" role="status">
                          Test delivery {testResult.delivery.success ? "succeeded" : "failed"}
                          {testResult.delivery.status_code
                            ? ` with HTTP ${testResult.delivery.status_code}`
                            : ""}
                          {testResult.delivery.error ? `: ${testResult.delivery.error}` : "."}
                        </p>
                      )}
                      {openDeliveries === hook.id && (
                        <div className="mt-3 text-sm">
                          {deliveries === null ? (
                            <Loading label="Loading deliveries…" />
                          ) : deliveries.length === 0 ? (
                            <p className="text-muted-foreground">No deliveries yet.</p>
                          ) : (
                            <ul className="grid gap-1">
                              {deliveries.map((d) => (
                                <li key={d.id}>
                                  <code className="text-sm">{d.event}</code> ·{" "}
                                  {d.success ? "delivered" : "failed"}
                                  {d.status_code ? ` (HTTP ${d.status_code})` : ""} · {d.attempts}{" "}
                                  attempt{d.attempts === 1 ? "" : "s"} · {when(d.created_at)}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </div>
        </WorkspaceGate>
      </GrowthPage>
    </StudioFrame>
  );
}
