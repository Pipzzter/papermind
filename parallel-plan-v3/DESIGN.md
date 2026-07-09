# DESIGN — the "Paper & Ink" system (v3 rebrand, dark + light)

This file is the **single source of truth for all visual work in v3**. It fully transcribes the
two brand boards the owner supplied (sessions cannot see those images — everything needed is
here). The system replaces "Scholarly Aurora" (dark indigo) with **Paper & Ink**: warm paper
backgrounds, ink text, coral accent, in exact dark and light variants.

Owner's intent: implement this styling now; a professional rebrand may come later, so **do not
over-invest in logo perfection** (D1) — exact tokens, exact type, pragmatic logo.

---

## 1. The brand boards, transcribed

Brand: **papermind** (wordmark lowercase; the "M" is a book-arch glyph in the warm gradient).
Tagline: *"The greatest platform for multiple students learning together."*
Value props (icon tiles): Learn Together · Share Knowledge · Stay Focused · Achieve More.

**Board A — dark:** background `#1A1A1A`, surfaces `#2A2A2A`, cream text `#FDF2E2`, accent coral
`#E76F51`, success green `#6FA68A`, warm amber `#F5B645`. Usage legend: Primary/Text (cream),
Accent/Highlight (coral), Success/Collaboration (green), Warm/Energy (amber),
Background/Surfaces (near-black), Subtle/Neutral (dark gray).

**Board B — light:** ink navy `#1E2A3A` (primary text), coral `#E76F51`, green `#6FA68A`, amber
`#F5B645`, subtle cream `#F7E7CE`, background `#FFF8F0`. Cards read as white/cream on the warm
background. Primary button = filled coral with light text; secondary = coral outline on cream.
"Study Group" chip: white card, round green icon tile, bold title, "4 members online" with a
green dot. Icon tiles: rounded squares in soft tints holding amber/green/coral glyphs.

**Typography (both boards):** Playfair Display Bold → Heading 1; Playfair Display Medium →
Heading 2; Inter Regular → body; Inter Light → caption/small. Illustration style: flat, warm,
rounded students-collaborating scenes (we approximate with CSS/SVG shapes only — no raster
assets in v3).

## 2. Token architecture (Session 0 implements exactly this)

Tailwind v4 CSS-first. **Every existing token NAME is preserved** so current utility classes
(`bg-canvas`, `text-ink-soft`, `border-line`, …) keep compiling — only values change, via a
runtime indirection so themes can switch without a rebuild:

- Raw palettes live on `:root` (light = default) and `html[data-theme="dark"]` as `--pm-*`
  custom properties.
- The `@theme` block becomes **`@theme inline`** mapping every `--color-*` token to its
  `var(--pm-*)` — required so Tailwind resolves utilities through the variable at runtime.
- Legacy tokens that have no place in Paper & Ink (`--color-violet`, `--color-violet-strong`)
  become **aliases of amber** so pre-sweep pages stay coherent until Session 3 removes their
  usages.

Skeleton for `frontend\src\assets\main.css` (values are normative):

```css
@import "tailwindcss";
/* Paper & Ink — light is default */
:root {
  --pm-canvas: #fff8f0;        --pm-canvas-soft: #fdf4e7;
  --pm-surface: #ffffff;       --pm-surface-soft: #fbf1e2;
  --pm-surface-strong: #f7e7ce; --pm-surface-hover: #f6edde;
  --pm-line: #eadfcc;          --pm-line-soft: #f1e8d8;   --pm-line-strong: #d9cbb2;
  --pm-ink: #1e2a3a;           --pm-ink-soft: #475369;
  --pm-ink-muted: #6e7789;     --pm-ink-faint: #98a0ae;
  --pm-accent: #e76f51;        --pm-accent-strong: #d8603f;
  --pm-accent-soft: #f0937b;   --pm-accent-ink: #b84a31;  /* readable coral for text on light */
  --pm-amber: #f5b645;         --pm-amber-strong: #e9a63b;
  --pm-success: #3f7159;       --pm-success-soft: #6fa68a;
  --pm-danger: #c43d3d;        --pm-warn: #946200;
  --pm-shadow-color: 30, 42, 58;           /* ink RGB for shadows */
  --pm-selection: rgba(231, 111, 81, 0.28);
  --pm-accent-tint: rgba(231, 111, 81, 0.10);   /* hovers/citation chips */
  --pm-accent-tint-strong: rgba(231, 111, 81, 0.18);
}
html[data-theme="dark"] {
  --pm-canvas: #1a1a1a;        --pm-canvas-soft: #1f1f1f;
  --pm-surface: #232323;       --pm-surface-soft: #282828;
  --pm-surface-strong: #2a2a2a; --pm-surface-hover: #303030;
  --pm-line: #3a3733;          --pm-line-soft: #2e2c29;   --pm-line-strong: #4a4640;
  --pm-ink: #fdf2e2;           --pm-ink-soft: #d9cfc0;
  --pm-ink-muted: #a89f92;     --pm-ink-faint: #7a7268;
  --pm-accent: #e76f51;        --pm-accent-strong: #f0805f;   /* hover LIGHTENS on dark */
  --pm-accent-soft: #f0937b;   --pm-accent-ink: #f2a38e;
  --pm-amber: #f5b645;         --pm-amber-strong: #f7c266;
  --pm-success: #6fa68a;       --pm-success-soft: #6fa68a;
  --pm-danger: #f07a6b;        --pm-warn: #f5b645;
  --pm-shadow-color: 0, 0, 0;
  --pm-selection: rgba(231, 111, 81, 0.35);
  --pm-accent-tint: rgba(231, 111, 81, 0.14);
  --pm-accent-tint-strong: rgba(231, 111, 81, 0.22);
}
@theme inline {
  --font-sans: "Inter Variable", "Inter", ui-sans-serif, system-ui, sans-serif;
  --font-display: "Playfair Display Variable", "Playfair Display", Georgia, serif;
  --font-mono: "JetBrains Mono Variable", "JetBrains Mono", ui-monospace, monospace;
  --color-canvas: var(--pm-canvas);           --color-canvas-soft: var(--pm-canvas-soft);
  --color-surface: var(--pm-surface);         --color-surface-soft: var(--pm-surface-soft);
  --color-surface-strong: var(--pm-surface-strong); --color-surface-hover: var(--pm-surface-hover);
  --color-line: var(--pm-line);   --color-line-soft: var(--pm-line-soft);
  --color-line-strong: var(--pm-line-strong);
  --color-ink: var(--pm-ink);     --color-ink-soft: var(--pm-ink-soft);
  --color-ink-muted: var(--pm-ink-muted);     --color-ink-faint: var(--pm-ink-faint);
  --color-accent: var(--pm-accent);           --color-accent-strong: var(--pm-accent-strong);
  --color-accent-soft: var(--pm-accent-soft); --color-accent-ink: var(--pm-accent-ink);
  --color-amber: var(--pm-amber);             --color-amber-strong: var(--pm-amber-strong);
  --color-violet: var(--pm-amber);            /* legacy alias — Session 3 removes usages */
  --color-violet-strong: var(--pm-amber-strong); /* legacy alias */
  --color-success: var(--pm-success);         --color-success-soft: var(--pm-success-soft);
  --color-danger: var(--pm-danger);           --color-warn: var(--pm-warn);
  --radius-xl2: 0.75rem;  --radius-xl3: 1rem;
  --shadow-soft: 0 1px 2px rgba(var(--pm-shadow-color), 0.06),
                 0 8px 24px -12px rgba(var(--pm-shadow-color), 0.14);
  --shadow-elevated: 0 1px 2px rgba(var(--pm-shadow-color), 0.08),
                     0 18px 48px -18px rgba(var(--pm-shadow-color), 0.28);
  --shadow-glow: 0 0 0 1px var(--pm-accent-tint-strong),
                 0 12px 32px -12px rgba(231, 111, 81, 0.35);  /* retired look; kept valid */
  /* keep the three --animate-* tokens and keyframes as-is */
}
```

Also in Session 0's main.css pass:
- **Delete the `body::before` aurora radial-gradients** (clean paper canvas; dark gets no glow).
- `::selection` → `var(--pm-selection)`; focus-visible outline stays `var(--color-accent)`.
- `.markdown` inline `code` background `rgba(124,139,255,0.12)` → `var(--pm-accent-tint)`; its
  color → `var(--color-accent-ink)`. `.citation-btn` rgba(124,139,255,…) literals → the two
  accent tints + `var(--color-accent-ink)` text.
- `color-scheme: light` on `:root` and `color-scheme: dark` on `[data-theme="dark"]` (native
  scrollbars/inputs follow the theme).

**Theme switching (Session 0):** `frontend\src\composables\useTheme.ts` — `theme:
'light'|'dark'|'system'` persisted to `localStorage['papermind_theme']` (default `'system'`);
resolves system via `matchMedia('(prefers-color-scheme: dark)')` and reacts to its `change`;
applies/removes `data-theme="dark"` on `<html>`. FOUC guard inline in `frontend\index.html`
`<head>` BEFORE the app script:

```html
<script>try{var t=localStorage.getItem("papermind_theme");
if(t==="dark"||((!t||t==="system")&&matchMedia("(prefers-color-scheme: dark)").matches))
document.documentElement.dataset.theme="dark"}catch(e){}</script>
```

## 3. Typography

- **Self-host** via npm: `@fontsource-variable/playfair-display`, `@fontsource-variable/inter`,
  `@fontsource-variable/jetbrains-mono` — imported once in `frontend\src\main.ts`. No font CDN
  (privacy story for universities).
- Display face (Playfair, via the `font-display` utility Tailwind generates from
  `--font-display`): page titles (h1, 1.75–2.25rem, weight 700), section/space/profile names
  (h2, 1.25–1.5rem, weight 500–600), landing hero (up to 3.5rem). Letter-spacing normal — never
  uppercase Playfair.
- UI face (Inter): everything else. Body 0.9375rem/1.6; captions 0.8125rem weight 300–400;
  buttons/labels 0.875–0.9375rem weight 500–600; `.eyebrow` stays Inter 600 uppercase but
  colored `--color-accent-ink`.
- Numbers in stats use Inter (tabular-nums), not Playfair.

## 4. Buttons (rewrite the component classes in place)

- `.btn-primary`: **solid `var(--color-accent)`** (no gradient), text `#fff8f0`, radius
  `--radius-xl2`, weight 600, size ≥0.9375rem (AA-large rule, §10), border 1px transparent,
  shadow-soft; hover `var(--color-accent-strong)` + translateY(-1px); active back; disabled
  opacity .5. Same in both themes.
- `.btn-ghost` (secondary-neutral): transparent → `var(--color-surface-soft)` bg, 1px
  `var(--color-line)`, text `var(--color-ink-soft)`; hover ink + line-strong + surface-hover.
- NEW `.btn-outline` (the boards' "Secondary Button"): transparent bg, 1.5px
  `var(--color-accent)` border, text `var(--color-accent-ink)`, weight 600; hover bg
  `var(--pm-accent-tint)`. Use beside a primary CTA (landing, empty states, invite modal).
- `.btn-danger`: solid `var(--color-danger)`, no gradient, white text.

## 5. Surfaces & cards

`.card`: flat `var(--color-surface)` (kill the gradient), 1px `var(--color-line)`, radius
`--radius-xl3`, `--shadow-soft`. Hoverable cards (library/space/profile): border →
`line-strong` + shadow-elevated + translateY(-2px), 150ms. Modals: surface + shadow-elevated;
backdrop `rgba(30,42,58,.4)` light / `rgba(0,0,0,.6)` dark (via a `--pm-backdrop` var).
Inputs: `var(--color-surface)` bg (NOT canvas), 1px line, radius-xl2, focus border accent +
3px `var(--pm-accent-tint)` ring; placeholder `ink-faint`.

## 6. Chips, badges, status

- Visibility badge: Private = surface-strong bg + ink-soft text + lock glyph; Public = success
  tint bg (`rgba(111,166,138,.14)`) + `--color-success` text + globe glyph.
- Ingestion status chips (existing `DocumentStatusChip`): pending/processing = amber tint bg +
  `--color-warn` text + spinner; completed = success tint + `--color-success`; failed = danger
  tint + `--color-danger`. Never pure amber text on light (§10).
- Member/"Study Group" chip (boards): surface card, round icon tile in green tint, bold Inter
  title, sub-caption with a green presence-style dot — use for member-count displays (no fake
  "online" claims; caption is "N members").
- `.eyebrow`, links: `--color-accent-ink` (theme-aware; never raw coral for small text on light).

## 7. Identity primitives (Session 0 builds; everyone uses)

- **`UserChip.vue`** (`frontend\src\components\ui\UserChip.vue`): `{ user: UserRef | {username?,
  full_name?, avatar_url?} | null, size?: 'xs'|'sm'|'md', link?: boolean (default true),
  subtitle?: string }`. Renders `UserAvatar` + name (full_name else @username else "Unknown");
  when `link` and `username` present, wraps in `<RouterLink :to="'/u/'+username">`. `xs` = 16px
  avatar + 0.75rem text (for material rows), `sm` = 20px, `md` = 28px.
- **Avatar stack**: overlapping `UserAvatar`s (−8px margin, 2px canvas ring), max 5 + "+N"
  disc in surface-strong. Part of `UserChipStack.vue` or inline on the Space page (Session 4).
- `UserAvatar` unchanged API; its gradient-initial fallback recolors: gradient
  `--color-accent → --color-amber`, letter `#fff8f0`.

## 8. Navigation & app shell

- **8.6 `AppHeader` (v2 of it, Session 0):** sticky, `bg-canvas/85` + backdrop-blur, bottom 1px
  `line-soft`. Left: BrandMark → `/`. Center-left links: Home · Library · Chat · Study (Inter
  500, `ink-muted`; active = `ink` + 2px accent underline offset 6px). Right: ThemeToggle
  (sun/moon icon button, ghost), then UserMenu (unchanged dropdown + Session 2 adds "Your
  profile"). **`compact` prop**: shrinks height 64→52px, hides the center links behind a "☰"
  popover under 1024px (chat needs width), and renders the **`#context` slot** (chat breadcrumb)
  between brand and links. Session 5 mounts the compact header in chat.
- **8.7 Icon tiles** (landing/empty states): 40px rounded-xl2 squares, tint bg (accent/amber/
  success at 12–16% alpha), glyph in the matching *-ink/deep color — echoes the boards' bottom
  strip.
- Quick switcher (Session 5): AppModal-based palette, input on top, grouped results (Pages /
  Spaces / Conversations), ↑↓ + Enter, `Ctrl/Cmd+K`, `aria-label="Quick switcher"`.

## 9. Feedback (carry-over from v2, unchanged)

Toasts (`useToast`) for action outcomes; `AlertBanner` for form/inline validation; every
destructive action goes through `ConfirmModal`; every new dialog is built on `AppModal`;
`FormField` for inputs. Loading = skeleton blocks (`.skeleton` utility: surface-strong bg,
shimmer via existing fade animations; add the tiny class in Session 0), never spinners-only
pages. Empty states: icon tile + one Playfair line + one Inter sentence + primary action.

## 10. Accessibility — contrast rules (normative)

Computed ratios for this palette (rounded):

| Pair | Ratio | Verdict / rule |
|---|---|---|
| ink `#1E2A3A` on canvas `#FFF8F0` | ~13.7 | body text light ✓ |
| cream `#FDF2E2` on `#1A1A1A` | ~15.6 | body text dark ✓ |
| coral `#E76F51` on `#FFF8F0` | ~3.0 | **large text only** (≥1.5rem or ≥0.9375rem bold); never captions |
| `#FFF8F0` on coral fill | ~3.0 | buttons OK at ≥0.9375rem weight 600 (AA-large); don't shrink |
| accent-ink `#B84A31` on `#FFF8F0` | ~4.9 | links/small accent text light ✓ |
| coral `#E76F51` on `#1A1A1A` | ~5.6 | accent text dark ✓ |
| success `#3F7159` on `#FFF8F0` | ~5.4 | ✓ (raw `#6FA68A` on light = 2.7 — decorative only) |
| amber `#F5B645` on light | ~1.7 | **never text on light**; badge bg with ink text (~8) ✓ |
| warn `#946200` on `#FFF8F0` | ~4.8 | ✓ |
| danger `#C43D3D` light / `#F07A6B` dark | ~4.9 / ~6.4 | ✓ |

Plus: visible focus ring everywhere; `prefers-reduced-motion` disables translate/hover-lift
animations; theme toggle has `aria-label`; charts/status never rely on color alone (icons+text).

## 11. Logo & app icon (pragmatic per D1)

- **`BrandMark.vue` v2**: lowercase Playfair Display 700 wordmark — `paper` in
  `var(--color-ink)`, then the **arch-M SVG glyph**, then `ind`. Sizes sm/md/lg as today.
- Arch-M glyph (inline SVG in BrandMark; approximate the boards' double-arch "m" — pixel
  perfection NOT required):

```svg
<svg viewBox="0 0 72 64" aria-hidden="true">
  <defs><linearGradient id="pmArc" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#F5B645"/><stop offset="1" stop-color="#E76F51"/>
  </linearGradient></defs>
  <path fill="url(#pmArc)" d="M10 56 V33 C10 19 19 12 28 12 c5.2 0 8.9 2.5 11 6.5
    C41.1 14.5 44.8 12 50 12 c9 0 12 7 12 21 v23 H50 V33 c0-6-2.2-9-6.5-9 -4.3 0-6.5 3-6.5 9
    v23 H25 V33 c0-6-2.2-9-6.5-9 -4.3 0-6.5 3-6.5 9 v23 Z"/>
</svg>
```

- **Favicon** (`frontend\public\favicon.svg`, linked from index.html with the existing .ico as
  fallback): 64×64 rounded-rect (`rx="14"`) filled `#1E2A3A`, the arch-M centered at ~60% size.
- The old gradient BrandMark colors (indigo/violet) must not survive anywhere.

## 12. Hardcoded-color kill list (Session 3's sweep checklist)

Session 0 fixes main.css itself; Session 3 greps the rest of `frontend/src` and eliminates:
`#e11d48` (btn-danger gradient), any `rgba(124, 139, 255, …)` / `rgba(91, 108, 255, …)` /
`rgba(139, 92, 246, …)` literals, `text-violet`/`bg-violet`/`accent-gradient`/`text-gradient`
usages in templates (replace with accent/amber equivalents or plain ink; `.accent-gradient` is
redefined amber→coral and may stay where a warm gradient is wanted, e.g. hero accents),
`theme: 'filled_black'` on the Google button → pick by active theme (`filled_black` dark /
`outline` light), and any component-local hex colors. Grep patterns:
`#e11d48|124, 139, 255|91, 108, 255|139, 92, 246|violet|text-gradient|accent-gradient`.

## 13. Dark/light QA checklist (every session, and Session 6 fully)

Both themes × every page you touched: text readable (no cream-on-cream / ink-on-ink), borders
visible, focus rings visible, status chips legible, modals + backdrops correct, Google button
variant matches theme, PDF/page-image viewer chrome legible (the page images themselves stay
white — give the viewer pane a neutral `surface-soft` well), toasts legible, selection color
sane, no leftover indigo/violet. Toggle mid-session — nothing may require a reload.
