import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import {
  createApiKey,
  deleteApiKey,
  listApiKeys,
  type ApiKey,
  type ScopeOption,
} from "@/lib/api/api-keys";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { GrowthPage } from "./studio-growth-ui";
import { Loading, Notice } from "./studio-ui";
import { when } from "@/lib/studio-helpers";

export function ApiKeysPage() {
  const workspace = useStudioWorkspace();
  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [scopes, setScopes] = useState<ScopeOption[]>([]);
  const [name, setName] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [created, setCreated] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // A workspace switch must not keep the previous workspace's keys (or a
  // one-time created secret) on screen or actionable.
  const [keysFor, setKeysFor] = useState(workspace.id);
  if (keysFor !== workspace.id) {
    setKeysFor(workspace.id);
    setKeys(null);
    setScopes([]);
    setCreated(null);
    setError("");
  }

  async function load(projectId: string) {
    const list = await listApiKeys(projectId);
    setKeys(list.keys);
    setScopes(list.scopes);
  }

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    listApiKeys(workspace.id)
      .then((list) => {
        if (cancelled) return;
        setKeys(list.keys);
        setScopes(list.scopes);
      })
      .catch((err) => {
        if (!cancelled) setError(messageOf(err, "Couldn't load API keys."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id]);

  function togglePick(scope: string) {
    setPicked((p) => (p.includes(scope) ? p.filter((s) => s !== scope) : [...p, scope]));
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!workspace.id) return;
    setError("");
    setCreated(null);
    if (name.trim().length < 2) return setError("Name the key with at least 2 characters.");
    if (picked.length === 0) return setError("Choose at least one permission.");
    setBusy(true);
    try {
      const result = await createApiKey(workspace.id, { name: name.trim(), scopes: picked });
      setCreated(result.key);
      setName("");
      setPicked([]);
      await load(workspace.id);
    } catch (err) {
      setError(messageOf(err, "Couldn't create the key."));
    } finally {
      setBusy(false);
    }
  }

  async function revoke(key: ApiKey) {
    if (!workspace.id) return;
    if (!window.confirm(`Revoke "${key.name}"? Apps using it will stop working.`)) return;
    setError("");
    try {
      await deleteApiKey(key.id);
      await load(workspace.id);
    } catch (err) {
      setError(messageOf(err, "Couldn't revoke this key."));
    }
  }

  return (
    <StudioFrame>
      <GrowthPage>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">API keys</h1>
        <p className="mt-2 text-muted-foreground">
          For developers only: a key lets another app connect to OraOne. Most businesses never need
          this page. A key is shown once, when created — treat it like a password.
        </p>
        {workspace.error && (
          <div className="mt-4">
            <Notice kind="error">{workspace.error}</Notice>
          </div>
        )}
        {error && (
          <div className="mt-4">
            <Notice kind="error">{error}</Notice>
          </div>
        )}
        {created && (
          <div className="mt-4">
            <Notice>
              Copy this key now. It won't be shown again:{" "}
              <code className="break-all">{created}</code>
            </Notice>
          </div>
        )}
        {workspace.loaded && !workspace.id && !workspace.error && (
          <p className="mt-6 text-muted-foreground">Create a workspace to issue API keys.</p>
        )}
        {workspace.id && (
          <div className="mt-5 grid gap-6 md:grid-cols-[1fr_1.2fr]">
            <form
              onSubmit={create}
              className="grid content-start gap-3 rounded-xl border border-border bg-card p-5 shadow-sm"
            >
              <h2 className="text-xl font-semibold">Create a key</h2>
              <label htmlFor="key-name" className="text-sm">
                Name
              </label>
              <input
                id="key-name"
                className="rounded-md border border-input bg-background px-3 py-2"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Website integration"
              />
              <fieldset className="grid gap-2">
                <legend className="text-sm">Permissions</legend>
                {scopes.map((s) => (
                  <label key={s.scope} className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={picked.includes(s.scope)}
                      onChange={() => togglePick(s.scope)}
                    />
                    {s.label} <span className="text-muted-foreground">({s.scope})</span>
                  </label>
                ))}
              </fieldset>
              <Button type="submit" disabled={busy}>
                Create key
              </Button>
            </form>
            <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
              <h2 className="text-xl font-semibold">Existing keys</h2>
              {keys === null && !error ? (
                <div className="mt-3">
                  <Loading label="Loading keys…" />
                </div>
              ) : keys && keys.length === 0 ? (
                <p className="mt-2 text-sm text-muted-foreground">No keys yet.</p>
              ) : keys ? (
                <ul className="mt-3 grid gap-2">
                  {keys.map((k) => (
                    <li
                      key={k.id}
                      className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2"
                    >
                      <span>
                        <strong className="block">{k.name}</strong>
                        <span className="text-sm text-muted-foreground">
                          {k.prefix}… · {k.scopes.length} permission(s) · last used{" "}
                          {when(k.last_used_at)}
                        </span>
                      </span>
                      <Button variant="outline" size="sm" onClick={() => revoke(k)}>
                        Revoke
                      </Button>
                    </li>
                  ))}
                </ul>
              ) : null}
            </section>
          </div>
        )}
      </GrowthPage>
    </StudioFrame>
  );
}
