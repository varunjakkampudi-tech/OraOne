import type { FormEvent } from "react";
import { Button } from "@/components/ui/button";
import {
  MARKETING_CHANNELS,
  MAX_MARKETING_RECIPIENTS,
  type MarketingChannel,
} from "@/lib/api/marketing";
import type { Lead } from "@/lib/api/leads";
import { CHANNEL_LABELS, channelNote, leadLabel } from "./studio-marketing-shared";
import { ErrorNotice, Loading } from "./studio-ui";

export function CampaignForm({
  name,
  setName,
  channel,
  setChannel,
  subject,
  setSubject,
  body,
  setBody,
  leads,
  leadsError,
  chosenLeads,
  toggleLead,
  createError,
  submitting,
  formReady,
  onSubmit,
  onCancel,
}: {
  name: string;
  setName: (value: string) => void;
  channel: MarketingChannel;
  setChannel: (channel: MarketingChannel) => void;
  subject: string;
  setSubject: (value: string) => void;
  body: string;
  setBody: (value: string) => void;
  leads: Lead[] | null;
  leadsError: string;
  chosenLeads: string[];
  toggleLead: (id: string) => void;
  createError: string;
  submitting: boolean;
  formReady: boolean;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onCancel: () => void;
}) {
  return (
    <form
      onSubmit={onSubmit}
      aria-label="New campaign"
      className="mt-6 grid gap-4 rounded-xl border border-border bg-card p-4 shadow-sm"
    >
      <div className="grid gap-1 text-sm">
        <label htmlFor="marketing-name" className="font-medium">
          Campaign name
        </label>
        <input
          id="marketing-name"
          className="rounded-md border border-input bg-background px-3 py-2 text-base sm:text-sm"
          value={name}
          maxLength={120}
          onChange={(e) => setName(e.target.value)}
          required
        />
      </div>

      <fieldset className="grid gap-2 text-sm">
        <legend className="font-medium">Channel</legend>
        <div className="flex flex-wrap gap-2">
          {MARKETING_CHANNELS.map((option) => (
            <label
              key={option}
              className="flex min-h-11 items-center gap-2 rounded-lg border border-border px-3 py-2"
            >
              <input
                type="radio"
                name="marketing-channel"
                value={option}
                checked={channel === option}
                disabled={option === "whatsapp"}
                onChange={() => setChannel(option)}
                className="size-4"
              />
              {CHANNEL_LABELS[option]}
              {option === "whatsapp" && (
                <span className="rounded-full bg-[#FBEEDD] px-2 py-0.5 text-xs font-semibold text-[#8A5A12]">
                  Coming soon
                </span>
              )}
            </label>
          ))}
        </div>
        <p className="rounded-lg bg-muted px-3 py-2 text-muted-foreground" role="note">
          {channelNote(channel)}
        </p>
      </fieldset>

      {channel === "email" && (
        <div className="grid gap-1 text-sm">
          <label htmlFor="marketing-subject" className="font-medium">
            Subject line
          </label>
          <input
            id="marketing-subject"
            className="rounded-md border border-input bg-background px-3 py-2 text-base sm:text-sm"
            value={subject}
            maxLength={200}
            onChange={(e) => setSubject(e.target.value)}
            required
          />
        </div>
      )}

      <div className="grid gap-1 text-sm">
        <label htmlFor="marketing-body" className="font-medium">
          Message
        </label>
        <textarea
          id="marketing-body"
          className="min-h-32 rounded-md border border-input bg-background px-3 py-2 text-base sm:text-sm"
          value={body}
          maxLength={10000}
          onChange={(e) => setBody(e.target.value)}
          required
        />
      </div>

      <fieldset className="grid gap-2 text-sm">
        <legend className="font-medium">Choose leads</legend>
        {leadsError && <ErrorNotice message={leadsError} />}
        {!leadsError && leads === null && <Loading label="Loading leads…" />}
        {leads && leads.length === 0 && (
          <p className="text-muted-foreground">No leads yet. Add or import leads first.</p>
        )}
        {leads && leads.length > 0 && (
          <ul className="grid max-h-72 gap-2 overflow-y-auto pr-1">
            {leads.map((lead) => (
              <li key={lead.id}>
                <label className="flex min-h-11 items-center gap-3 rounded-lg border border-border px-3 py-2">
                  <input
                    type="checkbox"
                    className="size-4 shrink-0"
                    checked={chosenLeads.includes(lead.id)}
                    onChange={() => toggleLead(lead.id)}
                  />
                  <span className="min-w-0 truncate">
                    {leadLabel(lead)}
                    {(channel === "email" ? lead.email : lead.phone) && (
                      <span className="ml-2 text-muted-foreground">
                        {channel === "email" ? lead.email : lead.phone}
                      </span>
                    )}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        )}
        <p className="text-muted-foreground">
          {chosenLeads.length} of {MAX_MARKETING_RECIPIENTS} selected
        </p>
      </fieldset>

      {createError && <ErrorNotice message={createError} />}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={submitting || !formReady}>
          {submitting ? "Saving…" : "Save as draft"}
        </Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
