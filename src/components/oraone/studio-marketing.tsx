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
import { GrowthCard, GrowthChip, GrowthPage } from "./studio-growth-ui";
import { RetentionSection, type RetentionQuickAction } from "./studio-retention";
import { Plus } from "lucide-react";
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

  function openQuickAction(kind: RetentionQuickAction) {
    if (!workspace.id) return;
    const presets: Record<RetentionQuickAction, { name: string; subject: string; body: string }> = {
      repeat: {
        name: "Repeat visit reminder",
        subject: "Time for your next visit?",
        body: "Hello, it has been a while since your last visit. We would love to see you again — reply to this message to book your next visit.",
      },
      review: {
        name: "Post-visit review request",
        subject: "How was your visit?",
        body: "Hello, thank you for visiting us. If you were happy with our service, a short review would mean a lot to our small business.",
      },
      referral: {
        name: "Referral invitation",
        subject: "Bring a friend along",
        body: "Hello, thank you for being a regular customer. If a friend or family member needs our service, please feel free to share our details with them.",
      },
    };
    const preset = presets[kind];
    setName(preset.name);
    setSubject(preset.subject);
    setBody(preset.body);
    setChannel("email");
    setCreateError("");
    setCreating(true);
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
          title="Retention & Loyalty"
          description="Bring customers back: follow up new leads, ask happy customers for a review, and reward repeat visits."
          live={live}
          action={
            workspace.id ? (
              <Button
                aria-expanded={creating}
                onClick={() => {
                  setCreating((open) => !open);
                  setCreateError("");
                }}
              >
                {creating ? (
                  "Close campaign form"
                ) : (
                  <>
                    <Plus className="size-4" aria-hidden="true" /> New campaign
                  </>
                )}
              </Button>
            ) : undefined
          }
        />

        <RetentionSection
          workspaceId={workspace.id}
          workspaceName={workspace.name}
          onQuickAction={openQuickAction}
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

        <div className="grid gap-4">
          <GrowthCard>
            <h2 id="campaigns-heading" className="text-lg font-bold">
              Campaigns
            </h2>
            <p className="mt-0.5 text-sm text-[#5C665F]">
              Reminders and loyalty messages for {workspace.name || "your business"}
            </p>
            <div className="mt-2">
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
                <ul className="divide-y divide-[#E7E0D4]" aria-label="Marketing campaigns">
                  {campaigns.map((campaign) => {
                    const selected = campaign.id === selectedId;
                    return (
                      <li key={campaign.id}>
                        <button
                          type="button"
                          aria-pressed={selected}
                          onClick={() => setSelectedId(campaign.id)}
                          className={`flex w-full items-center justify-between gap-3 px-2 py-3.5 text-left transition-colors hover:bg-[#FAF7F2] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54] ${selected ? "bg-[#E3F0EC]" : ""}`}
                        >
                          <span className="min-w-0">
                            <span className="block truncate font-bold">{campaign.name}</span>
                            <time
                              className="mt-1 block text-sm text-muted-foreground"
                              dateTime={campaign.created_at}
                            >
                              Channel: {CHANNEL_LABELS[campaign.channel]} · Created{" "}
                              {when(campaign.created_at)}
                            </time>
                          </span>
                          <GrowthChip kind={campaign.status === "draft" ? "neutral" : "live"}>
                            {statusLabel(campaign.status)}
                          </GrowthChip>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              ) : null}
              <div className="flex items-center justify-between gap-3 border-t border-[#E7E0D4] px-2 py-3.5">
                <span className="min-w-0">
                  <span className="block truncate font-bold">
                    WhatsApp Loyalty &amp; Visit Reminders
                  </span>
                  <span className="mt-1 block text-sm text-[#5C665F]">Channel: WhatsApp</span>
                </span>
                <GrowthChip kind="soon">Coming soon</GrowthChip>
              </div>
            </div>
          </GrowthCard>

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
      </GrowthPage>
    </StudioFrame>
  );
}
