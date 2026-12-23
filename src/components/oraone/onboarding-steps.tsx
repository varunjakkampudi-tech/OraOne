import { Link } from "@tanstack/react-router";
import {
  BookOpen,
  Check,
  Code2,
  Inbox,
  MessageSquare,
  Share2,
  ShieldCheck,
  Sparkles,
  Users,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { refreshStudioWorkspaces } from "@/lib/studio-workspace";
import { ChannelStatus, LABEL } from "./auth-onboarding-brand";
import { FIELD_CLASS, PURPOSES, type Draft } from "./onboarding-shared";

// The body of each setup step (welcome, profile, workspace, purpose,
// assistant, knowledge, test, install, complete). All state stays in
// OnboardingPage; panels only read the draft and report edits via update.

const PURPOSE_PHOTOS: Record<string, { src: string; alt: string }> = {
  "Customer support": {
    src: "/media/photos/india-premium-store.webp",
    alt: "An Indian business owner welcoming customers in her store",
  },
  "Lead qualification": {
    src: "/media/photos/india-electronics-shop.webp",
    alt: "A customer enquiry at an Indian electronics shop",
  },
  "Customer onboarding": {
    src: "/media/photos/india-market-merchant.webp",
    alt: "A customer being welcomed at a local Indian shop",
  },
  Other: {
    src: "/media/photos/india-textile-shop.webp",
    alt: "Inside a local textile shop",
  },
};

const OUTLINE_BUTTON =
  "h-11 rounded-[10px] border-[#0F5C54] bg-white px-4 font-semibold text-[#0F5C54] shadow-none hover:bg-[#E3F0EC] hover:text-[#00433D]";

export function OnboardingStepPanel({
  index,
  draft,
  signedIn,
  existing,
  assistantPath,
  update,
}: {
  index: number;
  draft: Draft;
  signedIn: boolean;
  existing: { id: string; name: string }[];
  assistantPath: `/studio/assistants/${string}` | null;
  update: (patch: Partial<Draft>) => void;
}) {
  return index === 0 ? (
    <div className="grid gap-4">
      <figure className="relative overflow-hidden rounded-xl">
        <img
          src="/media/photos/india-premium-store.webp"
          alt="An Indian business owner welcoming customers in her store"
          className="h-28 w-full object-cover object-[72%_center] sm:h-44"
          loading="eager"
        />
        <figcaption className="absolute bottom-3 left-3 flex items-center gap-2 rounded-full bg-white/95 px-3.5 py-1.5 text-[13px] font-medium text-[#0F5C54] shadow-sm">
          <span className="size-2 rounded-full bg-[#0F5C54]" aria-hidden="true" />
          Website AI chat live today
        </figcaption>
      </figure>
      <div className="flex items-start gap-3 rounded-[10px] bg-[#FAF7F2] px-4 py-4 ring-1 ring-[#E7E0D4]">
        <ShieldCheck className="mt-0.5 size-5 shrink-0 text-[#0F5C54]" aria-hidden="true" />
        <div className="grid gap-1 text-sm">
          <strong>Ready in minutes</strong>
          <span className="text-[#3F4947]">
            Passwordless setup • No payment details needed • WhatsApp &amp; voice calls (Coming
            soon)
          </span>
        </div>
      </div>
      <ul className="grid gap-2.5 text-sm sm:grid-cols-3">
        {[
          "Shape your assistant’s purpose",
          "Prepare trusted business knowledge",
          "Test real answers, then add it to your website",
        ].map((line) => (
          <li
            key={line}
            className="flex items-start gap-2 rounded-[10px] bg-[#E3F0EC]/70 px-3.5 py-3"
          >
            <Check className="mt-0.5 size-4 shrink-0 text-[#0F5C54]" aria-hidden="true" />
            {line}
          </li>
        ))}
      </ul>
    </div>
  ) : index === 1 ? (
    <div className="grid gap-4 sm:grid-cols-2">
      <div className="grid gap-1.5">
        <label htmlFor="setup-name" className={LABEL}>
          Your name
        </label>
        <input
          id="setup-name"
          className={FIELD_CLASS}
          value={draft.name}
          onChange={(e) => update({ name: e.target.value })}
          placeholder="Your full name"
          autoComplete="name"
          maxLength={120}
        />
      </div>
      <div className="grid gap-1.5">
        <label htmlFor="setup-job" className={LABEL}>
          Job title (optional)
        </label>
        <input
          id="setup-job"
          className={FIELD_CLASS}
          value={draft.jobTitle}
          onChange={(e) => update({ jobTitle: e.target.value })}
          placeholder="A brief description"
        />
      </div>
      <p className="text-sm text-[#3F4947] sm:col-span-2">
        {signedIn
          ? "Your display name saves to your account. Job title stays in this draft — there is no profile field for it yet."
          : "Saved only in this preview draft until you sign in."}
      </p>
    </div>
  ) : index === 2 ? (
    <div className="grid gap-4">
      {signedIn && existing.length > 0 && (
        <fieldset className="grid gap-2">
          <legend className={`${LABEL} mb-1`}>Use an existing workspace</legend>
          {existing.map((w) => (
            <label
              key={w.id}
              className="flex cursor-pointer items-center gap-2.5 rounded-[10px] border border-[#E7E0D4] bg-white px-3.5 py-3 text-sm transition-colors hover:bg-[#FAF7F2] has-checked:border-[#0F5C54] has-checked:bg-[#E3F0EC]"
            >
              <input
                type="radio"
                name="onboarding-workspace"
                className="size-4 shrink-0 accent-[#0F5C54]"
                checked={draft.workspaceId === w.id}
                onChange={() => {
                  update({ workspaceId: w.id, workspaceName: w.name });
                  refreshStudioWorkspaces(w.id);
                }}
              />
              {w.name}
            </label>
          ))}
          <label className="flex cursor-pointer items-center gap-2.5 rounded-[10px] border border-[#E7E0D4] bg-white px-3.5 py-3 text-sm transition-colors hover:bg-[#FAF7F2] has-checked:border-[#0F5C54] has-checked:bg-[#E3F0EC]">
            <input
              type="radio"
              name="onboarding-workspace"
              className="size-4 shrink-0 accent-[#0F5C54]"
              checked={!draft.workspaceId}
              onChange={() => update({ workspaceId: "" })}
            />
            Create a new workspace
          </label>
        </fieldset>
      )}
      {!draft.workspaceId && (
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="grid gap-1.5">
            <label htmlFor="setup-workspace" className={LABEL}>
              Business name
            </label>
            <input
              id="setup-workspace"
              className={FIELD_CLASS}
              value={draft.workspaceName}
              onChange={(e) => update({ workspaceName: e.target.value })}
              placeholder="Your business name"
              maxLength={120}
            />
          </div>
          <div className="grid gap-1.5">
            <label htmlFor="setup-website" className={LABEL}>
              Website URL (optional)
            </label>
            <input
              id="setup-website"
              type="url"
              className={FIELD_CLASS}
              value={draft.website}
              onChange={(e) => update({ website: e.target.value })}
              placeholder="https://your-website.com"
            />
          </div>
        </div>
      )}
      {draft.workspaceId && (
        <p role="status" className="rounded-[10px] bg-[#E3F0EC] px-4 py-3 text-sm">
          Workspace ready:{" "}
          <strong>
            {existing.find((w) => w.id === draft.workspaceId)?.name ?? draft.workspaceName}
          </strong>
          . Continue to choose its purpose.
        </p>
      )}
      <p className="flex items-start gap-2 rounded-[10px] bg-[#E3F0EC] px-4 py-3 text-sm text-[#1C2420]">
        <Sparkles className="mt-0.5 size-4 shrink-0 text-[#0F5C54]" aria-hidden="true" />
        Website AI chat is live today. WhatsApp &amp; voice calls are Coming soon.
      </p>
    </div>
  ) : index === 3 ? (
    <div className="grid grid-cols-2 gap-3" role="group" aria-label="Assistant purpose">
      {PURPOSES.map((purpose) => {
        const photo = PURPOSE_PHOTOS[purpose];
        const selected = draft.purpose === purpose;
        return (
          <button
            key={purpose}
            type="button"
            aria-pressed={selected}
            onClick={() => update({ purpose })}
            className={`group relative overflow-hidden rounded-xl border-2 bg-white text-left outline-none transition-colors focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50 ${
              selected
                ? "border-[#0F5C54] ring-2 ring-[#0F5C54]/30"
                : "border-[#E7E0D4] hover:border-[#90D3C8]"
            }`}
          >
            {photo && (
              <img
                src={photo.src}
                alt={photo.alt}
                loading="lazy"
                className="h-24 w-full object-cover sm:h-32"
              />
            )}
            <span className="flex items-center justify-between gap-2 px-3.5 py-3 text-sm font-medium">
              {purpose}
              {selected && (
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-[#0F5C54] text-white">
                  <Check className="size-3.5" aria-hidden="true" />
                </span>
              )}
            </span>
          </button>
        );
      })}
    </div>
  ) : index === 4 ? (
    <div className="grid gap-4">
      <div className="grid gap-1.5">
        <label htmlFor="setup-assistant" className={LABEL}>
          Assistant name
        </label>
        <input
          id="setup-assistant"
          className={FIELD_CLASS}
          value={draft.assistantName}
          onChange={(e) => update({ assistantName: e.target.value, assistantId: "" })}
          placeholder="Front Desk Assistant"
          maxLength={160}
        />
      </div>
      <div className="grid gap-2">
        <span className={LABEL}>Purpose</span>
        <span className="inline-flex w-fit items-center gap-1.5 rounded-full bg-[#E3F0EC] px-3 py-1.5 text-sm font-semibold text-[#0F5C54]">
          <Check className="size-4" aria-hidden="true" />
          {draft.purpose}
        </span>
      </div>
      <div className="grid gap-1.5">
        <span className="flex items-center gap-1.5 text-sm font-medium">
          <Sparkles className="size-4 text-[#E8A33D]" aria-hidden="true" />
          Greeting message preview
        </span>
        <p className="rounded-[10px] bg-[#E3F0EC] px-4 py-3 text-sm text-[#1C2420]">
          “Hi! Welcome to {draft.workspaceName.trim() || "your business"}. How can I help you
          today?”
        </p>
      </div>
      <p className="text-sm text-[#3F4947]">
        {signedIn
          ? "Continuing creates this assistant in your workspace. Instructions, model and knowledge are configured in the studio."
          : "In preview, no assistant is created."}
      </p>
      {draft.assistantId && (
        <p role="status" className="rounded-[10px] bg-[#E3F0EC] px-4 py-3 text-sm">
          Assistant created. Continue to add knowledge.
        </p>
      )}
    </div>
  ) : index === 5 ? (
    <div className="grid gap-4">
      <div className="grid justify-items-center gap-2 rounded-xl border-2 border-dashed border-[#BEC9C6] bg-[#FAF7F2] px-5 py-8 text-center">
        <span className="grid size-16 place-items-center rounded-full bg-[#E3F0EC] text-[#0F5C54]">
          <BookOpen className="size-7" aria-hidden="true" />
        </span>
        <h2 className="text-lg font-semibold">No knowledge added yet</h2>
        <p className="max-w-md text-sm text-[#3F4947]">
          Upload documents, menus and FAQs in the studio knowledge screen, then assign them to your
          assistant. This step is optional — you can continue without knowledge and add it later.
        </p>
        {signedIn ? (
          <Button asChild variant="outline" className={OUTLINE_BUTTON}>
            <Link to="/studio/knowledge">Open knowledge in studio</Link>
          </Button>
        ) : (
          <p className="text-sm text-[#3F4947]">
            Sign in to upload knowledge. No files are uploaded from this preview.
          </p>
        )}
      </div>
      <ChannelStatus />
    </div>
  ) : index === 6 ? (
    <div className="grid gap-4">
      <div className="grid gap-3 rounded-xl border border-[#E7E0D4] bg-[#FAF7F2] p-5">
        <div className="flex items-center justify-between gap-3">
          <span className="flex items-center gap-2 text-sm font-semibold">
            <span className="grid size-8 place-items-center rounded-full bg-[#E3F0EC] text-[#0F5C54]">
              <MessageSquare className="size-4" aria-hidden="true" />
            </span>
            {draft.workspaceName.trim() || "Your business"} · Website AI Assistant
          </span>
          <span className="rounded-full bg-[#E3F0EC] px-2.5 py-0.5 text-xs font-semibold text-[#0F5C54]">
            Preview
          </span>
        </div>
        <p className="max-w-[85%] justify-self-end rounded-2xl rounded-br-md bg-white px-4 py-3 text-sm ring-1 ring-[#E7E0D4]">
          Hi, what are your opening hours?
        </p>
        <p className="max-w-[85%] rounded-2xl rounded-bl-md bg-[#E3F0EC] px-4 py-3 text-sm text-[#1C2420]">
          Your assistant answers from the knowledge you added — test it in the playground to see
          real replies.
        </p>
        <p className="text-sm text-[#3F4947]">
          The playground uses your saved instructions and knowledge. If the AI model is unavailable,
          the reply is labelled as a fallback — never presented as a real answer.
        </p>
      </div>
      {signedIn && assistantPath ? (
        <Button asChild variant="outline" className={`justify-self-start ${OUTLINE_BUTTON}`}>
          <a href={assistantPath}>Open assistant playground</a>
        </Button>
      ) : (
        <p className="text-sm text-[#3F4947]">
          {signedIn
            ? "Create the assistant in step 5 first, then test it here."
            : "Sign in and create an assistant to test real responses."}
        </p>
      )}
    </div>
  ) : index === 7 ? (
    <div className="grid gap-4">
      <ol className="grid gap-3 text-sm">
        {[
          "Create the chat widget for your assistant.",
          "List the websites allowed to load it.",
          "Paste the one-line snippet before </body> on your website and publish.",
        ].map((line, i) => (
          <li key={line} className="flex items-center gap-3">
            <span
              aria-hidden="true"
              className="grid size-7 shrink-0 place-items-center rounded-full bg-[#E3F0EC] text-sm font-semibold text-[#0F5C54]"
            >
              {i + 1}
            </span>
            {line}
          </li>
        ))}
      </ol>
      <div className="flex items-start gap-3 rounded-[10px] bg-[#FAF7F2] px-4 py-4 ring-1 ring-[#E7E0D4]">
        <Code2 className="mt-0.5 size-5 shrink-0 text-[#0F5C54]" aria-hidden="true" />
        <div className="grid gap-2 text-sm">
          <p className="text-[#3F4947]">
            {signedIn && draft.assistantId
              ? "Your real installation snippet is generated in the studio install steps."
              : signedIn
                ? "Create the assistant in step 5 first. No embed code is invented here."
                : "Sign in to get your real installation snippet. This preview does not invent embed code."}
          </p>
          {signedIn && draft.assistantId && (
            <Button asChild variant="outline" className={`justify-self-start ${OUTLINE_BUTTON}`}>
              <a href={`/studio/assistants/${draft.assistantId}/install`}>Open install steps</a>
            </Button>
          )}
        </div>
      </div>
      <ChannelStatus />
    </div>
  ) : (
    <div className="grid gap-4">
      <span className="grid size-14 place-items-center rounded-full bg-[#E3F0EC] text-[#0F5C54]">
        <Check className="size-7" aria-hidden="true" />
      </span>
      <h2 className="text-lg font-semibold">
        {signedIn ? "Ready in your studio." : "Preview journey complete."}
      </h2>
      <ChannelStatus />
      <dl className="grid gap-2 rounded-[10px] bg-[#FAF7F2] px-4 py-4 text-sm ring-1 ring-[#E7E0D4]">
        <div className="flex justify-between gap-3">
          <dt className="text-[#3F4947]">Workspace</dt>
          <dd className="font-medium">
            {draft.workspaceId
              ? existing.find((w) => w.id === draft.workspaceId)?.name ||
                draft.workspaceName ||
                "Created"
              : signedIn
                ? "Not created yet"
                : "Preview only"}
          </dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt className="text-[#3F4947]">Assistant</dt>
          <dd className="font-medium">
            {draft.assistantId
              ? draft.assistantName || "Created"
              : signedIn
                ? "Not created yet"
                : "Preview only"}
          </dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt className="text-[#3F4947]">Purpose</dt>
          <dd className="font-medium">{draft.purpose}</dd>
        </div>
      </dl>
      <div className="grid gap-2 sm:grid-cols-3">
        {[
          {
            icon: Inbox,
            label: "Open Front Desk Inbox",
            text: "View captured leads and reply to customers.",
            to: signedIn ? "/studio/inbox" : "/auth/sign-in",
          },
          {
            icon: Share2,
            label: "Share your chat link",
            text: "Send your link to customers from the studio.",
            to: signedIn ? "/studio/assistants" : "/auth/sign-in",
          },
          {
            icon: Users,
            label: "Invite your team",
            text: "Add staff from team settings in the studio.",
            to: signedIn ? "/studio/team" : "/auth/sign-in",
          },
        ].map(({ icon: Icon, label, text, to }) => (
          <Link
            key={label}
            to={to}
            className="grid gap-1.5 rounded-[10px] px-4 py-3.5 ring-1 ring-[#E7E0D4] outline-none transition-colors hover:bg-[#E3F0EC]/60 focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50"
          >
            <Icon className="size-5 text-[#0F5C54]" aria-hidden="true" />
            <strong className="text-sm">{label}</strong>
            <span className="text-[13px] text-[#3F4947]">{text}</span>
          </Link>
        ))}
      </div>
      {!signedIn && (
        <p className="text-sm text-[#3F4947]">
          No account, workspace or assistant has been created. Sign in to run this setup for real,
          or explore the sample workspace.
        </p>
      )}
    </div>
  );
}
