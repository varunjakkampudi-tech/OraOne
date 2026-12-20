import { Link } from "@tanstack/react-router";
import { ArrowRight, Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { onboardingSteps } from "@/lib/phase2";
import { Brand } from "./shell";

// Desktop step rail with progress, shown beside the current setup step.
export function OnboardingSidebar({ index, signedIn }: { index: number; signedIn: boolean }) {
  return (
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
  );
}

// Mobile/tablet header (brand, continue-later) and compact progress bar.
export function OnboardingHeader({ index, signedIn }: { index: number; signedIn: boolean }) {
  return (
    <>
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
    </>
  );
}
