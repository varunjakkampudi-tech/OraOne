import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import {
  MAX_MARKETING_RECIPIENTS,
  cancelMarketingCampaign,
  createMarketingCampaign,
  getMarketingCampaign,
  listMarketingCampaigns,
  sendMarketingCampaign,
  type MarketingCampaign,
  type MarketingCampaignDetail,
  type MarketingChannel,
} from "@/lib/api/marketing";
import { listLeads, type Lead } from "@/lib/api/leads";
import { when } from "@/lib/studio-helpers";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { ComingSoonCard, GrowthCard, GrowthChip, GrowthPage } from "./studio-growth-ui";
import { Link } from "@tanstack/react-router";
import { ProductGuide } from "./product-guide";
import { CampaignDetail } from "./studio-marketing-detail";
import { CampaignForm } from "./studio-marketing-form";
import { CHANNEL_LABELS, statusLabel, type PendingAction } from "./studio-marketing-shared";
import { EmptyState, ErrorNotice, ListSkeleton, Notice, PageHeader } from "./studio-ui";

export function MarketingPage() {
  const workspace = useStudioWorkspace();
  const [campaigns, setCampaigns] = useState<MarketingCampaign[] | null>(null);
  const [listError, setListError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [detail, setDetail] = useState<MarketingCampaignDetail | null>(null);
  const [detailError, setDetailError] = useState("");
  const [detailKey, setDetailKey] = useState(0);

  const [pending, setPending] = useState<PendingAction>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [actionNotice, setActionNotice] = useState("");

  const [creating, setCreating] = useState(false);
  const [leads, setLeads] = useState<Lead[] | null>(null);
  const [leadsError, setLeadsError] = useState("");
  const [name, setName] = useState("");
  const [channel, setChannel] = useState<MarketingChannel>("email");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [chosenLeads, setChosenLeads] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [createError, setCreateError] = useState("");

  // Campaign list.
  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    listMarketingCampaigns(workspace.id)
      .then((rows) => {
        if (cancelled) return;
        setCampaigns(Array.isArray(rows) ? rows : []);
        setListError("");
      })
      .catch((err) => {
        if (!cancelled) setListError(messageOf(err, "Couldn't load marketing campaigns."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, reloadKey]);

  // A different selection must not show the previous campaign while loading.
  // Adjust during render; a detailKey refresh keeps the current detail on screen.
  const [detailFor, setDetailFor] = useState(selectedId);
  if (detailFor !== selectedId) {
    setDetailFor(selectedId);
    setDetail(null);
    setDetailError("");
    setPending(null);
    setActionError("");
    setActionNotice("");
  }

  // Selected campaign with its recipient breakdown.
  useEffect(() => {
    if (!workspace.id || !selectedId) return;
    let cancelled = false;
    getMarketingCampaign(workspace.id, selectedId)
      .then((campaign) => {
        if (cancelled) return;
        setDetail(campaign);
        setDetailError("");
      })
      .catch((err) => {
        if (!cancelled) setDetailError(messageOf(err, "Couldn't load this campaign."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, selectedId, detailKey]);

  // Leads to choose from when creating a campaign.
  useEffect(() => {
    if (!creating || !workspace.id || leads !== null) return;
    let cancelled = false;
    listLeads(workspace.id)
      .then((rows) => {
        if (!cancelled) setLeads(Array.isArray(rows) ? rows : []);
      })
      .catch((err) => {
        if (!cancelled) setLeadsError(messageOf(err, "Couldn't load your leads."));
      });
    return () => {
      cancelled = true;
    };
  }, [creating, workspace.id, leads]);

  async function runAction(action: "send" | "cancel") {
    if (!workspace.id || !selectedId) return;
    setBusy(true);
    setActionError("");
    try {
      const updated =
        action === "send"
          ? await sendMarketingCampaign(workspace.id, selectedId)
          : await cancelMarketingCampaign(workspace.id, selectedId);
      setDetail(updated);
      setCampaigns((rows) => rows?.map((c) => (c.id === updated.id ? updated : c)) ?? rows);
      setPending(null);
      setActionNotice(
        action === "send"
          ? `Sent ${updated.sent_count}, not sent ${updated.failed_count}, skipped ${updated.skipped_count}.`
          : "Campaign cancelled. Nothing else will be sent.",
      );
    } catch (err) {
      setActionError(
        messageOf(
          err,
          action === "send"
            ? "Couldn't send this campaign. Check the recipients and try again."
            : "Couldn't cancel this campaign. Its status was not changed.",
        ),
      );
    } finally {
      setBusy(false);
    }
  }

  async function submitCampaign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = name.trim();
    const trimmedBody = body.trim();
    const trimmedSubject = subject.trim();
    if (!workspace.id || !trimmedName || !trimmedBody || chosenLeads.length === 0) return;
    if (channel === "email" && !trimmedSubject) return;
    setSubmitting(true);
    setCreateError("");
    try {
      const created = await createMarketingCampaign(workspace.id, {
        name: trimmedName,
        channel,
        subject: channel === "email" ? trimmedSubject : null,
        body: trimmedBody,
        lead_ids: chosenLeads,
      });
      setCampaigns((rows) => [created, ...(rows ?? [])]);
      setCreating(false);
      setName("");
      setSubject("");
      setBody("");
      setChosenLeads([]);
      setSelectedId(created.id);
    } catch (err) {
      setCreateError(messageOf(err, "Couldn't create the campaign. Nothing was sent."));
    } finally {
      setSubmitting(false);
    }
  }

  function toggleLead(id: string) {
    setChosenLeads((ids) => {
      if (ids.includes(id)) return ids.filter((x) => x !== id);
      if (ids.length >= MAX_MARKETING_RECIPIENTS) return ids;
      return [...ids, id];
    });
  }

  const live = campaigns !== null && listError === "";
  const selectedSummary = campaigns?.find((c) => c.id === selectedId) ?? null;
  const formReady =
    name.trim().length > 0 &&
    body.trim().length > 0 &&
    chosenLeads.length > 0 &&
    (channel !== "email" || subject.trim().length > 0);

  return (
    <StudioFrame>
      <GrowthPage>
        <PageHeader
          title="Retention & loyalty"
          description="Bring customers back: follow up new leads, ask happy customers for a review, and reward repeat visits."
          live={live}
          action={
            workspace.id ? (
              <Button
                variant="outline"
                aria-expanded={creating}
                onClick={() => {
                  setCreating((open) => !open);
                  setCreateError("");
                }}
              >
                {creating ? "Close campaign form" : "New campaign"}
              </Button>
            ) : undefined
          }
        />

        <ProductGuide
          whatItDoes="Sends one message to each lead you choose, by email or SMS today. WhatsApp messaging is coming soon. Each lead is checked first: a lead is messaged only when they have said yes to marketing, and only when they are not on your do-not-contact list."
          needs={[
            "Consent set to granted on each lead. Leads with no consent or a withdrawn consent are skipped.",
            "A connected email or SMS provider. Until one is connected, a send is recorded as not sent, with the reason. WhatsApp is coming soon and cannot be selected yet.",
            "For email, a public API address on the server so the unsubscribe link works.",
          ]}
          terms={[
            {
              term: "Will receive",
              meaning: "The lead passed every check. The message is waiting to be sent.",
            },
            { term: "Sent", meaning: "The provider accepted the message." },
            {
              term: "Not sent",
              meaning:
                "The provider refused the message, or no provider is connected. The reason is shown.",
            },
            {
              term: "Skipped",
              meaning:
                "The lead was not messaged: no consent, on the do-not-contact list, asked not to be contacted, outside messaging hours, at the daily limit, or missing a valid address.",
            },
          ]}
          termsHeading="Why a recipient is skipped"
        />

        <div className="grid gap-3 md:grid-cols-3">
          <GrowthCard>
            <GrowthChip kind="live">Live today</GrowthChip>
            <h2 className="mt-2 text-base font-bold">Follow up new leads</h2>
            <p className="mt-1 text-sm text-[#5C665F]">
              Reply while the enquiry is fresh. Open a lead, add a note and mark the next step.
            </p>
            <Link
              to="/studio/leads"
              className="mt-3 inline-flex min-h-11 items-center font-semibold text-[#0F5C54] underline-offset-2 hover:underline"
            >
              Open leads
            </Link>
          </GrowthCard>
          <GrowthCard>
            <GrowthChip kind="new">Reviews</GrowthChip>
            <h2 className="mt-2 text-base font-bold">Ask for a review</h2>
            <p className="mt-1 text-sm text-[#5C665F]">
              Prepare a review-request campaign for customers who said yes to messages. Nothing
              sends without consent and a connected provider.
            </p>
            <button
              type="button"
              onClick={() => workspace.id && setCreating(true)}
              disabled={!workspace.id}
              className="mt-3 inline-flex min-h-11 items-center font-semibold text-[#0F5C54] underline-offset-2 hover:underline disabled:opacity-50"
            >
              Start a campaign
            </button>
          </GrowthCard>
          <GrowthCard>
            <GrowthChip kind="neutral">Repeat visits</GrowthChip>
            <h2 className="mt-2 text-base font-bold">Loyalty stamps</h2>
            <p className="mt-1 text-sm text-[#5C665F]">
              Stamp cards and repeat-visit rewards will appear here for your business once customers
              are added. No stamps are shown until then.
            </p>
            <div className="mt-3 flex gap-1.5" aria-hidden="true">
              {[0, 1, 2, 3, 4].map((i) => (
                <span
                  key={i}
                  className="grid size-8 place-items-center rounded-full border border-dashed border-[#D8CFBE] text-[#E8A33D]"
                >
                  ★
                </span>
              ))}
            </div>
          </GrowthCard>
        </div>
        <ComingSoonCard
          title="WhatsApp reminders"
          description="Send booking updates, follow-ups and review requests on WhatsApp once the channel launches. Your leads and consent choices stay ready here."
          waitlistTo="/studio/channels/whatsapp"
        />
        {workspace.error && (
          <div className="mt-4">
            <Notice kind="error">{workspace.error}</Notice>
          </div>
        )}
        {workspace.loaded && !workspace.id && !workspace.error && (
          <p className="mt-6 text-muted-foreground">Create a workspace to start a campaign.</p>
        )}
        {listError && (
          <div className="mt-4">
            <ErrorNotice
              message={listError}
              onRetry={workspace.id ? () => setReloadKey((k) => k + 1) : undefined}
            />
          </div>
        )}

        {creating && workspace.id && (
          <CampaignForm
            name={name}
            setName={setName}
            channel={channel}
            setChannel={setChannel}
            subject={subject}
            setSubject={setSubject}
            body={body}
            setBody={setBody}
            leads={leads}
            leadsError={leadsError}
            chosenLeads={chosenLeads}
            toggleLead={toggleLead}
            createError={createError}
            submitting={submitting}
            formReady={formReady}
            onSubmit={submitCampaign}
            onCancel={() => {
              setCreating(false);
              setCreateError("");
            }}
          />
        )}

        <div className="mt-5 grid gap-5">
          <section aria-labelledby="campaigns-heading">
            <h2 id="campaigns-heading" className="text-lg font-semibold">
              Campaigns
            </h2>
            <div className="mt-3">
              {campaigns === null && !listError && workspace.id ? (
                <ListSkeleton rows={3} label="Loading campaigns…" />
              ) : campaigns && campaigns.length === 0 ? (
                <EmptyState
                  title="No campaigns yet."
                  action={
                    workspace.id && !creating ? (
                      <Button variant="outline" onClick={() => setCreating(true)}>
                        New campaign
                      </Button>
                    ) : undefined
                  }
                >
                  A campaign messages the leads you choose. Each lead is checked before anything is
                  sent.
                </EmptyState>
              ) : campaigns ? (
                <ul className="grid gap-2" aria-label="Marketing campaigns">
                  {campaigns.map((campaign) => {
                    const selected = campaign.id === selectedId;
                    return (
                      <li key={campaign.id}>
                        <button
                          type="button"
                          aria-pressed={selected}
                          onClick={() => setSelectedId(campaign.id)}
                          className={`flex w-full items-center justify-between gap-3 rounded-xl border px-4 py-3 text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${selected ? "border-primary bg-accent" : "border-border bg-card"}`}
                        >
                          <span className="min-w-0">
                            <span className="block truncate font-medium">{campaign.name}</span>
                            <time
                              className="mt-1 block text-sm text-muted-foreground"
                              dateTime={campaign.created_at}
                            >
                              {CHANNEL_LABELS[campaign.channel]} · Created{" "}
                              {when(campaign.created_at)}
                            </time>
                          </span>
                          <span className="shrink-0 rounded-full bg-muted px-2.5 py-0.5 text-sm">
                            {statusLabel(campaign.status)}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              ) : null}
            </div>
          </section>

          {selectedId && (
            <CampaignDetail
              title={selectedSummary?.name ?? "Campaign"}
              detail={detail}
              detailError={detailError}
              onRetryDetail={() => setDetailKey((k) => k + 1)}
              pending={pending}
              setPending={setPending}
              busy={busy}
              onRunAction={runAction}
              actionError={actionError}
              actionNotice={actionNotice}
            />
          )}
        </div>
      </GrowthPage>
    </StudioFrame>
  );
}
