import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { ArrowLeft, ArrowRight, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError, messageOf } from "@/lib/api/client";
import { getMe } from "@/lib/api/auth";
import { updateProfileName } from "@/lib/api/account";
import { createAgent, createProject, listProjects, updateProjectSettings } from "@/lib/api/studio";
import { refreshStudioWorkspaces } from "@/lib/studio-workspace";
import { onboardingSteps } from "@/lib/phase2";
import {
  draftServerSnapshot,
  draftSnapshot,
  loadDraft,
  parseDraft,
  subscribeDraft,
  writeDraft,
  type Draft,
} from "./onboarding-shared";
import { OnboardingHeader, OnboardingSidebar } from "./onboarding-shell";
import { OnboardingStepPanel } from "./onboarding-steps";

// Onboarding. Signed in, each step writes to the real APIs (profile name,
// workspace/project, assistant/agent) and later steps link into the studio
// screens that own knowledge upload, playground testing and widget install.
// Signed out, it is an honest preview: drafts stay in this browser tab and
// nothing is created until sign-in. Sign-up itself may be closed by the
// legal-approval gate, which the sign-up page states.
// The step rail/header live in onboarding-shell, each step body in
// onboarding-steps, and the draft helpers in onboarding-shared.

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
  // The draft is read from sessionStorage as an external store. When storage
  // is blocked, writes fall back to memory so typing still works this visit.
  const rawDraft = useSyncExternalStore(subscribeDraft, draftSnapshot, draftServerSnapshot);
  const storedDraft = useMemo(() => parseDraft(rawDraft), [rawDraft]);
  const [memoryDraft, setMemoryDraft] = useState<Draft | null>(null);
  const memoryDraftRef = useRef<Draft | null>(null);
  const draft = memoryDraft ?? storedDraft;

  function applyDraft(next: Draft) {
    if (writeDraft(next)) {
      memoryDraftRef.current = null;
      setMemoryDraft(null);
    } else {
      memoryDraftRef.current = next;
      setMemoryDraft(next);
    }
  }

  const [auth, setAuth] = useState<"checking" | "signed-in" | "signed-out">("checking");
  const [existing, setExisting] = useState<{ id: string; name: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let cancelled = false;
    getMe()
      .then((me) => {
        if (cancelled) return;
        setAuth("signed-in");
        const current = memoryDraftRef.current ?? loadDraft();
        if (!current.name && me.name) applyDraft({ ...current, name: me.name });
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
    applyDraft({ ...draft, ...patch });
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
      <OnboardingSidebar index={index} signedIn={signedIn} />

      <div className="flex min-w-0 flex-col">
        <OnboardingHeader index={index} signedIn={signedIn} />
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
          <OnboardingStepPanel
            index={index}
            draft={draft}
            signedIn={signedIn}
            existing={existing}
            assistantPath={assistantPath}
            update={update}
          />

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
