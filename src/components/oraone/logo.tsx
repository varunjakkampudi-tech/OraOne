// OraOne brand mark: an ink tile holding a paper "O" ring, with one amber dot
// riding the ring — the orb, plus the lead-notification dot the product exists
// to deliver. Colours come from the design tokens in styles.css (Ink & Amber)
// with literal fallbacks so the mark still renders outside the app shell
// (favicon, OG image, email) where the variables are not defined.

const TONES = {
  ink: { tile: "var(--ink, #0c1421)", ring: "var(--primary-foreground, #fdfaf4)" },
  light: { tile: "var(--header-foreground, #f2eee7)", ring: "var(--ink, #0c1421)" },
  mono: { tile: "currentColor", ring: "var(--background, #fbf9f5)" },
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
      <circle
        cx="42.6"
        cy="21.4"
        r="6.5"
        fill="var(--brand, #e69812)"
        stroke={tile}
        strokeWidth="2.5"
      />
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
