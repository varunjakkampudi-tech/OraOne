import { useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import { updateWidgetBranding, updateWidgetDomains, type Widget } from "@/lib/api/widgets";

export function WidgetSettings({
  widget,
  onChange,
}: {
  widget: Widget;
  onChange: (w: Widget) => void;
}) {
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

export function WidgetBranding({
  widget,
  onChange,
}: {
  widget: Widget;
  onChange: (w: Widget) => void;
}) {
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
