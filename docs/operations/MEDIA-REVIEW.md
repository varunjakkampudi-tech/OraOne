# Public media review

Status: **not visually reviewed** (brand assets below derive from the Theme v3 logo component; the favicon SVG was checked in code — indigo tile, white ring/dot — but no image was visually inspected). No image was opened or inspected for this review. The findings below come only from the file list, the generation prompts in `scripts/generate-images.ts` (which ask for no text, logos or human faces), and the page usage in `src/components/site/images.ts` and `src/components/site/templates.tsx`. A visual check by the owner is still required before launch.

## Images used on the public site

These generated images are referenced by the public site through `solutionImage()`, shown on the solution cards that link to:

| File                                           | Used on                                        | Prompt asks for                              | Action                                                 |
| ---------------------------------------------- | ---------------------------------------------- | -------------------------------------------- | ------------------------------------------------------ |
| `public/media/generated/solution-support.webp` | Solution card to `/solutions/customer-support` | Help-centre book, question mark, chat bubble | Owner to confirm visually. No person or logo expected. |
| `public/media/generated/solution-leads.webp`   | Solution card to `/solutions/lead-generation`  | Glass funnel with dots                       | Owner to confirm visually.                             |
| `public/media/generated/solution-sales.webp`   | Solution card to `/solutions/sales`            | Rising light line over tiles                 | Owner to confirm visually.                             |
| `public/media/generated/solution-small.webp`   | Solution card to `/solutions/small-business`   | Storefront with open sign                    | Owner to confirm visually.                             |

No image in this list is known to show a person or a client logo, so no replacement is recommended on current evidence. Generated images can still contain unrequested details, so the owner should look at all four before launch.

## Generated images not referenced by the public site

None remain: the 13 previously unreferenced generated images (`hero-*`, `feature-*`,
`use-*`, `about-mission.webp`) were deleted in the December 2026 cleanup (see
[CLEANUP-INVENTORY](CLEANUP-INVENTORY.md)). `public/media/generated/` now holds only
the four referenced `solution-*.webp` files above. Do not add new generated images to
a public page until the owner has viewed them.

## Studio screenshots — deleted in Phase 2

The product-screen captures that used to live at `public/media/studio-inbox.jpg`,
`studio-install.jpg`, `studio-assistant-editor.jpg`, `studio-assistants.jpg`,
`studio-knowledge.jpg` and `studio-leads.jpg` were **deleted in Phase 2** (with the old
logo and workspace-preview PNGs). They showed a personal account email in the header, so
they must not be restored or republished. The public site now frames the product with
labelled sample-data mockups instead (`src/components/site/images.ts` records this rule).
Any future screenshot must be captured from a generic sample workspace, checked for real
names, phone numbers and email addresses, and added to this review before publishing.

## Brand assets (Theme v3)

- `public/favicon.svg` / `public/favicon.png` and `public/og-image.png` carry the
  Theme v3 mark (indigo `#4F46E5` tile, white "O" ring and dot); the source
  component is `src/components/oraone/logo.tsx`. No people, customers or third-party
  logos.
- `public/fonts/` holds the self-hosted Inter variable font (the only family; Sora
  was removed with Theme v3) with its licence file (`public/fonts/LICENSE.txt`).
