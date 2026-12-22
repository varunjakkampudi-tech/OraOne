// OraOne brand mark: an indigo tile holding a white "O" ring, with one white
// dot riding the ring — the orb, plus the lead-notification dot the product
// exists to deliver. Colours come from the design tokens in styles.css
// (theme v3 white/ink/indigo) with literal fallbacks so the mark still
// renders outside the app shell (favicon, OG image, email) where the
// variables are not defined. Geometry (keep logo.tsx, Brand.tsx and
// favicon.svg identical): ring r=14.5, circumference 91.1; 70 drawn and a
// 21.1 gap centred on the top-right diagonal, where the r=5.1 dot sits on
// the ring path with clear air either side, so the opening still reads at
// 16px favicon size instead of closing into a plain "O".

const TONES = {
  ink: { tile: "var(--brand, #4f46e5)", ring: "var(--brand-foreground, #ffffff)" },
  light: { tile: "var(--background, #ffffff)", ring: "var(--brand, #4f46e5)" },
  mono: { tile: "currentColor", ring: "var(--background, #ffffff)" },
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
  const { tile, ring } = TONES[tone];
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
      <rect x="2" y="2" width="60" height="60" rx="14" fill={tile} />
      <circle
        cx="32"
        cy="32"
        r="14.5"
        fill="none"
        stroke={ring}
        strokeWidth="7"
        strokeLinecap="round"
        strokeDasharray="70 21.1"
        transform="rotate(-3.4 32 32)"
      />
      <circle cx="42.3" cy="21.7" r="5.1" fill={ring} />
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
