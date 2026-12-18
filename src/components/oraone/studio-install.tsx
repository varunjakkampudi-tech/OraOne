import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowLeft, Check, Copy, Globe, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import { getAgent, type Agent } from "@/lib/api/studio";
import {
  createWidget,
  getWidgetAnalytics,
  listWidgets,
  setWidgetPublished,
  updateWidgetBranding,
  updateWidgetDomains,
  type Widget,
} from "@/lib/api/widgets";
import { ProductGuide } from "./product-guide";
import { Loading, Notice } from "./studio-ui";
import { when } from "@/lib/studio-helpers";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";

// Connects one assistant to a website. The owner creates a chat widget for the
// assistant, lists the domains allowed to load it, publishes it, and copies the
// install code: a script tag, the browser SDK, or a React/Next.js component.

type Tab = "script" | "sdk" | "react";

const TABS: { id: Tab; label: string }[] = [
  { id: "script", label: "Script tag" },
  { id: "sdk", label: "Browser SDK" },
  { id: "react", label: "React / Next.js" },
];

// The loader is served by the same origin as this app, which proxies /api to the
// backend, so the snippet needs no extra configuration in any environment.
function embedTag(publicKey: string): string {
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  return `<script src="${origin}/widget.js" data-widget-id="${publicKey}" async></script>`;
}

function sdkCode(widget: Widget): string {
  return [
    embedTag(widget.public_key),
    "<script>",
    "  // Available after the widget script has loaded.",
    "  window.addEventListener('load', function () {",
    "    window.OraOne.identify({ plan: 'pro' }); // optional, non-secret context",
    "    document.querySelector('#help-button').addEventListener('click', function () {",
    "      window.OraOne.open();",
    "    });",
    "  });",
    "</script>",
  ].join("\n");
}

function reactCode(widget: Widget): string {
  return [
    "import { useEffect } from 'react';",
    "",
    "// Load the widget once. It renders its own launcher.",
    "export function OraOneChat() {",
    "  useEffect(() => {",
    "    const script = document.createElement('script');",
    `    script.src = '${typeof window === "undefined" ? "" : window.location.origin}/widget.js';`,
    `    script.setAttribute('data-widget-id', '${widget.public_key}');`,
    "    script.async = true;",
    "    document.body.appendChild(script);",
    "    return () => {",
    "      window.OraOne?.destroy();",
    "      script.remove();",
    "    };",
    "  }, []);",
    "  return null;",
    "}",
  ].join("\n");
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button
        variant="outline"
        size="sm"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(text);
            setState("copied");
            window.setTimeout(() => setState("idle"), 2000);
          } catch {
            setState("failed");
          }
        }}
      >
        {state === "copied" ? <Check /> : <Copy />}
        {state === "copied" ? "Copied" : label}
      </Button>
      {state === "failed" && (
        <span role="alert" className="text-sm font-medium text-destructive">
          Copy failed — select the code above and copy it manually.
        </span>
      )}
    </span>
  );
}

function CodeBlock({ code, label }: { code: string; label: string }) {
  return (
    <div className="space-y-3">
      <pre
        tabIndex={0}
        aria-label={label}
        className="overflow-x-auto rounded-lg bg-muted p-4 text-sm leading-relaxed [overflow-wrap:anywhere] whitespace-pre-wrap"
      >
        <code>{code}</code>
      </pre>
      <CopyButton text={code} label="Copy code" />
    </div>
  );
}

function InstallPanel({ widget }: { widget: Widget }) {
  const [tab, setTab] = useState<Tab>("script");
  const code =
    tab === "script"
      ? embedTag(widget.public_key)
      : tab === "sdk"
        ? sdkCode(widget)
        : reactCode(widget);

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Install options" className="flex flex-wrap gap-2">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => setTab(item.id)}
            className={`rounded-full border px-4 py-2 text-sm font-medium ${
              tab === item.id
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
      <p className="text-muted-foreground">
        {tab === "script" &&
          "Paste this line before the closing </body> tag of every page where the chat should appear."}
        {tab === "sdk" &&
          "Use the SDK to open the chat from your own button, or to send messages and pass non-secret visitor details."}
        {tab === "react" &&
          "Add this component to your app once. It loads the widget on the client."}
      </p>
      <CodeBlock code={code} label={`${TABS.find((t) => t.id === tab)?.label} code`} />
      {tab === "sdk" && (
        <p className="text-sm text-muted-foreground">
          SDK methods: <code>open()</code>, <code>close()</code>, <code>toggle()</code>,{" "}
          <code>send(text)</code>, <code>identify(context)</code>, <code>destroy()</code>.
        </p>
      )}
    </div>
  );
}

function WidgetSettings({ widget, onChange }: { widget: Widget; onChange: (w: Widget) => void }) {
  const [domains, setDomains] = useState(widget.domains.join("\n"));
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    setMessage("");
    setError("");
    try {
      const list = domains
        .split(/[\n,]/)
        .map((d) => d.trim())
        .filter(Boolean);
      onChange(await updateWidgetDomains(widget.id, list));
      setMessage("Domains saved.");
    } catch (err) {
      setError(messageOf(err, "Couldn't save the domains. Nothing was changed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      <label
        htmlFor="widget-domains"
        className="block text-sm font-semibold uppercase tracking-wide text-muted-foreground"
      >
        Allowed websites
      </label>
      <p className="text-sm text-muted-foreground">
        One domain per line, for example <code>example.com</code>.{" "}
        {widget.allowed_domains_required
          ? "The widget only loads on these domains and subdomains, so add each site that will show it."
          : "Leave empty to allow any site in this environment."}
      </p>
      <textarea
        id="widget-domains"
        value={domains}
        onChange={(e) => setDomains(e.target.value)}
        rows={3}
        className="w-full rounded-lg border border-input bg-background p-3 text-base"
      />
      <div className="flex items-center gap-3">
        <Button onClick={save} disabled={busy}>
          Save domains
        </Button>
        {message && (
          <span role="status" className="text-sm">
            {message}
          </span>
        )}
        {error && (
          <span role="alert" className="text-sm font-medium text-destructive">
            {error}
          </span>
        )}
      </div>
    </div>
  );
}

// Widget branding. updateWidgetBranding merges the edited fields into the
// current theme/settings, because PUT /widgets/{id} replaces them wholesale.
function themeValue(widget: Widget, key: string, fallback: string): string {
  const value = widget.theme?.[key];
  return typeof value === "string" && value ? value : fallback;
}
function settingValue(widget: Widget, key: string, fallback: string): string {
  const value = widget.settings?.[key];
  return typeof value === "string" ? value : fallback;
}

function WidgetBranding({ widget, onChange }: { widget: Widget; onChange: (w: Widget) => void }) {
  const [primary, setPrimary] = useState(themeValue(widget, "primary_color", "#4F46E5"));
  const [bubble, setBubble] = useState(themeValue(widget, "bubble_color", "#4F46E5"));
  const [mode, setMode] = useState(themeValue(widget, "mode", "light"));
  const [company, setCompany] = useState(settingValue(widget, "company_name", ""));
  const [agentName, setAgentName] = useState(settingValue(widget, "agent_name", "Ora AI"));
  const [welcome, setWelcome] = useState(
    settingValue(widget, "welcome_message", "Hi! How can I help you today?"),
  );
  const [placeholder, setPlaceholder] = useState(
    settingValue(widget, "input_placeholder", "Ask a question…"),
  );
  const [showBranding, setShowBranding] = useState(widget.settings?.["show_branding"] !== false);
  const [collectLeads, setCollectLeads] = useState(widget.settings?.["collect_leads"] !== false);
  const [enableEscalation, setEnableEscalation] = useState(
    widget.settings?.["enable_escalation"] !== false,
  );
  const [offline, setOffline] = useState(settingValue(widget, "offline_message", ""));
  const [position, setPosition] = useState(widget.position || "bottom-right");
  const [suggested, setSuggested] = useState(() => {
    const value = widget.settings?.["suggested_questions"];
    return Array.isArray(value) ? value.filter((v) => typeof v === "string").join("\n") : "";
  });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMessage("");
    setError("");
    try {
      const updated = await updateWidgetBranding(widget, {
        position,
        theme: { primary_color: primary, bubble_color: bubble, mode },
        settings: {
          company_name: company.trim() || null,
          agent_name: agentName.trim() || "Ora AI",
          welcome_message: welcome.trim(),
          input_placeholder: placeholder.trim() || "Ask a question…",
          show_branding: showBranding,
          collect_leads: collectLeads,
          enable_escalation: enableEscalation,
          offline_message: offline.trim() || null,
          suggested_questions: suggested
            .split("\n")
            .map((q) => q.trim())
            .filter(Boolean)
            .slice(0, 4),
        },
      });
      onChange(updated);
      setMessage("Branding saved. Visitors see it the next time the widget loads.");
    } catch (err) {
      setError(messageOf(err, "Couldn't save branding. Nothing was changed."));
    } finally {
      setBusy(false);
    }
  }

  const field =
    "rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring";
  return (
    <form onSubmit={save} className="grid gap-4 rounded-xl border border-border p-5">
      <div>
        <h3 className="text-base font-semibold">Brand the widget</h3>
        <p className="mt-1 text-sm text-muted-foreground">
          Colours and wording visitors see. Saving needs an owner or admin role.
        </p>
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="grid gap-1 text-sm">
          <label htmlFor="widget-primary">Main colour</label>
          <span className="flex items-center gap-2">
            <input
              id="widget-primary"
              type="color"
              className="h-10 w-14 shrink-0 rounded-md border border-input bg-background p-1"
              value={primary}
              onChange={(e) => setPrimary(e.target.value)}
            />
            <span className="text-muted-foreground">{primary}</span>
          </span>
        </div>
        <div className="grid gap-1 text-sm">
          <label htmlFor="widget-bubble">Chat bubble colour</label>
          <span className="flex items-center gap-2">
            <input
              id="widget-bubble"
              type="color"
              className="h-10 w-14 shrink-0 rounded-md border border-input bg-background p-1"
              value={bubble}
              onChange={(e) => setBubble(e.target.value)}
            />
            <span className="text-muted-foreground">{bubble}</span>
          </span>
        </div>
        <div className="grid gap-1 text-sm">
          <label htmlFor="widget-mode">Appearance</label>
          <select
            id="widget-mode"
            className={field}
            value={mode}
            onChange={(e) => setMode(e.target.value)}
          >
            <option value="light">Light</option>
            <option value="dark">Dark</option>
            <option value="auto">Match visitor device</option>
          </select>
        </div>
      </div>
      <div
        aria-hidden="true"
        className="flex items-center gap-3 rounded-lg border border-border p-4"
      >
        <span
          className="grid size-11 shrink-0 place-items-center rounded-full text-sm font-bold text-white"
          style={{ backgroundColor: bubble }}
        >
          {agentName.trim().charAt(0).toUpperCase() || "O"}
        </span>
        <span className="min-w-0">
          <span className="block truncate font-medium" style={{ color: primary }}>
            {agentName || "Ora AI"}
            {company ? <span className="text-muted-foreground"> · {company}</span> : null}
          </span>
          <span className="block truncate text-sm text-muted-foreground">{welcome}</span>
        </span>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="grid gap-1 text-sm">
          <label htmlFor="widget-company">Business name (optional)</label>
          <input
            id="widget-company"
            className={field}
            value={company}
            maxLength={120}
            onChange={(e) => setCompany(e.target.value)}
            placeholder="Your business"
          />
        </div>
        <div className="grid gap-1 text-sm">
          <label htmlFor="widget-agent-name">Assistant display name</label>
          <input
            id="widget-agent-name"
            className={field}
            value={agentName}
            maxLength={80}
            onChange={(e) => setAgentName(e.target.value)}
          />
        </div>
        <div className="grid gap-1 text-sm">
          <label htmlFor="widget-welcome">Welcome message</label>
          <input
            id="widget-welcome"
            className={field}
            value={welcome}
            maxLength={300}
            onChange={(e) => setWelcome(e.target.value)}
          />
        </div>
        <div className="grid gap-1 text-sm">
          <label htmlFor="widget-placeholder">Input placeholder</label>
          <input
            id="widget-placeholder"
            className={field}
            value={placeholder}
            maxLength={120}
            onChange={(e) => setPlaceholder(e.target.value)}
          />
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="grid gap-1 text-sm">
          <label htmlFor="widget-suggested">Suggested questions (one per line, up to 4)</label>
          <textarea
            id="widget-suggested"
            className={field}
            rows={3}
            value={suggested}
            maxLength={600}
            onChange={(e) => setSuggested(e.target.value)}
            placeholder={"What are your prices?\nHow do I book?"}
          />
        </div>
        <div className="grid gap-4">
          <div className="grid gap-1 text-sm">
            <label htmlFor="widget-offline">Offline message (optional)</label>
            <input
              id="widget-offline"
              className={field}
              value={offline}
              maxLength={300}
              onChange={(e) => setOffline(e.target.value)}
              placeholder="This chat is not available right now."
            />
          </div>
          <div className="grid gap-1 text-sm">
            <label htmlFor="widget-position">Position on the page</label>
            <select
              id="widget-position"
              className={field}
              value={position}
              onChange={(e) => setPosition(e.target.value)}
            >
              <option value="bottom-right">Bottom right</option>
              <option value="bottom-left">Bottom left</option>
            </select>
          </div>
        </div>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1 size-4 shrink-0 accent-primary"
          checked={collectLeads}
          onChange={(e) => setCollectLeads(e.target.checked)}
        />
        <span>
          Ask visitors for contact details after the first answer.{" "}
          <span className="text-muted-foreground">
            Details land on the lead in your inbox so you can follow up.
          </span>
        </span>
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1 size-4 shrink-0 accent-primary"
          checked={enableEscalation}
          onChange={(e) => setEnableEscalation(e.target.checked)}
        />
        <span>
          Show a “Talk to a person” option.{" "}
          <span className="text-muted-foreground">
            It collects contact details and flags the conversation for your team.
          </span>
        </span>
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1 size-4 shrink-0 accent-primary"
          checked={showBranding}
          onChange={(e) => setShowBranding(e.target.checked)}
        />
        <span>
          Show “Powered by OraOne” in the widget.{" "}
          <span className="text-muted-foreground">
            Your plan decides whether this can be turned off; the server keeps the setting it
            allows.
          </span>
        </span>
      </label>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={busy}>
          {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          Save branding
        </Button>
        {message && (
          <span role="status" className="text-sm">
            {message}
          </span>
        )}
        {error && (
          <span role="alert" className="text-sm font-medium text-destructive">
            {error}
          </span>
        )}
      </div>
    </form>
  );
}

function Publishing({ widget, onChange }: { widget: Widget; onChange: (w: Widget) => void }) {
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
function InstallCheck({ widget }: { widget: Widget }) {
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

export function StudioInstall({ assistantId }: { assistantId: string }) {
  const workspace = useStudioWorkspace();
  const [agent, setAgent] = useState<Agent | null | undefined>(undefined);
  const [widget, setWidget] = useState<Widget | null | undefined>(undefined);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!workspace.loaded) return;
    if (!workspace.id) {
      setError(workspace.error || "Create a workspace first.");
      setAgent(null);
      return;
    }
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
  }, [assistantId, workspace.loaded, workspace.id, workspace.error]);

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

  if (agent === undefined || widget === undefined) {
    return (
      <StudioFrame>
        <Loading label="Loading install options…" />
      </StudioFrame>
    );
  }
  if (agent === null) {
    return (
      <StudioFrame>
        <Notice kind="error">
          {error || "This assistant doesn't exist or you don't have access to it."}
        </Notice>
      </StudioFrame>
    );
  }

  return (
    <StudioFrame>
      <div className="space-y-8">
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
                  Add at least one allowed website in Step 1. Until then, visitors on your site will
                  see nothing.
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
    </StudioFrame>
  );
}
