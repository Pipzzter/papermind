# PaperMind — frontend

The Vue 3 SPA. Everything here talks to the FastAPI backend under `/api/v1`; there is no
server-side rendering and no second backend.

See the [root README](../README.md) for the product, the API surface, and how to run the whole
stack. This file is about working *inside* `frontend/`.

## Stack

| | |
| --- | --- |
| Framework | Vue 3 (`<script setup lang="ts">` — no Options API in new code) |
| Build | Vite 6 |
| Language | TypeScript, strict. `any` is not allowed |
| Styling | Tailwind CSS v4, CSS-first config in `src/assets/main.css` |
| State | Pinia (`src/stores/`) |
| Routing | Vue Router 4 (`src/router/index.ts`) |
| Tests | Vitest + `@vue/test-utils` + jsdom |
| Docs/PDF | `markdown-it`. There is **no client-side PDF library**: every page arrives from the backend as a PNG (`GET /documents/{id}/pages/{n}/image`). |

Node **>= 20**.

## Scripts

```bash
npm install

npm run dev             # Vite dev server on :5173, /api proxied to the backend
npm run build           # type-check + production build into dist/
npm run preview         # serve the built dist/

npm run type-check      # vue-tsc --build   (must be clean)
npm run lint            # eslint . --fix --cache   (must be clean)
npm run test:unit       # vitest run
npm run test:unit:watch # vitest in watch mode
npm run format          # prettier over src/
```

`npm run type-check && npm run lint && npm run test:unit` is the gate. All three must pass before
anything is considered done.

Env vars live in `.env` (copy `.env.example`): `VITE_API_URL`, optional `VITE_PROXY_TARGET` for the
dev proxy, and `VITE_GOOGLE_CLIENT_ID` (leave empty to hide the Google button).

## Route + shell model

There is exactly **one** `<AppHeader>` in the whole app. `src/layouts/DefaultLayout.vue` mounts it
and picks the frame from the route's `meta.shell`:

| `meta.shell` | Frame |
| --- | --- |
| `'page'` (default) | header + `<main class="mx-auto max-w-7xl px-4 py-8 sm:px-6 sm:py-10">` |
| `'full'` | header + zero-padding `<main class="h-[calc(100dvh-var(--app-header-h))] overflow-hidden">` — the page owns its own scrolling (chat, the Space workbench) |
| `'bare'` | no header at all; the page owns the full screen (login, register, choose-username) |

A `meta.public === true` route with no `shell` is treated as `'bare'`.

**Never mount `<AppHeader>` from a page.** A page that needs context in the bar publishes a
breadcrumb instead:

```ts
import { setCrumbs } from '@/composables/useHeaderContext'
watchEffect(() => setCrumbs([{ label: space.value.name, to: { name: 'space', params } }]))
```

The router's `afterEach` clears the crumbs on every navigation, so no page has to clean up.

The three destinations are `/` (Home — your profile + your Spaces), `/library` (Discover — public
Spaces you have *not* joined) and `/space/:owner/:subjectSlug` (the workbench; Learn is a tab here,
via `?tab=learn`). `/profile` redirects to `/settings`, `/study/:owner/:slug` redirects to the
Space with `?tab=learn`, and bare `/study` redirects to `/`.

## Design tokens (Tailwind v4)

`src/assets/main.css` is the whole design system. Raw `--pm-*` palettes live on `:root` (light) and
`html[data-theme="dark"]`; `@theme inline` maps each semantic `--color-*` token onto them, so the
theme switches at runtime with no rebuild.

**Use semantic tokens only.** `bg-canvas`, `bg-surface`, `bg-surface-soft`, `text-ink`,
`text-ink-soft`, `text-ink-muted`, `text-ink-faint`, `border-line`, `text-accent`, `text-accent-ink`,
`text-on-accent` (the fixed foreground on an accent/gradient fill), `text-success`, `text-danger`,
`rounded-xl2` / `rounded-xl3`, `shadow-soft` / `shadow-elevated`.

**Never** write `gray-*`, `slate-*`, `zinc-*`, `bg-white`, `text-black`, or a raw hex inside a
`class` attribute. If a colour is missing, add a token to `main.css` — do not inline it. Every
change must look right in **both** themes; there are only two (`ThemePref = 'light' | 'dark'`,
no "System").

Shared component classes also live in `main.css`: `.card`, `.row-card`, `.badge` / `.badge-muted` /
`.badge-accent`, `.btn-primary` / `.btn-outline` / `.btn-ghost` / `.btn-danger`, `.skeleton`,
`.eyebrow`, `.scroll-thin`.

## Where things live

```
src/
├── api/            client.ts (fetch + ApiError + SSE) and typed service wrappers
├── assets/         main.css — the entire design system
├── components/
│   ├── spaces/     SHARED space UI: SpaceRow, SpaceBadges, SpaceFilterBar,
│   │               MemberStack, spaceFilters.ts — used by BOTH Home and Discover
│   ├── space/      the Space workbench: MaterialsTab, OverviewTab, LearnTab,
│   │               ActivityTab, AboutTab, SpaceHeader, SpaceTabs, SpaceViewer
│   ├── study/      guides / quizzes / flashcards, rendered inside LearnTab
│   ├── chat/       ChatPanel, MaterialsPanel, DocumentViewer, PdfViewerPane
│   ├── profile/    ProfileIdentityCard, ProviderKeyCard, PublicSpaceCard, invite modals
│   ├── layout/     AppHeader, UserMenu — the ONE header
│   └── ui/         AppIcon, AppModal, ConfirmModal, FormField, UserAvatar, UserChip,
│                   AlertBanner, SplitPane, QuickSwitcher, ToastHost, ProviderPicker
├── composables/    useTheme, useHeaderContext, useGreeting, useQuickSwitcher, useToast
├── layouts/        DefaultLayout — the shell
├── pages/          one file per route
├── router/         routes, meta.shell, auth + username guards
├── stores/         Pinia: auth, materials, chat, study
├── types/          shared types, mirroring the backend schemas
└── utils/          small pure helpers (each with a spec)
```

Rules of thumb:

- A space rendered as a **row** is always `components/spaces/SpaceRow.vue`. The only card-shaped
  space in the app is `components/profile/PublicSpaceCard.vue` on `/u/:username`, deliberately.
- Reuse the `ui/` primitives; do not hand-roll another modal, icon set, or avatar.
- Anything non-trivial and pure (filters, grouping, formatting) goes in its own module with a spec
  next to it, so it can be tested without mounting a component.
- Backend and DB identifiers stay `subject*`; every user-visible string says **Space**.

## Tests

Specs live in `__tests__/` beside the code they cover, named `*.spec.ts`. `vitest run` uses jsdom.
Mock the API at the `@/api/services` boundary rather than stubbing `fetch`. If a change makes a test
wrong, rewrite or delete it — never `it.skip`, `@ts-expect-error`, or `eslint-disable` to reach
green.
