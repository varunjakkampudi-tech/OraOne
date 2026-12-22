// Public-site brand lockup (header + footer).
//
// Mark: an open "O" ring — the conversation opening — with one solid dot
// sitting in the gap, the new-lead notification the product exists to
// deliver. Flat indigo tile, no gradient: the mark stays crisp at 16px
// (favicon size) and reads as a drawn logo, not a generated badge.
// Geometry is on a 64 grid so it can be ported 1:1 to favicon.svg /
// og-image and to src/components/oraone/logo.tsx when those are next
// touched — keep the three in sync.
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
        <rect x="2" y="2" width="60" height="60" rx="14" fill="#4f46e5" />
        {/* Open ring: circumference 2*pi*14.5 = 91.1; 70 drawn, 21.1 gap
            centred on the top-right diagonal, where the dot sits on the
            ring path as a bead in the opening, clear of both ring ends. */}
        <circle
          cx="32"
          cy="32"
          r="14.5"
          fill="none"
          stroke="#ffffff"
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray="70 21.1"
          transform="rotate(-3.4 32 32)"
        />
        <circle cx="42.3" cy="21.7" r="5.1" fill="#ffffff" />
      </svg>
      <span className="ora1-brand-word">
        Ora<span className="ora1-brand-word-accent">One</span>
      </span>
    </span>
  );
}
