// Split from ../pages.tsx (UI batch B); behavior and exports preserved.
import { Link } from "@tanstack/react-router";
import { Plus, ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspace } from "@/lib/workspace-context";
import { Dashboard } from "../dashboard";
import { products } from "@/lib/oraone";
import { Assistants, AssistantCreate, AssistantDetail } from "./assistants";
import { ConversationInbox, CustomersPage } from "./inbox";
import { Knowledge } from "./knowledge";
import { SearchPage, ActivityPage } from "./misc";
import { ProductDirectory, PlannedProduct, ChatOverview, Templates } from "./products";
import { type PageProps, Notice, Empty, PageHeader, SectionNavigation } from "./shared";
import { AnalyticsPage, Integrations, TeamPage, Billing, SettingsPage } from "./workspace-admin";
import { GrowthPage } from "../studio-growth-ui";

// Stream D routes (growth + settings) get the Stitch teal/marigold layer;
// dashboard, inbox, assistants and knowledge belong to other streams.
function isGrowthPath(pagePath: string) {
  return (
    /^\/app\/(leads|customers|analytics|integrations|team|billing|settings|account|workspaces|search|notifications|activity)(\/|$)/.test(
      pagePath,
    ) ||
    pagePath === "/app/products" ||
    pagePath === "/app/products/chat" ||
    pagePath === "/app/products/chat/templates" ||
    pagePath === "/app/products/chat/settings" ||
    (/^\/app\/products\/[^/]+(\/|$)/.test(pagePath) &&
      !pagePath.includes("/assistants") &&
      !pagePath.includes("/knowledge"))
  );
}
function MaybeGrowth({ pagePath, children }: { pagePath: string; children: React.ReactNode }) {
  return isGrowthPath(pagePath) ? <GrowthPage>{children}</GrowthPage> : <>{children}</>;
}

// Manifest paths are validated file routes. Runtime links use the generated registry.
export function WorkspacePage(props: PageProps) {
  return <WorkspaceContent {...props} />;
}

function WorkspaceContent({ title, pagePath }: PageProps) {
  // Hooks run before any early return so their order is stable across routes.
  const { sample } = useWorkspace();
  if (pagePath === "/app/workspaces/new")
    return (
      <MaybeGrowth pagePath={pagePath}>
        <div className="page-content">
          <PageHeader
            title="Create workspace"
            description="Create a saved workspace in your account."
          />
          <Notice>
            This sample workspace cannot save new workspaces. Use your account to create one.
          </Notice>
          <Button asChild>
            <Link to="/studio">
              Create workspace in your account
              <ArrowRight />
            </Link>
          </Button>
        </div>
      </MaybeGrowth>
    );
  if (pagePath === "/app") return <Dashboard />;
  const slug = pagePath.split("/")[3];
  const product = products.find((p) => p.slug === slug);
  if (product && product.slug !== "chat")
    return (
      <MaybeGrowth pagePath={pagePath}>
        <PlannedProduct product={product} pagePath={pagePath} />
      </MaybeGrowth>
    );
  if (
    !sample &&
    !pagePath.startsWith("/app/settings") &&
    !pagePath.startsWith("/app/account") &&
    pagePath !== "/app/products"
  )
    return (
      <MaybeGrowth pagePath={pagePath}>
        <div className="page-content">
          <PageHeader title={title} description={descriptionFor(pagePath)} />
          <Empty
            title="Your workspace is ready"
            text="This workspace has no connected services or records. Acme sample data is not shown here."
          />
        </div>
      </MaybeGrowth>
    );
  const inbox = pagePath.startsWith("/app/inbox") || pagePath.endsWith("/conversations");
  return (
    <MaybeGrowth pagePath={pagePath}>
      <div className={`page-content ${inbox ? "inbox-page" : ""}`}>
        <PageHeader
          title={title}
          description={descriptionFor(pagePath)}
          action={<PageAction pagePath={pagePath} />}
        />
        <SectionNavigation pagePath={pagePath} />
        {pagePath === "/app/products" ? (
          <ProductDirectory />
        ) : inbox ? (
          <ConversationInbox pagePath={pagePath} />
        ) : pagePath.startsWith("/app/customers") || pagePath.startsWith("/app/leads") ? (
          <CustomersPage pagePath={pagePath} />
        ) : pagePath === "/app/products/chat/assistants/new" ? (
          <AssistantCreate />
        ) : pagePath.startsWith("/app/products/chat/assistants/") ? (
          <AssistantDetail pagePath={pagePath} />
        ) : pagePath.endsWith("/assistants") ? (
          <Assistants />
        ) : pagePath.includes("/knowledge") ? (
          <Knowledge pagePath={pagePath} />
        ) : pagePath.includes("/analytics") ? (
          <AnalyticsPage />
        ) : pagePath.startsWith("/app/integrations") ? (
          <Integrations pagePath={pagePath} />
        ) : pagePath.startsWith("/app/team") ? (
          <TeamPage pagePath={pagePath} />
        ) : pagePath.startsWith("/app/billing") || pagePath === "/app/settings/billing" ? (
          <Billing pagePath={pagePath} />
        ) : pagePath.includes("/settings") ||
          pagePath.includes("/account") ||
          pagePath.includes("/workspaces") ? (
          <SettingsPage pagePath={pagePath} />
        ) : pagePath === "/app/products/chat" ? (
          <ChatOverview />
        ) : pagePath === "/app/search" ? (
          <SearchPage />
        ) : pagePath.endsWith("/templates") ? (
          <Templates />
        ) : pagePath === "/app/notifications" || pagePath === "/app/activity" ? (
          <ActivityPage />
        ) : (
          <>
            <Notice />
            <Empty
              title={sample ? "Ready when your workspace is" : "Start building your workspace"}
              text="This page is ready for a connected service. No live records are available."
            />
          </>
        )}
      </div>
    </MaybeGrowth>
  );
}

function descriptionFor(path: string) {
  if (path.includes("/assistants"))
    return "Create, configure and manage your AI website assistants.";
  if (path.includes("/knowledge")) return "The knowledge behind accurate, helpful answers.";
  if (path.includes("/inbox") || path.includes("/conversations"))
    return "Every customer conversation. One connected inbox.";
  if (path.includes("/customers") || path.includes("/leads"))
    return "A complete view of the people connecting with your business.";
  if (path.includes("/analytics"))
    return "Understand your conversations, customers and assistant performance.";
  if (path.includes("/integrations"))
    return "Connect your workspace to the tools your business relies on.";
  if (path.includes("/team")) return "Members, roles, invitations and team activity.";
  if (path.includes("/billing"))
    return "Billing opens at launch, no card needed today. Plans are by features only.";
  if (path.startsWith("/app/account"))
    return "Manage your identity, sign-in security and active reception channels.";
  if (path.includes("/settings"))
    return "Manage your business profile, branding, hours and active projects.";
  return "Your business, connected through OraOne.";
}

function PageAction({ pagePath }: { pagePath: string }) {
  if (pagePath.endsWith("/assistants") || pagePath === "/app/products/chat")
    return (
      <Button asChild>
        <Link to="/app/products/chat/assistants/new">
          <Plus />
          Create assistant
        </Link>
      </Button>
    );
  if (pagePath === "/app/products/chat/knowledge")
    return (
      <Button asChild>
        <Link to="/app/products/chat/knowledge/documents">
          <Plus />
          Add knowledge
        </Link>
      </Button>
    );
  if (pagePath.startsWith("/app/team"))
    return (
      <Button asChild variant="outline">
        <Link to="/app/team/invitations">
          <Plus />
          Invite teammate
        </Link>
      </Button>
    );
  return null;
}
