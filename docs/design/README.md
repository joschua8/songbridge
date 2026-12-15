A near-black, product-focused marketing system: `canvas` (#010102) as the ground, `ink` (#f7f8f8) for type, and Linear lavender-blue `primary` (#5e6ad2) as the single chromatic accent. It reads as software-craft documentation — dense, technical, quietly luxurious. The chrome stays minimal so product screenshots carry each section.

## Content fundamentals

- Write like product documentation: short, concrete, confident. No exclamation marks, no emoji.
- Buttons are verb-first and two words or fewer: “Get started”, “Sign in”, “Read changelog”, “Contact sales”.
- Headlines in sentence case. Eyebrows (`eyebrow`) may be uppercase taxonomy labels.
- Show the product instead of describing it: every section leads with a `ProductScreenshotCard`.

## Colour

- Set every page on `canvas`. Never use `#000000` as the canvas and never ship a light-mode marketing page.
- Build hierarchy with the surface ladder, one step at a time: `canvas` → `surface-1` (default cards, panels, inputs, secondary buttons) → `surface-2` (featured or hovered cards, selected tabs, badges) → `surface-3` (sub-nav, menus) → `surface-4`. Don't skip levels.
- Edge every lifted surface with a 1px `hairline`; use `hairline-strong` on `surface-2` and inputs, `hairline-tertiary` for surfaces nested in surfaces.
- Spend `primary` only on: the brand mark, `Button` primary, the focus ring and link emphasis. Never as a section background, card fill or decoration. One primary button per view.
- `primary-hover` is the hover fill; `primary-focus` the pressed fill and focus-ring hue.
- Type: `ink` for headlines and body, `ink-muted` for secondary meta, `ink-subtle` for tertiary (tabs, footer, logos), `ink-tertiary` only for disabled text.
- `semantic-success` is the only status colour; always pair it with a word. `brand-secure` belongs to security surfaces only.
- No second accent, no atmospheric gradients, no spotlight cards. Product mockups may show the in-app tag palette but never several bright accents at once.

### Contrast notes (source values kept)

- `ink-tertiary` on `canvas` is 3.6:1 — below AA for small text; use it only for disabled states or 24px+.
- `primary` as text on `canvas` is 4.4:1; for small link text prefer `primary-hover` (7.3:1) or underline at 16px+.
- `on-primary` on `primary-hover` (the hover state) is 2.9:1, below AA.
- The specified focus ring (2px `primary-focus` at 50%) lands near 2.2:1 on `canvas`, under the 3:1 floor. If accessibility matters more than fidelity, draw it at full opacity.

## Typography

- Display: `display-xl` (80/600, −3px) for the hero, `display-lg` for section openers, `display-md` for sub-sections, `headline` for pricing tiers and CTA banners, `card-title` for feature cards, `subhead` for intros.
- Text: `body-lg` for hero subheads and quotes, `body` default, `body-sm` for card copy and nav, `caption` for meta and footer, `button` for every label, `eyebrow` for section labels.
- Pair display weight 600 with body weight 400; don't go to 700+.
- Track display aggressively negative (about −4% at 80px); body stays near zero; `eyebrow` alone tracks positive (+0.4px).
- `mono` lives inside product screenshots (code, issue IDs) — never on marketing chrome.
- Linear's own Display, Text and Mono faces are proprietary and not included. The stacks fall back to SF Pro on macOS, then **Inter** (and **JetBrains Mono**), loaded from Google Fonts by `components/bundle.css`.
- On mobile, scale `display-xl` toward `display-md` (about 36–40px).

## Spacing and layout

- 4px base. Card padding `space-lg`; testimonials `space-xl`; CTA banners `space-xxl`; `space-section` between sections.
- Buttons 8px × 14px; inputs 8px × 12px.
- Content max `content-max` (1280px). Card grids 3-up, 2-up below `bp-tablet`, 1-up below `bp-mobile-lg`.
- The dark canvas is the whitespace: separate sections by lifting onto `surface-1` panels, not by empty bands.
- Tap targets: CTAs ≥ `tap-cta`; inputs and tabs ≥ `tap-touch` on touch.

## Shape and depth

- `radius-md` for every button and input; `radius-lg` for cards and banners; `radius-xl` for screenshot panels; `radius-pill` only for tabs and status pills; `radius-full` for avatars. Never pill-round a CTA.
- Depth = surface ladder + hairline. No drop shadows. Lifted panels may carry a very faint white top-edge highlight (the source gives no exact value; the previews use 4% white).
- Focus: `focus-ring`.

## Imagery and iconography

- Product UI screenshots are the imagery: framed in `ProductScreenshotCard`, full content width, original aspect ratio, never cropped.
- Customer logos small (~24px tall) and monochrome on `canvas`.
- The source defines no icon set and no logo files. Set the brand name in type (`display` family, 600) until real marks are supplied; don't draw or approximate a logo.

## Components

`Button`, `TextInput`, `PricingTabs`, `StatusBadge`, `FeatureCard`, `PricingCard`, `ProductScreenshotCard`, `TestimonialCard`, `CustomerLogoTile`, `CtaBanner`, `ChangelogRow`, `TopNav`, `Footer` — each previewed with the `ds-*` classes in `components/bundle.css`, which read only token variables.
