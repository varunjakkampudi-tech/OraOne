// OraOne brand mark: an indigo tile holding a white "O" ring, with one white
// dot riding the ring — the orb, plus the lead-notification dot the product
// exists to deliver. Colours come from the design tokens in styles.css
// (theme v3 white/ink/indigo) with literal fallbacks so the mark still
// renders outside the app shell (favicon, OG image, email) where the
// variables are not defined.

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
      className={className}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      focusable="false"
    >
      <rect x="2" y="2" width="60" height="60" rx="16" fill={tile} />
      <circle cx="32" cy="32" r="15" fill="none" stroke={ring} strokeWidth="6.5" />
      <circle cx="42.6" cy="21.4" r="6.5" fill={ring} stroke={tile} strokeWidth="2.5" />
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
    <span className={`ora-logo ${className}`.trim()}>
      <OraOneMark size={size} tone={tone} title={wordmark ? undefined : "OraOne"} />
      {wordmark ? (
        <span className="ora-logo-word" style={{ fontSize: Math.round(size * 0.66) }}>
          OraOne
        </span>
      ) : null}
    </span>
  );
}
