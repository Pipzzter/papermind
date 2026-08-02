# 02 — Shell: one layout, one header, two themes

**Wave 0 · Agent B · frontend shell only.**

## Why

Today `DefaultLayout` sniffs the URL and renders a *different* header on chat than everywhere
else — chat mounts its own `<AppHeader compact>` while other pages get the tall centred one, and
auth pages get none. The user's complaint is exactly this: "the navbar changes". The fix is one
header, one height, full-width, on every page, with the chat look as the reference. Pages
contribute a breadcrumb through a composable instead of mounting their own header.

Also: the theme has three states and should have two.

## Files you own

```
frontend\index.html
frontend\src\layouts\DefaultLayout.vue
frontend\src\components\layout\AppHeader.vue
frontend\src\components\layout\UserMenu.vue
frontend\src\components\ui\ThemeToggle.vue
frontend\src\composables\useTheme.ts
frontend\src\composables\useHeaderContext.ts          (new)
frontend\src\composables\__tests__\useTheme.spec.ts
frontend\src\router\index.ts
frontend\src\assets\main.css
frontend\src\App.vue
```
(all under `C:\Users\pipoj\PycharmProjects\papermind\`)

## 1. `AppHeader` — single variant

Delete the `compact` prop entirely. The one true header is what `compact` used to be:

- full width, `px-4`, height fixed at **56px** (`h-14`), sticky `top-0 z-30`,
  `border-b border-line-soft bg-canvas/85 backdrop-blur-xl`
- left: `BrandMark size="sm"` → `/`, then the breadcrumb slot region fed by `useHeaderContext`
  (§2) — chevron-separated, truncating, `text-sm text-ink-muted` with the last crumb `text-ink`
- centre-left nav: **Home · Discover · Chat**. `Study` is removed from the nav (Learn now lives
  inside a space). `Discover` points at `/library`. Labels visible from `md` up; icon-only below.
  Keep the 2px accent underline active treatment.
- right: `ThemeToggle`, the existing "Reconnect" affordance, `UserMenu`.

Publish the height as a CSS variable so full-height pages can subtract it:
in `main.css` `@layer base`, `:root { --app-header-h: 3.5rem; }`.

`UserMenu`: the "Account" item now points at `/settings` (route name `settings`). Add a
"Home" item pointing at `/`. Keep public-profile and log-out.

## 2. `useHeaderContext` (new)

```ts
// frontend/src/composables/useHeaderContext.ts
import type { RouteLocationRaw } from 'vue-router'
export interface HeaderCrumb { label: string; to?: RouteLocationRaw; icon?: string }
```
Module-singleton `crumbs: Ref<HeaderCrumb[]>` + `setCrumbs(c)`. Export `useHeaderContext()`.
Clear it on every navigation — do that from `router.afterEach` in `router/index.ts` (import the
setter there; do **not** make the header watch the route). Ship
`frontend\src\composables\__tests__\useHeaderContext.spec.ts` covering set + clear.

## 3. `DefaultLayout` — meta-driven, not path-sniffing

```
meta.shell === 'bare'  -> no header, no main padding      (auth pages, choose-username)
meta.shell === 'full'  -> header + <main class="h-[calc(100dvh-var(--app-header-h))] overflow-hidden">
default / 'page'       -> header + <main class="mx-auto max-w-7xl px-4 py-8 sm:px-6 sm:py-10">
```
A `public:true` route with no `meta.shell` is `'bare'`. Delete the `route.path.startsWith('/chat')`
special case. Keep `<QuickSwitcher />` / `<ToastHost />` mounted in `App.vue` as they are.

Note the vertical rhythm drops from `py-10 sm:py-14` to `py-8 sm:py-10` — with a 56px header the
old padding leaves the page content floating.

## 4. Router — the C1 table

Apply the route table from `00-ORCHESTRATOR.md` §C1 verbatim, including `meta.shell` on every
route. Specifically:

- `/profile` → `redirect: '/settings'`
- `/settings` → `() => import('@/pages/ProfileSettingsPage.vue')` **(agent D creates this file
  in wave 1 by renaming `ProfilePage.vue`; reference it now, it is expected to be missing until
  then — do not create it yourself)**
- `/study/:owner/:subjectSlug` → `redirect: to => ({ name:'space', params:to.params, query:{ tab:'learn' } })`
- `/study` → `redirect: '/'`
- remove the `study` route and the `StudyPage.vue` import
- `afterEach`: keep the `document.title` logic, add `setCrumbs([])`

Guards are unchanged in behaviour (auth gate + username gate). Verify
`router/__tests__/usernameGate.spec.ts` still passes.

## 5. Theme — light | dark only

Rewrite `useTheme.ts` per ORCHESTRATOR C6:

- `export type ThemePref = 'light' | 'dark'` (keep `ResolvedTheme` as an alias so importers
  don't break)
- read `localStorage['papermind_theme']`; accept only `'light'`/`'dark'`; **migrate a stored
  `'system'`** by resolving it once against `prefers-color-scheme` and writing the concrete value back
- no stored value ⇒ seed once from `prefers-color-scheme`, apply, and persist it
- delete the live `matchMedia('change')` listener entirely
- `resolved` stays exported and is now `computed(() => theme.value)`

`ThemeToggle.vue` becomes a two-state toggle (sun ⇄ moon), `aria-pressed`, tooltip
"Switch to dark/light". Drop the monitor icon and the three-way cycle.

`index.html`: update the inline FOUC guard to the same rules — stored `'dark'` ⇒ set
`data-theme`, stored `'light'` ⇒ leave it off, stored `'system'` or absent ⇒ fall back to
`matchMedia('(prefers-color-scheme: dark)')`. Keep both `theme-color` metas.

Update `composables/__tests__/useTheme.spec.ts`: the `'system'` cases become migration cases.

## 6. `main.css` additions

Only additive; do not restyle existing tokens.

- `:root { --app-header-h: 3.5rem; }`
- a `.row-card` component class for the new space rows: surface background, `border border-line`,
  `rounded-xl2`, hover raises to `bg-surface-hover` + `border-line-strong`, and a
  `focus-within:ring-2 ring-accent/50` treatment. Both themes.
- a `.badge` component class + `.badge-muted` / `.badge-accent` modifiers for the
  Public/Private/Owner pills (small, `rounded-full`, `text-[11px]`, `px-2 py-0.5`, border + tinted bg).

Agents C/D/E/F will use `.row-card` and `.badge`, so keep the names exact.

## Report back

The final route table as implemented, the header's rendered height, the `useHeaderContext` API,
and confirmation that `npm run type-check` passes **except** for the expected missing
`ProfileSettingsPage.vue`.
