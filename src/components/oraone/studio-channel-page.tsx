import { Link } from "@tanstack/react-router";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  CHANNEL_PAGE_LABEL,
  CHANNEL_SETUP,
  channelPageStatus,
  channelSteps,
  isChannelPageKey,
  type ChannelPageKey,
} from "@/lib/studio-os";
import { CHANNEL_SETTINGS } from "@/lib/channel-settings";
import { ChannelChecklist } from "./studio-channel-checklist";
import { StudioChannelSettings } from "./studio-channel-settings";
import { StudioFrame } from "./studio";
import { ComingSoonCard, GrowthCard, GrowthChip, GrowthPage } from "./studio-growth-ui";
import { ErrorNotice, Notice, PageHeader } from "./studio-ui";
import { useStudioAgent } from "@/lib/studio-agent";
import { StatusPill } from "./studio-os";

// One setup page per channel at /studio/channels/<name>. The checklist is data-driven:
// nothing is shown as done unless the channels or deploy records say so.

export function StudioChannelPage({ channel }: { channel: string }) {
  if (!isChannelPageKey(channel)) {
    return (
      <StudioFrame>
        <GrowthPage>
          <PageHeader
            title="Channel setup"
            description="Choose a channel to set up for your assistant."
          />
          <Notice kind="error">This setup page doesn't exist.</Notice>
          <Button asChild variant="outline" className="mt-4">
            <Link to="/studio">
              <ArrowLeft />
              Back to Studio
            </Link>
          </Button>
        </GrowthPage>
      </StudioFrame>
    );
  }
  return <ChannelSetup channel={channel} />;
}

function ChannelSetup({ channel }: { channel: ChannelPageKey }) {
  const view = useStudioAgent({ withDeploy: channel === "website-chat" });
  const setup = CHANNEL_SETUP[channel];
  const steps = channelSteps(channel, view.facts);
  const loading = view.facts.state === "loading";
  const status =
    view.facts.state === "ready" && view.facts.channels
      ? channelPageStatus(channel, view.facts.channels)
      : null;
  const apiKey = CHANNEL_SETTINGS[channel].apiKey;
  const channelRow =
    view.facts.state === "ready" && view.facts.channels
      ? view.facts.channels.find((item) => item.channel === apiKey)
      : undefined;

  return (
    <StudioFrame>
      <GrowthPage>
        <Link to="/studio" className="inline-flex items-center gap-1 text-sm">
          <ArrowLeft className="size-4" aria-hidden="true" />
          Back to Studio
        </Link>
        <div className="mt-2">
          <PageHeader
            title={setup.title}
            description={setup.intro}
            action={
              channel !== "website-chat" ? (
                <GrowthChip kind="soon">Coming soon</GrowthChip>
              ) : status ? (
                <StatusPill status={status} />
              ) : loading ? (
                <span className="status-pill is-planned">Checking…</span>
              ) : (
                <span className="status-pill is-planned">Not connected yet</span>
              )
            }
          />
        </div>
        {view.error && (
          <div className="mt-4">
            <ErrorNotice message={view.error} />
          </div>
        )}
        {channel !== "website-chat" ? (
          <>
            <ComingSoonCard title={`${setup.title} is coming soon`} description={setup.intro} />
            <GrowthCard>
              <h2 className="text-base font-bold">What you will need when it launches</h2>
              <ul className="mt-2 grid gap-2 text-sm text-[#5C665F]">
                {setup.needs.map((need) => (
                  <li key={need} className="flex gap-2">
                    <span aria-hidden="true">•</span>
                    <span>{need}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-sm text-[#5C665F]">
                Nothing to set up today. Keep capturing leads with website chat.
              </p>
              <Button asChild className="mt-4 w-full sm:w-auto">
                <Link to="/studio/channels/$channel" params={{ channel: "website-chat" }}>
                  Open Website chat
                </Link>
              </Button>
            </GrowthCard>
          </>
        ) : (
          <div className="mt-5">
            <ChannelChecklist
              needs={setup.needs}
              steps={steps}
              loading={loading}
              nextLink={{ to: "/studio/assistants", label: "Open AI Studio" }}
            />
          </div>
        )}
        {channel === "website-chat" && (
          <p className="flex items-center gap-2 text-sm text-[#5C665F]">
            <GrowthChip kind="live">Live today</GrowthChip>
            Website AI chat and lead capture work today. WhatsApp, voice calls and Telugu are coming
            soon.
          </p>
        )}
        <div className="mt-5">
          {channel !== "website-chat" ? null : loading ? null : view.facts.state === "unknown" ? (
            <Notice kind="error">
              Connection settings can't load right now. Try again in a moment.
            </Notice>
          ) : (
            <StudioChannelSettings
              key={channel}
              channel={channel}
              agentId={view.agentId}
              row={channelRow}
              onChanged={view.reload}
            />
          )}
        </div>
        <p className="mt-6 text-sm text-muted-foreground">
          {CHANNEL_PAGE_LABEL[channel]} setup shows what the app can confirm. Steps stay open until
          the app has data for them.
        </p>
      </GrowthPage>
    </StudioFrame>
  );
}
