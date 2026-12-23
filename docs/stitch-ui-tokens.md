# OraOne Stitch UI tokens (approved 2026-12-23)

Source: Stitch project 12101123172000743180, design-system board (seq 2).
Stream A owns these tokens; other streams use them, do not redefine.

## Colours (CSS vars in `src/styles.css`, re-asserted in `src/styles/selected-2026.css`)

| Token                                  | Value               | Tailwind utility                             | Use                                         |
| -------------------------------------- | ------------------- | -------------------------------------------- | ------------------------------------------- |
| `--brand` / `--primary`                | `#0F5C54` deep teal | `bg-primary`, `text-brand`                   | Primary buttons, links, active states, logo |
| `--brand-strong` / `--primary-hover`   | `#0B4A43`           | `text-brand-strong`, `hover:bg-brand-strong` | Hover, strong teal text                     |
| `--marigold`                           | `#E8A33D`           | `bg-marigold`                                | Sparing accent: logo dot, highlights        |
| `--marigold-soft`                      | `#FBEED3`           | `bg-marigold-soft`                           | "Coming soon" chips                         |
| `--marigold-ink`                       | `#8A5A12`           | `text-marigold-ink`                          | Text on marigold-soft                       |
| `--canvas` / `--background`            | `#FAF7F2` off-white | `bg-background`, `bg-canvas`                 | Page ground                                 |
| `--card`                               | `#FFFFFF`           | `bg-card`                                    | Cards, panels, inputs on canvas             |
| `--foreground` / `--ink`               | `#1C2420` charcoal  | `text-foreground`                            | Body/heading text                           |
| `--muted-foreground`                   | `#5A655F`           | `text-muted-foreground`                      | Secondary text                              |
| `--border`                             | `#E7E0D4` hairline  | `border-border`                              | Borders/dividers                            |
| `--mint` / `--brand-soft` / `--accent` | `#E3F0EC`           | `bg-mint`, `bg-brand-soft`                   | Soft teal surfaces, live chips, icon tiles  |
| `--success`                            | `#16794C`           | `text-success`                               | Live/success dots only                      |
| `--destructive`                        | `#C83A32`           | `text-destructive`                           | Errors/destructive only                     |
| `--ring`                               | `#0F5C54`           | `outline-ring`                               | Visible focus ring                          |

Legacy aliases kept for existing markup: `--cyan` = brand-strong,
`--amber` = `#B97A1E`, `--amber-soft` = marigold-soft, `--violet` = `#B97A1E`,
`--header-surface` = canvas, `--surface-dark` = canvas.

## Shape, type, layout

- Radius: cards/panels `rounded-2xl` (16px), buttons/inputs `rounded-xl`
  (12px), chips `rounded-full`. `--radius: 12px`, `--radius-2xl: 16px`.
- Shadow: `shadow-[var(--shadow)]` on cards only; no gradients/glow/glass.
- Type: Inter (self-hosted, `public/fonts/`) everywhere; headings bold,
  tracking `-0.03em`. Public scale in `src/components/site/layout.ts` (`TYPE`).
- Container: `CONTAINER` = max-w 1280px, px-5 / sm:px-6 / lg:px-8.
- Logo: `src/components/site/Brand.tsx` — teal O-ring circle, white ring,
  marigold dot, teal "OraOne" wordmark. Inline SVG, never `<img>`.
  `public/favicon.svg`, `public/favicon.png` and `public/og-image.png` match.
- Buttons: primary = teal bg, white text, h-12, rounded-xl, semibold;
  secondary = white card bg, hairline border. One primary CTA per screen:
  "Get started" → `/auth/sign-up`, with free-beta wording beside it.
  Sign-in label is "Login".

## Copy rules (every stream)

- Website chat + lead capture: live today, free beta, no payment details.
- WhatsApp, voice calls, Telugu: "Coming soon" (marigold-soft chip).
- Passwordless email-code sign-in. No invented prices, ratings,
  testimonials, customer counts or phone numbers. Sample data labelled
  "Sample". Footer year 2026.
