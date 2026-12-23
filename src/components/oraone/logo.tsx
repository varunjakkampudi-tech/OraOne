// OraOne brand mark (Stitch theme): deep-teal disc holding a white "O"
// ring with a marigold dot in the opening — identical geometry to the
// public-site lockup in src/components/site/Brand.tsx (disc r=24, ring
// r=13, dash 62/19.7, dot at 41.2/22.8 r=4.6) so shell, header, favicon
// and share image never drift apart. Literal colours (not CSS vars) so
// the mark renders outside the app shell too.
const TONES = {
  // On canvas/white: teal disc, white ring, marigold dot, teal wordmark.
  ink: { disc: "#0f5c54", ring: "#ffffff", dot: "#e8a33d" },
  // On the deep-teal sidebar: white disc, teal ring, marigold dot,
  // white wordmark (see .ora-logo[data-tone="light"] in selected-2026.css).
  light: { disc: "#ffffff", ring: "#0f5c54", dot: "#e8a33d" },
  mono: { disc: "currentColor", ring: "#ffffff", dot: "#e8a33d" },
} as const;

export type OraOneLogoTone = keyof typeof TONES;

export function OraOneMark({
  size = 32,
  tone = "ink",
  className = "",
  title,
}: {
  size?: number;
  tone?: OraOneLogoTone;
  className?: string;
  /** Accessible name. Omit when adjacent text already names the brand. */
  title?: string | undefined;
}) {
  const { disc, ring, dot } = TONES[tone];
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      className={`ora-logo-mark ${className}`.trim()}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      focusable="false"
    >
      <circle cx="32" cy="32" r="24" fill={disc} />
      <circle
        cx="32"
        cy="32"
        r="13"
        fill="none"
        stroke={ring}
        strokeWidth="7"
        strokeLinecap="round"
        strokeDasharray="62 19.7"
        transform="rotate(-3.4 32 32)"
      />
      <circle cx="41.2" cy="22.8" r="4.6" fill={dot} />
    </svg>
  );
}

export function OraOneLogo({
  size = 32,
  tone = "ink",
  wordmark = true,
  className = "",
}: {
  /** Mark height in px; the wordmark scales with it. */
  size?: number;
  tone?: OraOneLogoTone;
  wordmark?: boolean;
  className?: string;
}) {
  return (
    <span className={`ora-logo ${className}`.trim()} data-tone={tone}>
      <OraOneMark size={size} tone={tone} title={wordmark ? undefined : "OraOne"} />
      {wordmark ? (
        <span className="ora-logo-word" style={{ fontSize: Math.round(size * 0.66) }}>
          Ora<span className="ora-logo-word-accent">One</span>
        </span>
      ) : null}
    </span>
  );
}
