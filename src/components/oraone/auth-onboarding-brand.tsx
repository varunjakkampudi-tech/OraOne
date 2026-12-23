// Shared Stitch identity for the auth and onboarding surfaces: deep teal
// #0F5C54, marigold #E8A33D, warm off-white ground, and the O-ring mark with
// a marigold dot riding the ring. Kept local to these page families so the
// global theme tokens stay owned by the foundation stream.

export const TEAL_BUTTON =
  "h-12 rounded-[10px] bg-[#0F5C54] text-[15px] font-semibold text-white shadow-none hover:bg-[#00433D] focus-visible:ring-2 focus-visible:ring-[#0F5C54]/50";
export const FIELD =
  "h-12 w-full rounded-[10px] border border-[#BEC9C6] bg-white px-3.5 text-base text-[#1C2420] shadow-none outline-none transition-colors placeholder:text-[#6F7977] focus-visible:border-[#0F5C54] focus-visible:ring-2 focus-visible:ring-[#0F5C54]/30 disabled:cursor-not-allowed disabled:opacity-60";
export const LABEL = "text-sm font-medium text-[#1C2420]";
export const MUTED = "text-[#3F4947]";

export function OraBrand({ size = 30 }: { size?: number }) {
  return (
    <span className="inline-flex items-center gap-2" aria-label="OraOne">
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        aria-hidden="true"
        focusable="false"
        className="shrink-0"
      >
        <circle
          cx="32"
          cy="32"
          r="22"
          fill="none"
          stroke="#0F5C54"
          strokeWidth="9"
          strokeLinecap="round"
          strokeDasharray="118 20.2"
          transform="rotate(-38 32 32)"
        />
        <circle cx="49.5" cy="15.5" r="6.5" fill="#E8A33D" />
      </svg>
      <span className="text-[22px] font-bold tracking-[-0.02em] text-[#1C2420]">OraOne</span>
    </span>
  );
}

export function ChannelStatus() {
  return (
    <div className="grid gap-2 text-sm">
      <p className="flex items-center justify-between gap-3 rounded-[10px] bg-[#E3F0EC] px-4 py-3">
        <span className="font-medium text-[#1C2420]">Website AI Chat</span>
        <span className="rounded-full bg-white px-2.5 py-0.5 text-xs font-semibold text-[#0F5C54]">
          Live today
        </span>
      </p>
      <p className="flex items-center justify-between gap-3 rounded-[10px] bg-[#FAF7F2] px-4 py-3">
        <span className="font-medium text-[#1C2420]">WhatsApp &amp; voice calls</span>
        <span className="rounded-full bg-[#FFDCBC] px-2.5 py-0.5 text-xs font-semibold text-[#6B3F00]">
          Coming soon
        </span>
      </p>
    </div>
  );
}
