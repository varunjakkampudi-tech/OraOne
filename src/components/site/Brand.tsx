// Public-site brand lockup (header + footer), Stitch theme 2026-12-23:
// deep-teal O-ring with a marigold dot in the opening, teal wordmark.
// Inline SVG only — never an <img> — so it stays crisp at 16px.
export function Brand() {
  return (
    <span className="brand ora1-brand">
      <svg
        className="ora1-brand-mark"
        width="34"
        height="34"
        viewBox="0 0 64 64"
        aria-hidden="true"
        focusable="false"
      >
        <circle cx="32" cy="32" r="24" fill="#0f5c54" />
        <circle
          cx="32"
          cy="32"
          r="13"
          fill="none"
          stroke="#ffffff"
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray="62 19.7"
          transform="rotate(-3.4 32 32)"
        />
        <circle cx="41.2" cy="22.8" r="4.6" fill="#e8a33d" />
      </svg>
      <span className="ora1-brand-word">
        Ora<span className="ora1-brand-word-accent">One</span>
      </span>
    </span>
  );
}
