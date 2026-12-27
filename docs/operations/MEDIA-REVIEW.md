# Public media review

Status: the home use-case photographs below were visually checked when they
were added (December 2026) — each one shows the industry its card describes,
with no readable personal data or client logos. Brand assets derive from the
Theme v3 logo component; the favicon SVG was checked in code (indigo tile,
white ring/dot). The owner should still look over the full set before launch.

## Images used on the public site

All public-site imagery is photography under the Pexels License (credits in
[IMAGE-CREDITS](../IMAGE-CREDITS.md)), referenced from
`src/components/site/images.ts`:

- Solution pages (`solutionPhoto()`, with descriptive alt text): `cafe-counter.webp`,
  `boutique-customers.webp`, `retail-counter.webp` and
  `shop-owner-customer.webp` in `public/media/photos/`.
- Home hero and solution imagery: `india-premium-store.webp`,
  `india-textile-shop.webp`, `india-electronics-shop.webp` and
  `india-market-merchant.webp` in `public/media/photos/`.
- Home use-case cards (`photoForUseCase()`): one industry-matched photo per
  card — `dental-clinic.webp`, `plumbing-repair.webp`,
  `fitness-studio.webp`, `online-shop-packing.webp`,
  `professional-practice.webp` and `letting-agency.webp`. No card repeats
  another card's photo; `src/components/site/images.test.ts` pins this.

The people in these photographs are stock-photo subjects, not customers;
the use-case section is labelled as illustrative examples on the page.

## Generated images

None remain. The last four (`public/media/generated/solution-*.webp`) were
deleted in December 2026 after `solutionImage()` moved to photography and
nothing referenced them, along with the `scripts/generate-images.ts`
generator that produced them (see [CLEANUP-INVENTORY](CLEANUP-INVENTORY.md)).
Do not add new generated images to a public page until the owner has viewed
them.

## Studio screenshots — deleted in Phase 2

The product-screen captures that used to live at `public/media/studio-inbox.jpg`,
`studio-install.jpg`, `studio-assistant-editor.jpg`, `studio-assistants.jpg`,
`studio-knowledge.jpg` and `studio-leads.jpg` were **deleted in Phase 2** (with the old
logo and workspace-preview PNGs). They showed a personal account email in the header, so
they must not be restored or republished. The public site now frames the product with
labelled sample-data mockups instead. Any future screenshot must be captured from a
generic sample workspace, checked for real names, phone numbers and email addresses,
and added to this review before publishing.

## Brand assets (Theme v3)

- `public/favicon.svg` / `public/favicon.png` and `public/og-image.png` carry the
  Theme v3 mark (indigo `#4F46E5` tile, white "O" ring and dot); the source
  component is `src/components/oraone/logo.tsx`. No people, customers or third-party
  logos.
- `public/fonts/` holds the self-hosted Inter variable font (the only family; Sora
  was removed with Theme v3) with its licence file (`public/fonts/LICENSE.txt`).
