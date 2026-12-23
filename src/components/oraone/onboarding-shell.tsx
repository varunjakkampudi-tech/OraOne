import { Link } from "@tanstack/react-router";
import { ArrowLeft, ArrowRight, Check } from "lucide-react";
import { onboardingSteps } from "@/lib/phase2";
import { OraBrand } from "./auth-onboarding-brand";

// Stitch onboarding chrome: logo + back row, a five-phase stepper strip
// (Your business, Assistant, Knowledge, Test, Install) over the nine real
// setup steps, and a step-link row so every step stays directly reachable.

const PHASES = ["Your business", "Assistant", "Knowledge", "Test", "Install"] as const;
// Nine routes grouped into the five Stitch phases.
const PHASE_OF_STEP = [0, 0, 0, 1, 1, 2, 3, 4, 4];

export function OnboardingHeader({
  backPath,
  signedIn,
}: {
  backPath: string | undefined;
  signedIn: boolean;
}) {
  return (
    <header className="mx-auto flex h-[72px] w-full max-w-4xl shrink-0 items-center justify-between gap-3 px-5 sm:px-8">
      <Link
        to="/"
        aria-label="OraOne home"
        className="rounded-md outline-none focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50"
      >
        <OraBrand />
      </Link>
      <span className="flex items-center gap-4 sm:gap-6">
        <Link
          to={backPath ?? "/"}
          className="inline-flex items-center gap-1.5 rounded-md text-sm font-medium whitespace-nowrap text-[#1C2420] outline-none hover:text-[#0F5C54] focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50"
          aria-label={backPath ? "Back" : "Back to Home"}
        >
          <ArrowLeft className="size-4" aria-hidden="true" />
          Back<span className="hidden sm:inline">{backPath ? "" : " to Home"}</span>
        </Link>
        <Link
          to={signedIn ? "/studio" : "/app"}
          className="inline-flex items-center gap-1.5 rounded-md text-sm font-medium whitespace-nowrap text-[#1C2420] outline-none hover:text-[#0F5C54] focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50"
          aria-label="Continue later"
        >
          <span className="hidden sm:inline">Continue later</span>
          <span className="sm:hidden">Later</span>
          <ArrowRight className="size-4" aria-hidden="true" />
        </Link>
      </span>
    </header>
  );
}

export function OnboardingStepper({ index }: { index: number }) {
  const phase = PHASE_OF_STEP[index] ?? 0;
  return (
    <ol
      aria-label={`Setup progress: phase ${phase + 1} of ${PHASES.length}, ${PHASES[phase]}`}
      className="flex items-center gap-1.5 border-b border-[#E7E0D4] bg-[#FAF7F2] px-5 py-3.5 sm:gap-2 sm:px-8"
    >
      {PHASES.map((label, i) => (
        <li key={label} className="flex min-w-0 flex-1 items-center gap-1.5 sm:gap-2">
          <span
            aria-hidden="true"
            className={`grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold ${
              i < phase
                ? "bg-[#E3F0EC] text-[#0F5C54]"
                : i === phase
                  ? "bg-[#0F5C54] text-white"
                  : "bg-[#EFEEEB] text-[#6F7977]"
            }`}
          >
            {i < phase ? <Check className="size-3.5" /> : i + 1}
          </span>
          <span
            className={`truncate text-[13px] ${
              i === phase
                ? "inline font-semibold text-[#1C2420]"
                : "hidden text-[#6F7977] lg:inline"
            }`}
          >
            {label}
          </span>
          {i < PHASES.length - 1 && (
            <span aria-hidden="true" className="h-px min-w-2 flex-1 bg-[#E7E0D4]" />
          )}
        </li>
      ))}
    </ol>
  );
}

export function OnboardingStepNav({ index }: { index: number }) {
  return (
    <nav aria-label="Setup steps" className="pt-6 pb-2">
      <ol className="flex flex-wrap justify-center gap-1.5">
        {onboardingSteps.map((s, i) => (
          <li key={s.path}>
            <Link
              to={s.path}
              aria-current={i === index ? "step" : undefined}
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[13px] outline-none transition-colors focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50 ${
                i === index
                  ? "bg-[#0F5C54] font-semibold text-white"
                  : i < index
                    ? "bg-[#E3F0EC] font-medium text-[#0F5C54] hover:bg-[#D8EEE6]"
                    : "bg-white font-medium text-[#3F4947] ring-1 ring-[#E7E0D4] hover:text-[#0F5C54]"
              }`}
            >
              {i < index ? (
                <Check className="size-3.5" aria-hidden="true" />
              ) : (
                <span aria-hidden="true">{i + 1}</span>
              )}
              {s.title}
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  );
}
