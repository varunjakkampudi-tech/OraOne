// Split from ../pages.tsx (UI batch B); behavior and exports preserved.
import { useState } from "react";
import { Link, useRouterState } from "@tanstack/react-router";
import {
  Bot,
  Search,
  ArrowRight,
  ArrowUpRight,
  Check,
  CheckCircle2,
  Globe,
  Users,
  Settings,
  BookOpen,
  Copy,
  Send,
  Headphones,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Brand } from "../shell";
import { useWorkspace } from "@/lib/workspace-context";
import { demoAssistants } from "@/lib/oraone";
import { Knowledge } from "./knowledge";
import { Notice, Empty } from "./shared";
import { AnalyticsPage } from "./workspace-admin";
import "../studio-core.css";

const ASSISTANT_CARDS = [
  {
    id: "support",
    name: "Customer Support",
    text: "Helpful answers, grounded in your business knowledge.",
    icon: Headphones,
  },
  {
    id: "sales",
    name: "Sales Assistant",
    text: "Turn website interest into qualified conversations.",
    icon: Users,
  },
  {
    id: "onboarding",
    name: "Onboarding Guide",
    text: "A welcoming first step for every new customer.",
    icon: BookOpen,
  },
] as const;

export function Assistants() {
  const { sample } = useWorkspace();
  const [query, setQuery] = useState("");
  const visible = ASSISTANT_CARDS.filter((a) =>
    (a.name + " " + a.text).toLowerCase().includes(query.trim().toLowerCase()),
  );
  return (
    <>
      <Notice />
      <div className="toolbar">
        <label className="search-field">
          <Search />
          <input
            aria-label="Search assistants"
            placeholder="Search assistants"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
      </div>
      {sample && (
        <p aria-live="polite" className="sr-only">
          {visible.length} of {ASSISTANT_CARDS.length} sample assistants shown
        </p>
      )}
      {sample ? (
        visible.length > 0 ? (
          <div className="assistant-grid">
            {visible.map((a) => {
              const sources = demoAssistants.find((assistant) => assistant.id === a.id)?.sources;
              return (
                <article className="assistant-card" key={a.id}>
                  <div className="product-card-top">
                    <span className="assistant-icon">
                      <a.icon />
                    </span>
                    <span className="status-pill">Sample assistant</span>
                  </div>
                  <h2>{a.name}</h2>
                  <p>{a.text}</p>
                  <div className="assistant-stats">
                    {sources !== undefined && (
                      <span>
                        <BookOpen />
                        {sources} sample sources
                      </span>
                    )}
                    <span>
                      <Globe />
                      Website
                    </span>
                  </div>
                  <div className="assistant-card-actions">
                    <Button asChild variant="outline">
                      <Link
                        to="/app/products/chat/assistants/$id"
                        params={{ id: a.id }}
                        aria-label={`Manage ${a.name}`}
                      >
                        Manage assistant
                        <ArrowRight />
                      </Link>
                    </Button>
                    <Button asChild variant="ghost" size="icon">
                      <Link
                        to="/app/products/chat/assistants/$id/editor"
                        params={{ id: a.id }}
                        title={`Configure ${a.name}`}
                        aria-label={`Configure ${a.name}`}
                      >
                        <Settings />
                      </Link>
                    </Button>
                  </div>
                </article>
              );
            })}
          </div>
        ) : (
          <Empty
            title="No assistants match your search"
            text="Try a different search. All sample assistants are still here."
          />
        )
      ) : (
        <Empty title="Create your first assistant" />
      )}
    </>
  );
}

export function AssistantCreate() {
  const [name, setName] = useState("");
  const [template, setTemplate] = useState("Customer support");
  const [review, setReview] = useState(false);
  return (
    <div className="form-layout">
      <form
        className="settings-form"
        onSubmit={(e) => {
          e.preventDefault();
          setReview(true);
        }}
      >
        <Notice>
          This is an assistant configuration preview. Saving and deployment need a connected
          workspace service.
        </Notice>
        <h2>Give your assistant a purpose</h2>
        <p className="muted-copy">Start with a name and the job you want it to do.</p>
        <label>
          Assistant name
          <input
            required
            placeholder="e.g. Customer Support"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          Description
          <textarea placeholder="What should this assistant help customers with?" rows={3} />
        </label>
        <label>
          Use case
          <select value={template} onChange={(e) => setTemplate(e.target.value)}>
            <option>Customer support</option>
            <option>Lead qualification</option>
            <option>Customer onboarding</option>
          </select>
        </label>
        <label>
          Language
          <select>
            <option>English</option>
            <option>Hindi</option>
            <option>Spanish</option>
          </select>
        </label>
        <div className="form-actions">
          <Button asChild variant="outline">
            <Link to="/app/products/chat/assistants">Cancel</Link>
          </Button>
          <Button type="submit">
            Review configuration
            <ArrowRight />
          </Button>
        </div>
        {review && (
          <div className="review-notice">
            <CheckCircle2 />
            <p>
              <strong>{name}</strong> is ready to configure for {template.toLowerCase()}. This
              preview has not created or deployed an assistant.
            </p>
          </div>
        )}
      </form>
      <aside className="context-aside">
        <Bot />
        <h3>A great assistant starts with a clear purpose.</h3>
        <p>
          Keep its role focused, connect reliable knowledge and review answers before deployment.
        </p>
        <Link to="/docs/ai-chat">
          Assistant setup guide
          <ArrowUpRight />
        </Link>
      </aside>
    </div>
  );
}

export function AssistantDetail({ pagePath }: { pagePath: string }) {
  const actual = useRouterState({ select: (s) => s.location.pathname });
  const rawId = actual.split("/")[5] || "support";
  const id = rawId === "demo" ? "support" : rawId;
  const assistant = demoAssistants.find((a) => a.id === id);
  const name = assistant?.name ?? "Assistant not found";
  const defaultInstructions =
    id === "sales"
      ? "Qualify sales inquiries, understand customer needs and offer a sales teammate. Never invent prices."
      : id === "onboarding"
        ? "Guide customers through onboarding with approved setup documentation."
        : "Answer support questions clearly using approved knowledge; offer a teammate when unsure.";
  const [instructions, setInstructions] = useState(defaultInstructions);
  // Reset the editable instructions when navigating to another assistant.
  // Adjusting state during render (React's recommended pattern for state
  // derived from a changed prop/route) avoids an extra effect render.
  const [instructionsFor, setInstructionsFor] = useState(id);
  if (instructionsFor !== id) {
    setInstructionsFor(id);
    setInstructions(defaultInstructions);
  }
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);
  const [widgetColor, setWidgetColor] = useState("blue");
  const [draft, setDraft] = useState("Hi! How can we help you today?");
  const last = pagePath.split("/").at(-1);
  if (!assistant)
    return (
      <Empty
        title="Assistant not found"
        text="This sample assistant does not exist. Check the link or choose an assistant from the list."
      />
    );
  if (last === "playground")
    return (
      <>
        <Notice>
          Live assistant testing requires a model connection. No generated responses are simulated
          here.
        </Notice>
        <div className="playground-layout">
          <div className="playground-chat">
            <div className="widget-head">
              <Bot />
              <div>
                <strong>{name}</strong>
                <small>Assistant playground</small>
              </div>
              <span className="status-pill planned">Not connected</span>
            </div>
            <div className="playground-empty">
              <Bot />
              <h2>Test the knowledge behind your assistant.</h2>
              <p>Model calls are unavailable until your workspace is connected.</p>
              <div className="suggestion-grid">
                <span>What services do you offer?</span>
                <span>How can I contact your team?</span>
              </div>
            </div>
            <div className="disabled-composer">
              <input
                disabled
                aria-label="Test message"
                placeholder="Connect a model to test your assistant"
              />
              <Button disabled size="icon" aria-label="Send test message">
                <Send />
              </Button>
            </div>
          </div>
          <aside className="context-aside">
            <h3>Test configuration</h3>
            <dl>
              <dt>Assistant</dt>
              <dd>{name}</dd>
              <dt>Knowledge</dt>
              <dd>{assistant.sources} sample sources</dd>
              <dt>Model</dt>
              <dd>Not connected</dd>
            </dl>
            <Button asChild variant="outline">
              <Link to="/app/products/chat/assistants/$id/behavior" params={{ id }}>
                Configure behavior
                <Settings />
              </Link>
            </Button>
          </aside>
        </div>
      </>
    );
  if (last === "install")
    return (
      <>
        <Notice>
          Installation is a design preview. A deployment ID and verified endpoint are required
          before this snippet can run.
        </Notice>
        <div className="settings-form">
          <h2>Add OraOne to your website</h2>
          <p className="muted-copy">
            Your embed code will be generated after publishing your assistant.
          </p>
          <pre className="code-panel">
            {"<!-- OraOne widget installation -->\n<!-- A published assistant ID is required. -->"}
          </pre>
          <Button variant="outline" disabled>
            <Copy />
            Installation code unavailable
          </Button>
          <h3 className="section-title">Installation checklist</h3>
          {[
            "Publish your assistant",
            "Add the generated script before the closing body tag",
            "Verify your website domain",
            "Test your assistant on the website",
          ].map((t, i) => (
            <div className="checklist-row" key={t}>
              <span>{i + 1}</span>
              {t}
            </div>
          ))}
        </div>
      </>
    );
  if (last === "widget")
    return (
      <>
        <Notice />
        <div className="widget-editor">
          <div className="settings-form">
            <h2>Make it feel like your brand</h2>
            <label>
              Display name
              <input key={id} defaultValue={name} />
            </label>
            <label>
              Welcome message
              <textarea
                aria-label="Welcome message"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                rows={3}
              />
            </label>
            <div className="field-label">Brand color</div>
            <div className="swatches">
              {["blue", "cyan", "green", "ink"].map((c) => (
                <Button
                  key={c}
                  className={`swatch swatch-${c}`}
                  size="icon"
                  variant="ghost"
                  aria-label={`${c === "blue" ? "indigo" : c === "cyan" ? "slate" : c} widget color`}
                  onClick={() => setWidgetColor(c)}
                >
                  {widgetColor === c && <Check />}
                </Button>
              ))}
            </div>
            <label>
              Widget position
              <select>
                <option>Bottom right</option>
                <option>Bottom left</option>
              </select>
            </label>
            <Button onClick={() => setSaved(true)}>Apply to preview</Button>
            {saved && <p className="muted-copy">Applied to this preview only.</p>}
          </div>
          <div className={`widget-preview widget-${widgetColor}`}>
            <div className="widget-head">
              <Bot />
              <div>
                <strong>{name}</strong>
                <small>OraOne website assistant</small>
              </div>
              <X />
            </div>
            <div className="widget-body">
              <span className="widget-message">{draft}</span>
              <span className="widget-time">Just now</span>
            </div>
            <div className="disabled-composer">
              <input placeholder="Your message..." aria-label="Your message" disabled />
              <Send />
            </div>
            <div className="widget-powered">Powered by OraOne · Preview</div>
          </div>
        </div>
      </>
    );
  if (last === "knowledge") return <Knowledge pagePath={pagePath} />;
  if (last === "analytics" || last === "quality") return <AnalyticsPage />;
  if (last === "versions")
    return (
      <>
        <Notice />
        <div className="data-table">
          <div className="table-header">
            <span>Version</span>
            <span>Changes</span>
            <span>Status</span>
            <span>Created</span>
          </div>
          <div className="table-row">
            <strong>Draft version</strong>
            <span>Sample assistant configuration</span>
            <span className="status-pill planned">Not published</span>
            <span>Sample record</span>
          </div>
        </div>
      </>
    );
  return (
    <div className="form-layout">
      <div className="settings-form">
        <Notice />
        <div className="assistant-detail-title">
          <span className="assistant-icon">
            <Headphones />
          </span>
          <div>
            <h2>{name}</h2>
            <p>Website assistant · Sample configuration</p>
          </div>
        </div>
        <label>
          Assistant name
          <input key={id} defaultValue={name} />
        </label>
        <label>
          Instructions
          <textarea
            rows={7}
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
          />
        </label>
        <label>
          Response tone
          <select>
            <option>Professional & friendly</option>
            <option>Concise & direct</option>
            <option>Warm & conversational</option>
          </select>
        </label>
        <label>
          Knowledge behavior
          <select>
            <option>Use connected knowledge only</option>
            <option>Ask clarifying questions</option>
          </select>
        </label>
        <label className="checkbox-field">
          <input type="checkbox" defaultChecked />
          Offer human handoff when an answer is unavailable
        </label>
        <div className="form-actions">
          <Button
            variant="outline"
            onClick={() => {
              setInstructions("");
              setSaved(false);
            }}
          >
            Clear draft
          </Button>
          <Button onClick={() => setSaved(true)}>
            Apply to preview
            <Check />
          </Button>
        </div>
        {saved && (
          <p className="review-notice">
            Configuration updated in this preview. Nothing has been saved to a live service.
          </p>
        )}
      </div>
      <aside className="context-aside">
        <h3>Assistant configuration</h3>
        <dl>
          <dt>Channel</dt>
          <dd>Website</dd>
          <dt>Portfolio</dt>
          <dd>AI Chat · Current product</dd>
          <dt>Deployment</dt>
          <dd>Not connected</dd>
        </dl>
        <Button asChild variant="outline">
          <Link to="/app/products/chat/assistants/$id/playground" params={{ id }}>
            Open playground
            <ArrowUpRight />
          </Link>
        </Button>
        <Link to="/app/products/chat/assistants/$id/install" params={{ id }}>
          Installation guide
          <ArrowRight />
        </Link>
      </aside>
    </div>
  );
}
