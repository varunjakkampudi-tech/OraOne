import { useEffect, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Bot,
  Check,
  Code2,
  Loader2,
  MessageSquare,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError, messageOf } from "@/lib/api/client";
import { getMe } from "@/lib/api/auth";
import { updateProfileName } from "@/lib/api/account";
import { createAgent, createProject, listProjects, updateProjectSettings } from "@/lib/api/studio";
import { Brand } from "./shell";
import { refreshStudioWorkspaces } from "@/lib/studio-workspace";
import { onboardingSteps } from "@/lib/phase2";

// Onboarding. Signed in, each step writes to the real APIs (profile name,
// workspace/project, assistant/agent) and later steps link into the studio
// screens that own knowledge upload, playground testing and widget install.
// Signed out, it is an honest preview: drafts stay in this browser tab and
// nothing is created until sign-in. Sign-up itself may be closed by the
// legal-approval gate, which the sign-up page states.

const copy = [
  {
    title: "Welcome to OraOne",
    text: "A thoughtful starting point for your first business assistant.",
  },
  { title: "Make it yours", text: "Introduce yourself to the workspace." },
  { title: "Your business, together", text: "Give your workspace a name and a little context." },
  { title: "Start with a purpose", text: "What would you like your first assistant to help with?" },
  { title: "Meet your first assistant", text: "Define its name and the role it should play." },
  {
    title: "Give it reliable knowledge",
    text: "Add business content in the studio, or come back to this later.",
  },
  {
    title: "Review before going live",
    text: "Test real answers in the assistant playground.",
  },
  {
    title: "Bring OraOne to your website",
    text: "Create the chat widget and paste one line of code.",
  },
  {
    title: "You’re set up",
    text: "Your workspace and assistant are ready in the studio.",
  },
];

const PURPOSES = ["Customer support", "Lead qualification", "Customer onboarding", "Other"];
const DRAFT_KEY = "oraone-onboarding-draft";

type Draft = {
  name: string;
  jobTitle: string;
  workspaceName: string;
  website: string;
  purpose: string;
  assistantName: string;
  workspaceId: string;
  assistantId: string;
};

const EMPTY_DRAFT: Draft = {
  name: "",
  jobTitle: "",
  workspaceName: "",
  website: "",
  purpose: "Customer support",
  assistantName: "",
  workspaceId: "",
  assistantId: "",
};

function loadDraft(): Draft {
  try {
    const raw = window.sessionStorage.getItem(DRAFT_KEY);
    if (!raw) return EMPTY_DRAFT;
    return { ...EMPTY_DRAFT, ...(JSON.parse(raw) as Partial<Draft>) };
  } catch {
    return EMPTY_DRAFT;
  }
}

const FIELD_CLASS =
  "h-11 w-full rounded-lg border border-input bg-card px-3.5 text-base shadow-sm outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40";

export function OnboardingPage({ pagePath }: { title: string; pagePath: string }) {
  const navigate = useNavigate();
  const index = Math.max(
    0,
    onboardingSteps.findIndex((s) => s.path === pagePath),
  );
  const current = copy[index] || {
    title: "Welcome to OraOne",
    text: "Explore your setup journey.",
  };
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [auth, setAuth] = useState<"checking" | "signed-in" | "signed-out">("checking");
  const [existing, setExisting] = useState<{ id: string; name: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    setDraft(loadDraft());
    let cancelled = false;
    getMe()
      .then((me) => {
        if (cancelled) return;
        setAuth("signed-in");
        setDraft((d) => (d.name ? d : { ...d, name: me.name ?? "" }));
        listProjects()
          .then(({ items }) => {
            if (!cancelled) setExisting(items.map((p) => ({ id: p.id, name: p.name })));
          })
          .catch(() => undefined);
      })
      .catch((err) => {
        if (!cancelled)
          setAuth(err instanceof ApiError && err.status === 401 ? "signed-out" : "signed-out");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function update(patch: Partial<Draft>) {
    setDraft((d) => {
      const next = { ...d, ...patch };
      try {
        window.sessionStorage.setItem(DRAFT_KEY, JSON.stringify(next));
      } catch {
        // Draft simply will not survive navigation in this browser.
      }
      return next;
    });
    setError("");
    setNotice("");
  }

  const signedIn = auth === "signed-in";
  const nextPath = onboardingSteps[index + 1]?.path;
  const backPath = onboardingSteps[index - 1]?.path;

  async function continueStep() {
    setError("");
    setNotice("");
    // Signed-out preview: navigation only, nothing is created or saved server-side.
    if (!signedIn) {
      if (nextPath) navigate({ to: nextPath });
      return;
    }
    setBusy(true);
    try {
      if (index === 1 && draft.name.trim()) {
        await updateProfileName(draft.name.trim());
      } else if (index === 2 && !draft.workspaceId) {
        if (draft.workspaceName.trim().length < 2) {
          setError("Give your workspace a name of at least 2 characters, or pick an existing one.");
          return;
        }
        const created = await createProject({ name: draft.workspaceName.trim() });
        if (draft.website.trim())
          await updateProjectSettings(created.id, { website: draft.website.trim() });
        update({ workspaceId: created.id });
        refreshStudioWorkspaces(created.id);
        setExisting((rows) => [...rows, { id: created.id, name: created.name }]);
      } else if (index === 4 && !draft.assistantId) {
        const workspaceId = draft.workspaceId || existing[0]?.id || "";
        if (!workspaceId) {
          setError("Create or pick a workspace first (step 3), then create the assistant.");
          return;
        }
        if (draft.assistantName.trim().length < 2) {
          setError("Give your assistant a name of at least 2 characters.");
          return;
        }
        const agent = await createAgent(workspaceId, {
          name: draft.assistantName.trim(),
          type: "chat",
          description: draft.purpose,
        });
        update({ assistantId: agent.id, workspaceId });
      }
      if (nextPath) navigate({ to: nextPath });
    } catch (err) {
      setError(messageOf(err, "That step couldn't be saved. Nothing was changed — try again."));
    } finally {
      setBusy(false);
    }
  }

  const assistantPath = draft.assistantId
    ? (`/studio/assistants/${draft.assistantId}` as const)
    : null;

  return (
    <div className="grid min-h-dvh bg-background text-foreground lg:grid-cols-[20rem_1fr]">
      <a
        href="#onboarding-main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-primary focus:px-4 focus:py-2 focus:font-medium focus:text-primary-foreground focus:outline-none"
      >
        Skip to setup step
      </a>
      <aside className="hidden flex-col gap-10 border-r border-border bg-card p-8 text-foreground lg:flex">
        <Link
          to="/"
          aria-label="OraOne home"
          className="w-fit rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Brand />
        </Link>
        <nav aria-label="Setup steps">
          <ol className="grid gap-1">
            {onboardingSteps.map((s, i) => (
              <li key={s.path}>
                <Link
                  to={s.path}
                  aria-current={i === index ? "step" : undefined}
                  className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring ${
                    i === index
                      ? "bg-brand-soft font-semibold text-brand-strong"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground"
                  }`}
                >
                  <span
                    className={`grid size-6 shrink-0 place-items-center rounded-full border text-xs font-medium ${
                      i === index
                        ? "border-primary bg-primary text-primary-foreground"
                        : i < index
                          ? "border-transparent bg-brand-soft text-brand-strong"
                          : "border-border text-muted-foreground"
                    }`}
                    aria-hidden="true"
                  >
                    {i < index ? <Check className="size-3.5" /> : i + 1}
                  </span>
                  {s.title}
                </Link>
              </li>
            ))}
          </ol>
        </nav>
        <div className="mt-auto grid gap-3">
          <div
            role="progressbar"
            aria-label="Setup progress"
            aria-valuemin={1}
            aria-valuemax={onboardingSteps.length}
            aria-valuenow={index + 1}
            className="h-1.5 overflow-hidden rounded-full bg-muted"
          >
            <div
              className="h-full rounded-full bg-primary transition-all"
              style={{ width: `${((index + 1) / onboardingSteps.length) * 100}%` }}
            />
          </div>
          <p className="text-sm text-muted-foreground">
            Step {index + 1} of {onboardingSteps.length}.{" "}
            {signedIn
              ? "Signed in — each step saves to your account."
              : "Preview — sign in to save your setup."}
          </p>
        </div>
      </aside>

      <div className="flex min-w-0 flex-col">
        <header className="flex items-center justify-between gap-3 border-b border-border bg-card px-5 py-4 sm:px-8 lg:border-b-0 lg:bg-transparent">
          <Link
            to="/"
            aria-label="OraOne home"
            className="rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring lg:invisible"
          >
            <Brand />
          </Link>
          <Button asChild variant="ghost" size="sm">
            <Link to={signedIn ? "/studio" : "/app"}>
              Continue later
              <ArrowRight aria-hidden="true" />
            </Link>
          </Button>
        </header>
        <div className="px-5 sm:px-8 lg:hidden">
          <p className="text-sm text-muted-foreground">
            Step {index + 1} of {onboardingSteps.length} · {onboardingSteps[index]?.title}
          </p>
          <div
            role="progressbar"
            aria-label="Setup progress"
            aria-valuemin={1}
            aria-valuemax={onboardingSteps.length}
            aria-valuenow={index + 1}
            className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted"
          >
            <div
              className="h-full rounded-full bg-primary transition-all"
              style={{ width: `${((index + 1) / onboardingSteps.length) * 100}%` }}
            />
          </div>
        </div>
        <main
          id="onboarding-main"
          tabIndex={-1}
          className="mx-auto grid w-full max-w-xl flex-1 content-center gap-5 px-5 py-10 outline-none sm:px-8"
        >
          <div className="grid gap-2">
            <span className="text-xs font-semibold tracking-[0.14em] text-brand-strong uppercase">
              Step {index + 1} of {onboardingSteps.length}
            </span>
            <h1 className="text-3xl font-semibold tracking-[-0.03em]">{current.title}</h1>
            <p className="leading-relaxed text-muted-foreground">{current.text}</p>
          </div>

          {auth === "checking" && (
            <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              Checking your sign-in…
            </p>
          )}
          {auth === "signed-out" && (
            <div
              role="status"
              className="grid gap-2 rounded-xl border border-border bg-accent px-4 py-3 text-sm"
            >
              <p>
                <strong>Preview only.</strong> You are not signed in, so nothing here creates an
                account, workspace or assistant. Your draft stays in this browser tab.
              </p>
              <p className="flex flex-wrap gap-3">
                <a
                  className="font-medium text-primary underline-offset-4 hover:underline"
                  href={`/auth/sign-in?redirect=${encodeURIComponent(pagePath)}`}
                >
                  Sign in to save this setup
                </a>
                <Link
                  to="/auth/sign-up"
                  className="font-medium text-primary underline-offset-4 hover:underline"
                >
                  Create an account
                </Link>
              </p>
            </div>
          )}

          {index === 0 ? (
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
                    <Check
                      className="mt-0.5 size-4 shrink-0 text-brand-strong"
                      aria-hidden="true"
                    />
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
                assistant. This step is optional — you can continue without knowledge and add it
                later.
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
                The playground uses your saved instructions and knowledge. If the AI model is
                unavailable, the reply is labelled as a fallback — never presented as a real answer.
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
                  No account, workspace or assistant has been created. Sign in to run this setup for
                  real, or explore the sample workspace.
                </p>
              )}
            </div>
          )}

          {error && (
            <p
              role="alert"
              className="rounded-lg border border-destructive/40 bg-destructive/5 px-3.5 py-2.5 text-sm font-medium text-destructive"
            >
              {error}
            </p>
          )}
          {notice && (
            <p role="status" className="text-sm">
              {notice}
            </p>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            {backPath ? (
              <Button asChild variant="outline" className="h-11 px-5">
                <Link to={backPath}>
                  <ArrowLeft aria-hidden="true" />
                  Back
                </Link>
              </Button>
            ) : (
              <span />
            )}
            {index === onboardingSteps.length - 1 ? (
              <Button asChild className="h-11 px-5 text-[15px]">
                <Link to={signedIn ? "/studio" : "/app"}>
                  {signedIn ? "Open studio" : "Explore sample workspace"}
                  <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
            ) : (
              <Button
                type="button"
                className="h-11 px-5 text-[15px]"
                disabled={busy || auth === "checking"}
                onClick={continueStep}
              >
                {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
                {index === 5
                  ? "Skip for now"
                  : signedIn
                    ? index === 2 && !draft.workspaceId
                      ? "Create workspace"
                      : index === 4 && !draft.assistantId
                        ? "Create assistant"
                        : "Continue"
                    : "Continue preview"}
                <ArrowRight aria-hidden="true" />
              </Button>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
