// Split from ../pages.tsx (UI batch B); behavior and exports preserved.
import { type ReactNode } from "react";
import { Link, useRouterState } from "@tanstack/react-router";
import { ArrowRight, ShieldCheck, Inbox } from "lucide-react";
import { Button } from "@/components/ui/button";
import manifest from "@/lib/route-manifest.json";

export type PageProps = { title: string; pagePath: string };

export function Notice({ children }: { children?: ReactNode }) {
  // The shell already carries the one sample-workspace banner; a Notice only
  // renders when it adds page-specific information.
  if (!children) return null;
  return (
    <div className="service-notice mb-4! px-3.5! py-2.5! leading-snug!">
      <ShieldCheck />
      <span>{children}</span>
    </div>
  );
}

export function Empty({
  title = "No records yet",
  text = "Connect your workspace to see real data here.",
}: {
  title?: string;
  text?: string;
}) {
  return (
    <div className="empty-state px-4! py-10! sm:py-12!">
      <Inbox />
      <h3>{title}</h3>
      <p>{text}</p>
      <Button asChild variant="outline" className="min-h-11">
        <Link to="/docs/getting-started">
          Read setup guide
          <ArrowRight />
        </Link>
      </Button>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <>
      <div className="breadcrumb mb-1!">
        WORKSPACE <span>/</span>
        <strong>{title.toUpperCase()}</strong>
      </div>
      <div className="page-heading mb-4! gap-3!">
        <div>
          <h1 className="text-[24px]! leading-tight! sm:text-[26px]!">{title}</h1>
          <p>{description}</p>
        </div>
        <div className="page-actions">{action}</div>
      </div>
    </>
  );
}

export function SectionNavigation({ pagePath }: { pagePath: string }) {
  const actual = useRouterState({ select: (s) => s.location.pathname });
  const id = actual.split("/")[5] || "support";
  let prefix = "/app";
  if (pagePath.startsWith("/app/products/chat/assistants/") && !pagePath.endsWith("/new"))
    prefix = "/app/products/chat/assistants/$id";
  else if (pagePath.startsWith("/app/products/chat/knowledge"))
    prefix = "/app/products/chat/knowledge";
  else if (pagePath.startsWith("/app/products/"))
    prefix = "/app/products/" + pagePath.split("/")[3];
  else if (
    [
      "/app/settings",
      "/app/account",
      "/app/team",
      "/app/billing",
      "/app/integrations",
      "/app/analytics",
    ].some((p) => pagePath.startsWith(p))
  )
    prefix = "/app/" + pagePath.split("/")[2];
  else return null;
  const children = manifest.filter(
    (r) =>
      r.path.startsWith(prefix + "/") &&
      !r.path.slice(prefix.length + 1).includes("/") &&
      !r.path.slice(prefix.length + 1).startsWith("$") &&
      r.path !== prefix + "/overview",
  );
  return (
    <nav className="page-tabs" aria-label="Section navigation">
      <Link
        to={prefix.includes("$id") ? "/app/products/chat/assistants/$id" : prefix}
        {...(prefix.includes("$id") ? { params: { id } } : {})}
        className={pagePath === prefix ? "tab-active" : ""}
        activeOptions={{ exact: true }}
      >
        Overview
      </Link>
      {children.map((r) => (
        <Link
          to={r.path}
          {...(r.path.includes("$id") ? { params: { id } } : {})}
          key={r.path}
          className={pagePath === r.path ? "tab-active" : ""}
          activeOptions={{ exact: true }}
        >
          {r.title}
        </Link>
      ))}
    </nav>
  );
}
// Manifest paths are validated file routes. Runtime links use the generated registry.
