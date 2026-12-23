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
import { OnboardingHeader, OnboardingStepper, OnboardingStepNav } from "./onboarding-shell";
import { TEAL_BUTTON } from "./auth-onboarding-brand";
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
    title: "Tell us about your business",
    text: "Set up your AI front desk in minutes. Website AI chat is live today.",
  },
  { title: "Your details", text: "Tell us who is setting up the front desk." },
  {
    title: "Create your workspace",
    text: "Confirm your business details so OraOne can set up your front desk.",
  },
  { title: "What would you like help with?", text: "Pick one so OraOne sets up your front desk." },
  { title: "Set up your assistant", text: "Choose a name that matches your reception desk." },
  {
    title: "Add your business knowledge",
    text: "Add business content in the studio so the assistant answers accurately, or come back to this later.",
  },
  {
    title: "Test your assistant",
    text: "Try asking a question just like a customer on your website.",
  },
  {
    title: "Install on your website",
    text: "Add OraOne to your site in minutes. No coding needed.",
  },
  {
    title: "You’re all set!",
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
    // Never trap the user behind a hanging sign-in check: after 8s the
    // honest preview state takes over and every control works again.
    Promise.race([
      getMe(),
      new Promise<never>((_, reject) =>
        setTimeout(() => reject(new Error("sign-in check timed out")), 8000),
      ),
    ])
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
    <div className="flex min-h-dvh flex-col bg-[#FAF7F2] text-[#1C2420]">
      <a
        href="#onboarding-main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-[#0F5C54] focus:px-4 focus:py-2 focus:font-medium focus:text-white focus:outline-none"
      >
        Skip to setup step
      </a>
      <OnboardingHeader backPath={backPath} signedIn={signedIn} />

      <main
        id="onboarding-main"
        tabIndex={-1}
        className="mx-auto flex w-full max-w-4xl flex-1 flex-col px-5 pb-6 outline-none sm:px-8"
      >
        <section className="flex flex-1 flex-col overflow-hidden rounded-2xl border border-[#E7E0D4] bg-white shadow-[0_2px_8px_rgba(28,36,34,0.04),0_1px_2px_rgba(28,36,34,0.03)]">
          <OnboardingStepper index={index} />
          <div className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-6 px-5 py-7 sm:px-8 sm:py-9">
            <div className="grid gap-2">
              {index === 0 && (
                <span className="inline-flex w-fit items-center gap-1.5 rounded-full bg-[#E3F0EC] px-3 py-1 text-xs font-semibold text-[#0F5C54]">
                  Quick Setup
                </span>
              )}
              <h1 className="text-[28px] leading-tight font-bold tracking-[-0.025em] sm:text-[32px]">
                {current.title}
              </h1>
              <p className="max-w-xl leading-relaxed text-[#3F4947]">
                {index === onboardingSteps.length - 1 && !signedIn
                  ? "Preview complete — sign in to run this setup for real."
                  : current.text}
              </p>
            </div>

            {auth === "checking" && (
              <div role="status" aria-label="Checking your sign-in" className="grid gap-3">
                <p className="flex items-center gap-2 text-sm text-[#3F4947]">
                  <Loader2 className="size-4 animate-spin text-[#0F5C54]" aria-hidden="true" />
                  Checking your sign-in…
                </p>
                <span aria-hidden="true" className="grid gap-2.5">
                  <span className="h-12 animate-pulse rounded-[10px] bg-[#E3F0EC]" />
                  <span className="h-12 w-2/3 animate-pulse rounded-[10px] bg-[#FAF7F2] ring-1 ring-[#E7E0D4]" />
                </span>
              </div>
            )}
            {auth === "signed-out" && (
              <div
                role="status"
                className="grid gap-2 rounded-[10px] bg-[#FFDCBC]/50 px-4 py-3 text-sm text-[#1C2420]"
              >
                <p>
                  <strong>Preview only.</strong> You are not signed in, so nothing here creates an
                  account, workspace or assistant. Your draft stays in this browser tab.
                </p>
                <p className="flex flex-wrap gap-3">
                  <a
                    className="font-semibold text-[#0F5C54] underline-offset-4 hover:underline"
                    href={`/auth/sign-in?redirect=${encodeURIComponent(pagePath)}`}
                  >
                    Sign in to save this setup
                  </a>
                  <Link
                    to="/auth/sign-up"
                    className="font-semibold text-[#0F5C54] underline-offset-4 hover:underline"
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
                className="rounded-[10px] border border-[#BA1A1A]/40 bg-[#FFDAD6]/40 px-3.5 py-2.5 text-sm font-medium text-[#93000A]"
              >
                {error}
              </p>
            )}
            {notice && (
              <p role="status" className="text-sm">
                {notice}
              </p>
            )}

            <div className="mt-auto flex flex-wrap items-center justify-between gap-3 pt-2">
              {backPath ? (
                <Button
                  asChild
                  variant="outline"
                  className="h-12 rounded-[10px] border-[#BEC9C6] bg-white px-5 text-[#1C2420] shadow-none hover:bg-[#E3F0EC] hover:text-[#00433D]"
                >
                  <Link to={backPath}>
                    <ArrowLeft aria-hidden="true" />
                    Back
                  </Link>
                </Button>
              ) : (
                <span />
              )}
              {index === onboardingSteps.length - 1 ? (
                <Button asChild className={`px-6 max-sm:w-full ${TEAL_BUTTON}`}>
                  <Link to={signedIn ? "/studio/inbox" : "/app"}>
                    {signedIn ? "Open Front Desk Inbox" : "Explore sample workspace"}
                    <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              ) : (
                <Button
                  type="button"
                  className={`px-6 max-sm:flex-1 ${TEAL_BUTTON}`}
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
          </div>
        </section>
        <OnboardingStepNav index={index} />
      </main>
    </div>
  );
}
