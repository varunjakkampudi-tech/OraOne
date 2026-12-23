import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowLeft, Globe } from "lucide-react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import { getAgent, type Agent } from "@/lib/api/studio";
import { createWidget, listWidgets, type Widget } from "@/lib/api/widgets";
import { ProductGuide } from "./product-guide";
import { Loading, Notice } from "./studio-ui";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { InstallPanel } from "./studio-install-code";
import { WidgetBranding, WidgetSettings } from "./studio-install-widget";
import { InstallCheck, Publishing } from "./studio-install-publish";
import { OraCore } from "./studio-core";

// Connects one assistant to a website. The owner creates a chat widget for the
// assistant, lists the domains allowed to load it, publishes it, and copies the
// install code: a script tag, the browser SDK, or a React/Next.js component.

export function StudioInstall({ assistantId }: { assistantId: string }) {
  const workspace = useStudioWorkspace();
  const [agent, setAgent] = useState<Agent | null | undefined>(undefined);
  const [widget, setWidget] = useState<Widget | null | undefined>(undefined);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!workspace.loaded || !workspace.id) return;
    let cancelled = false;
    Promise.all([getAgent(assistantId), listWidgets(workspace.id)])
      .then(([found, list]) => {
        if (cancelled) return;
        setAgent(found);
        setWidget(list.items.find((w) => w.agent_id === assistantId) ?? null);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(messageOf(err, "Couldn't load this assistant."));
        setAgent(null);
      });
    return () => {
      cancelled = true;
    };
  }, [assistantId, workspace.loaded, workspace.id]);

  async function create() {
    if (!workspace.id || !agent) return;
    setCreating(true);
    setError("");
    try {
      setWidget(
        await createWidget(workspace.id, {
          name: `${agent.name} on website`,
          agent_id: assistantId,
          domains: [],
        }),
      );
    } catch (err) {
      setError(messageOf(err, "Couldn't create the widget. Please try again."));
    } finally {
      setCreating(false);
    }
  }

  const back = (
    <Link
      to="/studio/assistants/$id"
      params={{ id: assistantId }}
      className="inline-flex items-center gap-2 text-sm font-medium hover:underline"
    >
      <ArrowLeft className="size-4" />
      Back to assistant
    </Link>
  );

  // No workspace is derived from the workspace state, not copied into local
  // state by an effect. A failed load sets agent to null while widget is
  // still undefined, so the error case is checked before the loading case;
  // otherwise a failure would show the loading screen forever.
  const missingWorkspace = workspace.loaded && !workspace.id;
  if (missingWorkspace || agent === null) {
    return (
      <StudioFrame>
        <OraCore>
          <Notice kind="error">
            {missingWorkspace
              ? workspace.error || "Create a workspace first."
              : error || "This assistant doesn't exist or you don't have access to it."}
          </Notice>
        </OraCore>
      </StudioFrame>
    );
  }
  if (agent === undefined || widget === undefined) {
    return (
      <StudioFrame>
        <OraCore>
          <Loading label="Loading install options…" />
        </OraCore>
      </StudioFrame>
    );
  }

  return (
    <StudioFrame>
      <OraCore>
        <div className="space-y-5">
          {back}
          <header className="space-y-2">
            <p className="text-sm font-medium text-primary">Install</p>
            <h1 className="text-3xl font-semibold tracking-tight">
              Add {agent.name} to your website
            </h1>
            <p className="max-w-2xl text-muted-foreground">
              Create a chat widget for this assistant, allow your domains, then paste one line of
              code.
            </p>
          </header>

          <ProductGuide
            whatItDoes="Gives you one line of code that loads this assistant's chat on your website. The check at Step 4 tells you when a real visit has loaded it."
            needs={[
              "Access to the code of each page where the chat should appear.",
              "Your website addresses, listed under Allowed websites in Step 1.",
              "The widget published in Step 3. Visits are only recorded for live widgets.",
            ]}
            terms={[
              {
                term: "Allowed websites",
                meaning:
                  "When this list is required, the chat only loads on these websites and their subdomains.",
              },
              {
                term: "Script line",
                meaning:
                  "The line of code that loads the chat. Paste it just before the closing </body> tag.",
              },
              {
                term: "Waiting for first visit",
                meaning:
                  "No visit has been recorded yet. The check runs every 15 seconds and succeeds only after a real visit.",
              },
              {
                term: "Installed",
                meaning: "A visit to a live page with the code was recorded.",
              },
            ]}
            termsHeading="Install terms"
          />

          {error && <Notice kind="error">{error}</Notice>}

          {!widget ? (
            <section className="space-y-4 rounded-xl border border-border p-6">
              <h2 className="text-xl font-semibold">Step 1 · Create the chat widget</h2>
              <p className="text-muted-foreground">
                The widget connects this assistant to your site and uses your workspace knowledge.
              </p>
              <Button onClick={create} disabled={creating}>
                {creating ? "Creating…" : "Create chat widget"}
              </Button>
            </section>
          ) : (
            <>
              <section className="space-y-4">
                <h2 className="text-xl font-semibold">Step 1 · Allow your websites</h2>
                <WidgetSettings widget={widget} onChange={setWidget} />
              </section>
              <WidgetBranding widget={widget} onChange={setWidget} />
              <section className="space-y-4">
                <h2 className="text-xl font-semibold">Step 2 · Install the code</h2>
                <InstallPanel widget={widget} />
              </section>
              <section className="space-y-4">
                <h2 className="text-xl font-semibold">Step 3 · Publish</h2>
                {widget.allowed_domains_required && widget.domains.length === 0 && (
                  <Notice kind="error">
                    Add at least one allowed website in Step 1. Until then, visitors on your site
                    will see nothing.
                  </Notice>
                )}
                <Publishing widget={widget} onChange={setWidget} />
                <p className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Globe className="size-4" aria-hidden="true" />
                  Need a server-side or REST integration? Create a key under API keys.
                </p>
              </section>
              <InstallCheck widget={widget} />
            </>
          )}
        </div>
      </OraCore>
    </StudioFrame>
  );
}
