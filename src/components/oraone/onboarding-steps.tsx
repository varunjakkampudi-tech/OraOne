import { Link } from "@tanstack/react-router";
import { BookOpen, Bot, Check, Code2, MessageSquare } from "lucide-react";
import { Button } from "@/components/ui/button";
import { refreshStudioWorkspaces } from "@/lib/studio-workspace";
import { FIELD_CLASS, PURPOSES, type Draft } from "./onboarding-shared";

// The body of each setup step (welcome, profile, workspace, purpose,
// assistant, knowledge, test, install, complete). All state stays in
// OnboardingPage; panels only read the draft and report edits via update.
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
    <div className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-[var(--shadow)] sm:p-6">
      <Bot className="size-6 text-primary" aria-hidden="true" />
      <h2 className="text-lg font-semibold">One workspace. A clear next step.</h2>
      <ul className="grid gap-2 text-sm">
        {[
          "Shape your assistant’s purpose",
          "Prepare trusted business knowledge",
          "Test real answers, then add it to your website",
        ].map((line) => (
          <li key={line} className="flex items-start gap-2">
            <Check className="mt-0.5 size-4 shrink-0 text-brand-strong" aria-hidden="true" />
            {line}
          </li>
        ))}
      </ul>
    </div>
  ) : index === 1 ? (
    <div className="grid gap-3">
      <label htmlFor="setup-name" className="text-sm font-medium">
        Display name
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
      <label htmlFor="setup-job" className="text-sm font-medium">
        Job title (optional)
      </label>
      <input
        id="setup-job"
        className={FIELD_CLASS}
        value={draft.jobTitle}
        onChange={(e) => update({ jobTitle: e.target.value })}
        placeholder="A brief description"
      />
      <p className="text-sm text-muted-foreground">
        {signedIn
          ? "Your display name saves to your account. Job title stays in this draft — there is no profile field for it yet."
          : "Saved only in this preview draft until you sign in."}
      </p>
    </div>
  ) : index === 2 ? (
    <div className="grid gap-3">
      {signedIn && existing.length > 0 && (
        <fieldset className="grid gap-2">
          <legend className="text-sm font-medium">Use an existing workspace</legend>
          {existing.map((w) => (
            <label
              key={w.id}
              className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-border bg-card px-3.5 py-3 text-sm transition-colors hover:bg-muted has-checked:border-primary has-checked:bg-brand-soft"
            >
              <input
                type="radio"
                name="onboarding-workspace"
                className="size-4 shrink-0 accent-(--primary)"
                checked={draft.workspaceId === w.id}
                onChange={() => {
                  update({ workspaceId: w.id, workspaceName: w.name });
                  refreshStudioWorkspaces(w.id);
                }}
              />
              {w.name}
            </label>
          ))}
          <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-border bg-card px-3.5 py-3 text-sm transition-colors hover:bg-muted has-checked:border-primary has-checked:bg-brand-soft">
            <input
              type="radio"
              name="onboarding-workspace"
              className="size-4 shrink-0 accent-(--primary)"
              checked={!draft.workspaceId}
              onChange={() => update({ workspaceId: "" })}
            />
            Create a new workspace
          </label>
        </fieldset>
      )}
      {!draft.workspaceId && (
        <>
          <label htmlFor="setup-workspace" className="text-sm font-medium">
            Workspace name
          </label>
          <input
            id="setup-workspace"
            className={FIELD_CLASS}
            value={draft.workspaceName}
            onChange={(e) => update({ workspaceName: e.target.value })}
            placeholder="Your organization"
            maxLength={120}
          />
          <label htmlFor="setup-website" className="text-sm font-medium">
            Website (optional)
          </label>
          <input
            id="setup-website"
            type="url"
            className={FIELD_CLASS}
            value={draft.website}
            onChange={(e) => update({ website: e.target.value })}
            placeholder="https://your-website.com"
          />
        </>
      )}
      {draft.workspaceId && (
        <p role="status" className="text-sm">
          Workspace ready:{" "}
          <strong>
            {existing.find((w) => w.id === draft.workspaceId)?.name ?? draft.workspaceName}
          </strong>
          . Continue to choose its purpose.
        </p>
      )}
    </div>
  ) : index === 3 ? (
    <div className="grid gap-2" role="group" aria-label="Assistant purpose">
      {PURPOSES.map((purpose) => (
        <Button
          key={purpose}
          type="button"
          variant="outline"
          aria-pressed={draft.purpose === purpose}
          className={`h-11 justify-start bg-card px-4 ${draft.purpose === purpose ? "border-primary bg-brand-soft font-semibold text-brand-strong hover:bg-brand-soft hover:text-brand-strong" : ""}`}
          onClick={() => update({ purpose })}
        >
          <MessageSquare aria-hidden="true" />
          {purpose}
          {draft.purpose === purpose && <Check aria-hidden="true" />}
        </Button>
      ))}
    </div>
  ) : index === 4 ? (
    <div className="grid gap-3">
      <label htmlFor="setup-assistant" className="text-sm font-medium">
        Assistant name
      </label>
      <input
        id="setup-assistant"
        className={FIELD_CLASS}
        value={draft.assistantName}
        onChange={(e) => update({ assistantName: e.target.value, assistantId: "" })}
        placeholder="Customer Support"
        maxLength={160}
      />
      <p className="text-sm text-muted-foreground">
        Purpose: <strong className="text-foreground">{draft.purpose}</strong>.{" "}
        {signedIn
          ? "Continuing creates this assistant in your workspace. Instructions, model and knowledge are configured in the studio."
          : "In preview, no assistant is created."}
      </p>
      {draft.assistantId && (
        <p role="status" className="text-sm">
          Assistant created. Continue to add knowledge.
        </p>
      )}
    </div>
  ) : index === 5 ? (
    <div className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-[var(--shadow)] sm:p-6">
      <BookOpen className="size-6 text-primary" aria-hidden="true" />
      <h2 className="text-lg font-semibold">Start with content you trust.</h2>
      <p className="text-sm text-muted-foreground">
        Upload documents and FAQs in the studio knowledge screen, then assign them to your
        assistant. This step is optional — you can continue without knowledge and add it later.
      </p>
      {signedIn ? (
        <Button asChild variant="outline" className="justify-self-start">
          <Link to="/studio/knowledge">Open knowledge in studio</Link>
        </Button>
      ) : (
        <p className="text-sm text-muted-foreground">
          Sign in to upload knowledge. No files are uploaded from this preview.
        </p>
      )}
    </div>
  ) : index === 6 ? (
    <div className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-[var(--shadow)] sm:p-6">
      <MessageSquare className="size-6 text-primary" aria-hidden="true" />
      <h2 className="text-lg font-semibold">Test real answers</h2>
      <p className="text-sm text-muted-foreground">
        The playground uses your saved instructions and knowledge. If the AI model is unavailable,
        the reply is labelled as a fallback — never presented as a real answer.
      </p>
      {signedIn && assistantPath ? (
        <Button asChild variant="outline" className="justify-self-start">
          <a href={assistantPath}>Open assistant playground</a>
        </Button>
      ) : (
        <p className="text-sm text-muted-foreground">
          {signedIn
            ? "Create the assistant in step 5 first, then test it here."
            : "Sign in and create an assistant to test real responses."}
        </p>
      )}
    </div>
  ) : index === 7 ? (
    <div className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-[var(--shadow)] sm:p-6">
      <Code2 className="size-6 text-primary" aria-hidden="true" />
      <h2 className="text-lg font-semibold">Install on your website</h2>
      <ol className="grid list-decimal gap-1 pl-5 text-sm text-muted-foreground">
        <li>Create the chat widget for your assistant.</li>
        <li>List the websites allowed to load it.</li>
        <li>Paste the one-line snippet and publish.</li>
      </ol>
      {signedIn && draft.assistantId ? (
        <Button asChild variant="outline" className="justify-self-start">
          <a href={`/studio/assistants/${draft.assistantId}/install`}>Open install steps</a>
        </Button>
      ) : (
        <p className="text-sm text-muted-foreground">
          {signedIn
            ? "Create the assistant in step 5 first. No embed code is invented here."
            : "Sign in to get your real installation snippet. This preview does not invent embed code."}
        </p>
      )}
    </div>
  ) : (
    <div className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-[var(--shadow)] sm:p-6">
      <Bot className="size-6 text-primary" aria-hidden="true" />
      <h2 className="text-lg font-semibold">
        {signedIn ? "Ready in your studio." : "Preview journey complete."}
      </h2>
      <dl className="grid gap-2 text-sm">
        <div className="flex justify-between gap-3">
          <dt className="text-muted-foreground">Workspace</dt>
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
          <dt className="text-muted-foreground">Assistant</dt>
          <dd className="font-medium">
            {draft.assistantId
              ? draft.assistantName || "Created"
              : signedIn
                ? "Not created yet"
                : "Preview only"}
          </dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt className="text-muted-foreground">Purpose</dt>
          <dd className="font-medium">{draft.purpose}</dd>
        </div>
      </dl>
      {!signedIn && (
        <p className="text-sm text-muted-foreground">
          No account, workspace or assistant has been created. Sign in to run this setup for real,
          or explore the sample workspace.
        </p>
      )}
    </div>
  );
}
