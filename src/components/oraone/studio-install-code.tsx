import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Widget } from "@/lib/api/widgets";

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

export function InstallPanel({ widget }: { widget: Widget }) {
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
