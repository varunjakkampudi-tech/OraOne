import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import {
  connectIntegration,
  disconnectIntegration,
  listIntegrations,
  syncIntegration,
  type IntegrationCatalogEntry,
} from "@/lib/api/integrations";
import { canSync, primaryAction, rowStatusLabel, setupStatusTone } from "@/lib/integration-status";
import { ProductGuide } from "./product-guide";
import { Loading, Notice } from "./studio-ui";
import { when } from "@/lib/studio-helpers";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { GrowthPage } from "./studio-growth-ui";
import { HowToConnect, StatusPill, WorkspaceGate } from "./studio-integrations-shared";

export { WebhooksPage } from "./studio-integrations-webhooks";

// Live integrations and webhooks under /studio. Connecting uses the provider's
// real OAuth flow; nothing is marked connected unless the API says so.

const OAUTH_ERROR_MESSAGES: Record<string, string> = {
  not_configured:
    "This integration is not configured yet. An administrator must add its OAuth app credentials on the server. Nothing was connected.",
  provider_denied: "The provider did not grant access. Nothing was connected.",
  invalid_state: "This connection link expired or was already used. Start the connection again.",
  token_exchange_failed: "The provider rejected the connection. Nothing was connected; try again.",
  unknown_provider: "This integration is not available. Nothing was connected.",
  missing_code: "The connection could not be completed. Nothing was connected.",
};

const OAUTH_ERROR_DEFAULT = "The connection could not be completed. Nothing was connected.";

// The OAuth callback returns here with ?connected=… or ?error=… (see the API).
// Studio routes render on the client only, so the return message is read once
// as initial state; an effect then clears the query so a reload doesn't
// repeat it. Nothing is shown as connected unless the API list says so.
function readOAuthReturn(): { notice: string; error: string } {
  try {
    const params = new URLSearchParams(window.location.search);
    if (params.get("connected")) {
      return {
        notice: "The connection was approved. The status below reflects the saved connection.",
        error: "",
      };
    }
    const failure = params.get("error");
    if (failure) {
      return {
        notice: "",
        error: Object.prototype.hasOwnProperty.call(OAUTH_ERROR_MESSAGES, failure)
          ? (OAUTH_ERROR_MESSAGES[failure] ?? OAUTH_ERROR_DEFAULT)
          : OAUTH_ERROR_DEFAULT,
      };
    }
  } catch {
    // No readable URL (non-browser render): no return message to show.
  }
  return { notice: "", error: "" };
}

export function IntegrationsPage() {
  const workspace = useStudioWorkspace();
  const [entries, setEntries] = useState<IntegrationCatalogEntry[] | null>(null);
  const [oauthReturn] = useState(readOAuthReturn);
  const [error, setError] = useState(oauthReturn.error);
  const [reloadKey, setReloadKey] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmProvider, setConfirmProvider] = useState<string | null>(null);
  const [notice, setNotice] = useState(oauthReturn.notice);

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    listIntegrations(workspace.id)
      .then((res) => {
        if (!cancelled) setEntries(res.items);
      })
      .catch((err) => {
        if (!cancelled) setError(messageOf(err, "Couldn't load integrations."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, reloadKey]);

  // Clear the OAuth return query so a reload doesn't repeat the message.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (!params.get("connected") && !params.get("error")) return;
    window.history.replaceState(null, "", window.location.pathname);
  }, []);

  async function connect(entry: IntegrationCatalogEntry) {
    if (!workspace.id) return;
    setBusy(entry.catalog.provider);
    setError("");
    setNotice("");
    try {
      const res = await connectIntegration(workspace.id, entry.catalog.provider);
      if (res.authorize_url) {
        // Leave for the provider's consent screen; the callback returns to the API.
        window.location.assign(res.authorize_url);
        return;
      }
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(messageOf(err, `Couldn't connect ${entry.catalog.name}.`));
    } finally {
      setBusy(null);
    }
  }

  async function sync(entry: IntegrationCatalogEntry) {
    if (!workspace.id || !entry.integration) return;
    setBusy(entry.catalog.provider);
    setError("");
    setNotice("");
    try {
      const job = await syncIntegration(workspace.id, entry.integration.id);
      setNotice(`${entry.catalog.name} sync ${job.status}.`);
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(messageOf(err, `Couldn't sync ${entry.catalog.name}.`));
    } finally {
      setBusy(null);
    }
  }

  async function disconnect(entry: IntegrationCatalogEntry) {
    if (!workspace.id || !entry.integration) return;
    setBusy(entry.catalog.provider);
    setError("");
    setNotice("");
    try {
      await disconnectIntegration(workspace.id, entry.integration.id);
      setConfirmProvider(null);
      setNotice(`${entry.catalog.name} disconnected. Its synced documents were removed.`);
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(messageOf(err, `Couldn't disconnect ${entry.catalog.name}.`));
    } finally {
      setBusy(null);
    }
  }

  const connectedCount = entries?.filter((e) => e.integration?.status === "connected").length ?? 0;

  return (
    <StudioFrame>
      <GrowthPage>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Integrations</h1>
        <p className="mt-2 text-muted-foreground">
          Connect the tools that feed your assistants. Status comes from the server: providers that
          are planned or still need setup cannot be connected yet.
        </p>
        <ProductGuide
          whatItDoes="Lists the tools that can be linked to your workspace, with the status of each one. Only tools marked Connected are linked right now."
          needs={[
            "Some tools need account setup on the server before they can be connected. Those show Needs setup.",
            "Planned tools are not available yet and cannot be connected.",
            "To connect a tool, press its Connect button and finish the sign-in it asks for.",
          ]}
          terms={[
            {
              term: "Connected",
              meaning: "The tool is linked to your workspace. You can disconnect it at any time.",
            },
            {
              term: "Not connected",
              meaning: "The tool can be connected now. Nothing is linked yet.",
            },
            {
              term: "Needs setup",
              meaning: "The tool cannot be connected yet. It needs account setup first.",
            },
            { term: "Planned", meaning: "The tool is not available yet and cannot be connected." },
          ]}
          termsHeading="Status meanings"
        />
        <WorkspaceGate workspace={workspace}>
          {error && (
            <div className="mt-4">
              <Notice kind="error">{error}</Notice>
            </div>
          )}
          {notice && (
            <div className="mt-4">
              <Notice>{notice}</Notice>
            </div>
          )}
          {entries === null && !error ? (
            <div className="mt-6">
              <Loading label="Loading integrations…" />
            </div>
          ) : entries && entries.length === 0 ? (
            <p className="mt-6 text-muted-foreground">No integrations are available yet.</p>
          ) : entries ? (
            <>
              <p className="mt-6 text-sm text-muted-foreground">{connectedCount} connected</p>
              <ul className="mt-3 grid gap-3 sm:grid-cols-2" aria-label="Integrations">
                {entries.map((entry) => {
                  const { catalog, integration } = entry;
                  const connected = integration?.status === "connected";
                  const isBusy = busy === catalog.provider;
                  return (
                    <li
                      key={catalog.provider}
                      className="rounded-lg border border-border bg-card p-4 shadow-sm"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <h2 className="font-semibold">{catalog.name}</h2>
                          <span className="text-sm text-muted-foreground">
                            {catalog.category} · {catalog.type}
                          </span>
                        </div>
                        <StatusPill
                          tone={
                            integration && !connected ? "warn" : setupStatusTone(entry.setup_status)
                          }
                        >
                          {rowStatusLabel(entry)}
                        </StatusPill>
                      </div>
                      <p className="mt-2 text-sm text-muted-foreground">{catalog.description}</p>
                      {!integration &&
                        (entry.setup_status !== "not_connected" || catalog.auth === "webhook") && (
                          <p className="mt-2 text-sm text-muted-foreground">
                            {entry.setup_message}
                          </p>
                        )}
                      <HowToConnect entry={entry} />
                      {integration && (
                        <dl className="mt-3 grid gap-1 text-sm text-muted-foreground">
                          <div>Account: {integration.external_account || "—"}</div>
                          <div>Last synced: {when(integration.last_synced_at)}</div>
                          {integration.last_error && (
                            <div className="text-destructive">Error: {integration.last_error}</div>
                          )}
                        </dl>
                      )}
                      <div className="mt-4 flex flex-wrap gap-2">
                        {integration ? (
                          <>
                            {catalog.sync_available ? (
                              <Button
                                variant="outline"
                                size="sm"
                                disabled={isBusy || !canSync(entry)}
                                onClick={() => sync(entry)}
                              >
                                Sync now
                              </Button>
                            ) : (
                              <Button variant="outline" size="sm" disabled>
                                Sync planned
                              </Button>
                            )}
                            {confirmProvider === catalog.provider ? (
                              <>
                                <Button
                                  variant="destructive"
                                  size="sm"
                                  disabled={isBusy}
                                  onClick={() => disconnect(entry)}
                                >
                                  Confirm disconnect
                                </Button>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => setConfirmProvider(null)}
                                >
                                  Cancel
                                </Button>
                              </>
                            ) : (
                              <Button
                                variant="outline"
                                size="sm"
                                disabled={isBusy}
                                onClick={() => setConfirmProvider(catalog.provider)}
                              >
                                Disconnect
                              </Button>
                            )}
                          </>
                        ) : primaryAction(entry) === "connect" ? (
                          <Button size="sm" disabled={isBusy} onClick={() => connect(entry)}>
                            {isBusy ? "Connecting…" : "Connect"}
                          </Button>
                        ) : primaryAction(entry) === "set_up_on_webhooks" ? (
                          <Button variant="outline" size="sm" asChild>
                            <Link to="/studio/webhooks">Set up on Webhooks</Link>
                          </Button>
                        ) : (
                          <Button size="sm" disabled>
                            {primaryAction(entry) === "needs_setup" ? "Needs setup" : "Planned"}
                          </Button>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </>
          ) : null}
        </WorkspaceGate>
      </GrowthPage>
    </StudioFrame>
  );
}
