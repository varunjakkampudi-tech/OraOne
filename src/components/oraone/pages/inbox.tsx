// Split from ../pages.tsx (UI batch B); behavior and exports preserved.
import { useState } from "react";
import { Link, useRouterState } from "@tanstack/react-router";
import { Bot, Search, ArrowRight, ArrowUpRight, Globe, Users, ChevronDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspace } from "@/lib/workspace-context";
import {
  visibleConversationId,
  demoCustomers,
  demoConversations,
  formatSampleNumber,
  sampleMetrics,
} from "@/lib/oraone";
import { Notice, Empty } from "./shared";
import "../studio-core.css";

export function ConversationInbox({ pagePath }: { pagePath: string }) {
  const { sample } = useWorkspace();
  const route = useRouterState({ select: (s) => s.location.pathname });
  const detailId = pagePath.includes("$conversationId")
    ? route.split("/").filter(Boolean).at(-1)
    : undefined;
  const requested = detailId ? demoConversations.find((c) => c.id === detailId) : undefined;
  const initial = requested ?? demoConversations[0];
  const [selected, setCurrent] = useState(initial);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("All conversations");
  const [reply, setReply] = useState("");
  const [drafts, setDrafts] = useState<string[]>([]);
  const matches = demoConversations.filter(
    (c) =>
      (filter === "All conversations" || c.status === filter) &&
      (c.name + " " + c.preview).toLowerCase().includes(query.toLowerCase()),
  );
  const current = matches.find((c) => c.id === visibleConversationId(selected?.id, filter, query));
  // A reply typed for one conversation must not carry into another: reset
  // it when the visible conversation changes, adjusting state during
  // render instead of in an effect.
  const [replyFor, setReplyFor] = useState(current?.id);
  if (replyFor !== current?.id) {
    setReplyFor(current?.id);
    setDrafts([]);
    setReply("");
  }
  if (!sample) return <Empty title="Your inbox is ready" />;
  if (detailId && !requested)
    return (
      <Empty
        title="Conversation not found"
        text="This sample conversation does not exist. Check the link or choose a conversation from the inbox."
      />
    );
  return (
    <>
      <div className="inbox-toolbar">
        <div className="segmented-control">
          {["All conversations", "Open", "Resolved"].map((f) => (
            <Button
              variant="ghost"
              className={filter === f ? "segment-active" : ""}
              key={f}
              aria-pressed={filter === f}
              onClick={() => setFilter(f)}
            >
              {f}
              {f === "All conversations" && (
                <span className="small-count">{demoConversations.length}</span>
              )}
            </Button>
          ))}
        </div>
        <span className="sample-label">
          {
            demoConversations.filter(
              (c) =>
                (filter === "All conversations" || c.status === filter) &&
                (c.name + " " + c.preview).toLowerCase().includes(query.toLowerCase()),
            ).length
          }{" "}
          shown · {demoConversations.length} loaded samples ·{" "}
          {formatSampleNumber(sampleMetrics.conversations)} illustrative total from sample daily
          activity, not linked records
        </span>
      </div>
      <div className="inbox-layout">
        <div className="conversation-list">
          <label className="search-field">
            <Search />
            <input
              aria-label="Search conversations"
              placeholder="Search conversations"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
          {demoConversations
            .filter(
              (c) =>
                (filter === "All conversations" || c.status === filter) &&
                (c.name + " " + c.preview).toLowerCase().includes(query.toLowerCase()),
            )
            .map((c) => (
              <Button
                variant="ghost"
                key={c.id}
                className={`conversation-row ${current?.id === c.id ? "conversation-selected" : ""}`}
                onClick={() => {
                  setCurrent(c);
                  setDrafts([]);
                  setReply("");
                }}
              >
                <span className="avatar">{c.initials}</span>
                <span className="conversation-row-body">
                  <span>
                    <strong>{c.name}</strong>
                    <small>{c.time}</small>
                  </span>
                  <span className="conversation-preview">{c.preview}</span>
                  <span>
                    <span className={`status-pill ${c.status === "Resolved" ? "" : "planned"}`}>
                      {c.status}
                    </span>
                    <small>
                      <Globe />
                      Website
                    </small>
                  </span>
                </span>
                {c.unread && <span className="unread-dot" />}
              </Button>
            ))}
        </div>
        {current ? (
          <>
            <div className="conversation-detail">
              <div className="conversation-header">
                <span className="avatar">{current.initials}</span>
                <div>
                  <h2>{current.name}</h2>
                  <p>
                    <Globe />
                    Website · Customer Support
                  </p>
                </div>
                <span className="status-pill planned">Sample transcript</span>
              </div>
              <div className="transcript">
                <div className="transcript-date">TODAY · SAMPLE CONVERSATION</div>
                <div className="customer-message">
                  Hi, I’m looking for some information about your services.<small>10:40 AM</small>
                </div>
                <div className="assistant-message">
                  <span className="message-agent">
                    <Bot />
                    Customer Support
                  </span>
                  Hi {current.name.split(" ")[0]}! I’d be happy to help. What would you like to
                  know?
                  <small>10:40 AM · AI assistant</small>
                </div>
                <div className="customer-message">
                  {current.preview}
                  <small>10:42 AM</small>
                </div>
                <div className="handoff-note">
                  <Users />
                  This sample conversation is ready for a teammate.
                </div>
                {drafts.map((d, i) => (
                  <div className="assistant-message" key={i}>
                    <span className="message-agent">Alex · Draft preview</span>
                    {d}
                    <small>Not sent to a customer</small>
                  </div>
                ))}
              </div>
              <form
                className="reply-composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (reply.trim()) {
                    setDrafts([...drafts, reply]);
                    setReply("");
                  }
                }}
              >
                <div className="composer-label">
                  Reply draft <span>Not connected to a live channel</span>
                </div>
                <textarea
                  aria-label="Reply draft"
                  placeholder="Write a reply draft..."
                  value={reply}
                  onChange={(e) => setReply(e.target.value)}
                  rows={3}
                />
                <div>
                  <span className="sample-label">Preview only · No message will be sent</span>
                  <Button type="submit" size="sm" disabled={!reply.trim()}>
                    Preview draft
                    <ArrowRight />
                  </Button>
                </div>
              </form>
            </div>
            <aside className="customer-sidebar">
              <h3>Customer details</h3>
              <span className="avatar large-avatar">{current.initials}</span>
              <h2>{current.name}</h2>
              <p>{current.name.toLowerCase().split(" ")[0]}@sample.invalid</p>
              <dl>
                <dt>Channel</dt>
                <dd>Website</dd>
                <dt>Location</dt>
                <dd>Sample profile</dd>
                <dt>Assistant</dt>
                <dd>Customer Support</dd>
                <dt>Status</dt>
                <dd>{current.status}</dd>
              </dl>
              <Button asChild variant="outline" size="sm">
                <Link to="/app/customers/$customerId" params={{ customerId: current.id }}>
                  View customer
                  <ArrowUpRight />
                </Link>
              </Button>
              <h3 className="section-title">Tags</h3>
              <span className="status-pill planned">Website inquiry</span>
            </aside>
          </>
        ) : (
          <Empty
            title="No matching conversations"
            text="Try another filter or search. No conversation is selected."
          />
        )}
      </div>
    </>
  );
}

export function CustomersPage({ pagePath }: { pagePath: string }) {
  const { sample } = useWorkspace();
  const actual = useRouterState({ select: (s) => s.location.pathname });
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("All statuses");
  const records = pagePath.startsWith("/app/leads")
    ? demoCustomers.filter((c) => c.status !== "Customer")
    : demoCustomers;
  const detail = pagePath.includes("$");
  const detailId = detail ? actual.split("/").filter(Boolean).at(-1) : undefined;
  const customer = detailId ? records.find((c) => c.id === detailId) : undefined;
  if (!sample) return <Empty title="No customers yet" />;
  if (detail && !customer)
    return (
      <Empty
        title={pagePath.startsWith("/app/leads") ? "Lead not found" : "Customer not found"}
        text={
          pagePath.startsWith("/app/leads")
            ? "This sample lead does not exist. Check the link or choose a lead from the list."
            : "This sample customer does not exist. Check the link or choose a customer from the list."
        }
      />
    );
  if (detail && customer)
    return (
      <>
        <Notice />
        <div className="customer-profile">
          <span className="avatar large-avatar">{customer.initials}</span>
          <div>
            <h2>{customer.name}</h2>
            <p>{customer.email}</p>
          </div>
          <span className="status-pill">{customer.status}</span>
        </div>
        <div className="form-layout">
          <section className="detail-section">
            <h2>Customer overview</h2>
            <dl className="detail-list">
              <dt>Company</dt>
              <dd>{customer.company}</dd>
              <dt>Email</dt>
              <dd>{customer.email}</dd>
              <dt>Source</dt>
              <dd>{customer.channel}</dd>
              <dt>Last active</dt>
              <dd>{customer.date}</dd>
            </dl>
            <h2 className="section-title">Conversation history</h2>
            <Button asChild variant="outline">
              <Link to="/app/inbox/$conversationId" params={{ conversationId: customer.id }}>
                View sample conversation
                <ArrowRight />
              </Link>
            </Button>
          </section>
          <aside className="context-aside">
            <h3>Customer notes</h3>
            <textarea placeholder="Write a local draft note..." rows={5} />
            <p>Notes are preview-only and are not saved.</p>
          </aside>
        </div>
      </>
    );
  return (
    <>
      <Notice />
      <div className="toolbar">
        <label className="search-field">
          <Search />
          <input
            aria-label="Search name, email or company"
            placeholder="Search name, email or company"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <label className="select-control">
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            aria-label="Customer status"
          >
            <option>All statuses</option>
            <option>Customer</option>
            <option>Qualified</option>
            <option>New lead</option>
          </select>
          <ChevronDown />
        </label>
      </div>
      <div className="data-table customer-table">
        <div className="table-header">
          <span>Name</span>
          <span>Company</span>
          <span>Status</span>
          <span>Source</span>
          <span>Last active</span>
        </div>
        {records
          .filter(
            (c) =>
              (c.name + " " + c.email + " " + c.company)
                .toLowerCase()
                .includes(query.toLowerCase()) &&
              (status === "All statuses" || c.status === status),
          )
          .map((c) => (
            <Link
              to="/app/customers/$customerId"
              params={{ customerId: c.id }}
              className="table-row"
              key={c.id}
            >
              <span className="customer-name">
                <span className="avatar">{c.initials}</span>
                <span>
                  <strong>{c.name}</strong>
                  <small>{c.email}</small>
                </span>
              </span>
              <span>{c.company}</span>
              <span>
                <span className={`status-pill ${c.status === "New lead" ? "planned" : ""}`}>
                  {c.status}
                </span>
              </span>
              <span>
                <Globe className="inline-icon" />
                {c.channel}
              </span>
              <span>{c.date}</span>
            </Link>
          ))}
      </div>
      <div className="table-footer">
        <span>
          {
            records.filter(
              (c) =>
                (c.name + " " + c.email + " " + c.company)
                  .toLowerCase()
                  .includes(query.toLowerCase()) &&
                (status === "All statuses" || c.status === status),
            ).length
          }{" "}
          shown · {demoCustomers.length} loaded samples
        </span>
        <span>
          {formatSampleNumber(sampleMetrics.qualifiedLeads)} illustrative qualified leads · Not a
          linked record total
        </span>
      </div>
    </>
  );
}
