// Split from ../pages.tsx (UI batch B); behavior and exports preserved.
import { Link } from "@tanstack/react-router";
import {
  Bot,
  ArrowRight,
  MessageSquare,
  BookOpen,
  Boxes,
  Activity,
  Phone,
  Inbox,
  Workflow,
  Lightbulb,
  Smartphone,
  Building2,
  Network,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { StatusBadge } from "../status-badge";
import { products } from "@/lib/oraone";
import { Assistants } from "./assistants";
import { Notice, PageHeader, SectionNavigation } from "./shared";

const productIcons = [
  MessageSquare,
  Phone,
  MessageSquare,
  Inbox,
  Workflow,
  Lightbulb,
  Boxes,
  Smartphone,
  Building2,
  Network,
];

export function ProductDirectory() {
  return (
    <>
      <Notice>
        AI Chat is available in this sample workspace. The other products are coming soon.
      </Notice>
      <div className="product-grid">
        {products.map((p, i) => {
          const Icon = productIcons[i] || Boxes;
          return (
            <article className="product-card" key={p.slug}>
              <div className="product-card-top">
                <span className={`product-icon product-icon-${i % 4}`}>
                  <Icon />
                </span>
                <StatusBadge status={i ? "planned" : "available"} />
              </div>
              <h2>{p.name}</h2>
              <p>{p.description}</p>
              <div className="capability-tags">
                {p.capabilities.slice(0, 2).map((c) => (
                  <span key={c}>{c}</span>
                ))}
              </div>
              <Button asChild variant={i ? "outline" : "default"}>
                <Link to={"/app/products/" + p.slug}>
                  {i ? "Explore preview" : "Open AI Chat"}
                  <ArrowRight />
                </Link>
              </Button>
            </article>
          );
        })}
      </div>
    </>
  );
}

export function PlannedProduct({
  product,
  pagePath,
}: {
  product: (typeof products)[number];
  pagePath: string;
}) {
  return (
    <div className="page-content">
      <PageHeader
        title={product.name}
        description={product.description}
        action={<StatusBadge status="planned" />}
      />
      <SectionNavigation pagePath={pagePath} />
      <p className="muted-copy">Not available yet. We will tell you when it opens.</p>
      <h2 className="section-title">Planned capabilities</h2>
      <div className="feature-grid">
        {product.capabilities.map((c, i) => (
          <article className="feature-item" key={c}>
            <span className="feature-number">0{i + 1}</span>
            <h3>{c}</h3>
            <p>
              Designed to work within one shared OraOne identity, workspace and permission system.
            </p>
            <StatusBadge status="planned" />
          </article>
        ))}
      </div>
      <Notice>
        No release date or access details have been announced. No signup or waitlist is connected,
        so there is nothing to join yet.
      </Notice>
      <div className="related-band">
        <BookOpen />
        <div>
          <h3>Part of one unified platform</h3>
          <p>Explore the full ten-product OraOne ecosystem.</p>
        </div>
        <Button asChild variant="outline">
          <Link to="/app/products">
            All products
            <ArrowRight />
          </Link>
        </Button>
      </div>
    </div>
  );
}

export function ChatOverview() {
  return (
    <>
      <Notice />
      <div className="chat-intro">
        <span className="assistant-icon">
          <Bot />
        </span>
        <div>
          <h2>Your knowledge. Your voice. Your AI assistants.</h2>
          <p>Build a consistent customer experience with knowledge-grounded website assistants.</p>
        </div>
        <StatusBadge status="available" />
      </div>
      <Assistants />
      <div className="feature-grid section-spaced">
        {[
          [
            "Knowledge base",
            "Connect accurate information for your assistants.",
            "/app/products/chat/knowledge",
            BookOpen,
          ],
          [
            "Conversations",
            "Review customer messages and human handoffs.",
            "/app/products/chat/conversations",
            MessageSquare,
          ],
          [
            "Performance",
            "Understand quality and conversation trends.",
            "/app/products/chat/analytics",
            Activity,
          ],
        ].map(([title, description, to, Icon]) => (
          <section className="feature-item" key={String(title)}>
            <BookOpen />
            <h2>{String(title)}</h2>
            <p>{String(description)}</p>
            <Button variant="link" asChild>
              <Link to={String(to)}>
                Explore
                <ArrowRight />
              </Link>
            </Button>
          </section>
        ))}
      </div>
    </>
  );
}

export function Templates() {
  return (
    <div className="feature-grid">
      {["Customer Support", "Sales Qualification", "Onboarding Guide", "Product Expert"].map(
        (name, i) => (
          <article className="feature-item" key={name}>
            <span className="assistant-icon">
              <Bot />
            </span>
            <h2>{name}</h2>
            <p>A focused starting point for a helpful, knowledge-grounded assistant.</p>
            <Button asChild variant="outline">
              <Link to="/app/products/chat/assistants/new">
                Configure assistant
                <ArrowRight />
              </Link>
            </Button>
          </article>
        ),
      )}
    </div>
  );
}
