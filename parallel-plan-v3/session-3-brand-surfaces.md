# Session 3 — Brand surfaces, landing page & color sweep

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths. Read `parallel-plan-v3/DESIGN.md`
(ALL — you are the primary consumer), `parallel-plan-v3/PRODUCT.md` (§1 pillars, §4.1 landing,
§4.2–4.5/4.10/4.14 restyles), `parallel-plan-v3/DECISIONS.md` (D1, D2, D9), and
`parallel-plan-v3/CONTRACTS.md` (C6, C7) first.

> **Precondition:** Session 0 is merged to `main`. You depend on: the Paper & Ink token engine +
> `useTheme`/`ThemeToggle` + fonts + `BrandMark` v2 + `AppHeader` v2 + `.btn-outline`/`.card`/
> `.skeleton` + `GoogleSignInButton`. If the theme engine or `useTheme` are missing from `main`,
> STOP and report. You add NO backend code and NO new API calls.

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-brand -b feat/brand-surfaces main
```
Work exclusively in the `-wt-brand` worktree.

## Verified facts (trust)

- Session 0 rebuilt `main.css` tokens/components and shipped `useTheme().resolved`
  (`'light'|'dark'`). Your job is the **pages/components** that still carry old-theme
  assumptions or hardcoded indigo/violet.
- `frontend\src\pages\HomePage.vue` today is a minimal hero (BrandMark + tagline + two
  RouterLinks). Per D7, `/` is now `meta.open` and `HomePage.vue` should become a **switcher**:
  `auth.isAuthenticated ? <DashboardView/> : <LandingView/>`. **You own only the guest
  `LandingView`**; the authed `DashboardView` is Session 5. For this wave, make `HomePage.vue`
  render `LandingView` for guests and, for authed users, a thin interim view = the existing hero
  content moved into `components\home\DashboardPlaceholder.vue` (Session 5 replaces it). Keep the
  switch trivial so S5's merge only swaps the authed branch.
- Auth pages use `components\auth\AuthShell.vue` (centered brand card). `GoogleSignInButton.vue`
  hardcodes `theme: 'filled_black'` — must become theme-aware (DESIGN §12).
- Pages that render via the shared `AppHeader`: Home, Library, Profile, Study, NotFound (all
  non-`/chat`, non-public). `frontend\src\components\home\` has `LibrarySubjectCard.vue`,
  `SpaceFilters.vue`, `NewSubjectModal.vue`. Study UI in `frontend\src\components\study\`.
- The old palette leaves these literals to purge (DESIGN §12 kill list): `#e11d48`;
  `rgba(124, 139, 255, …)`, `rgba(91, 108, 255, …)`, `rgba(139, 92, 246, …)`; class/token usage
  of `violet`, `text-gradient`, `accent-gradient` in templates. Grep:
  `#e11d48|124, 139, 255|91, 108, 255|139, 92, 246|violet|text-gradient|accent-gradient`.

## File ownership
**Frontend only.** New `frontend\src\pages\LandingView.vue` (or `components\home\LandingView.vue`),
`frontend\src\components\home\DashboardPlaceholder.vue`, edits to `HomePage.vue` (switcher),
`components\auth\AuthShell.vue` + `GoogleSignInButton.vue` (theme-aware) + the five auth pages
(`Login/Register/ForgotPassword/ResetPassword/ChooseUsername`) for restyle, `NotFoundPage.vue`,
`LibraryPage.vue` + `components\home\*` (restyle only — NOT navigation targets, that's S4/S5),
`StudyPage.vue` + `components\study\*` (restyle only). The DESIGN §12 sweep across any remaining
`frontend/src` file **you do not share with a Wave-1 sibling**.

> **Merge-safety (critical):** Do NOT edit files owned by Session 1 or Session 2 this wave:
> `pages\JoinPage.vue`, `components\profile\InviteManagerModal.vue`, `components\profile\
> SubjectMembers.vue`, `pages\ProfilePage.vue`, new `pages\UserProfilePage.vue`,
> `components\layout\UserMenu.vue`, `services.ts`, `types\index.ts`, `router\index.ts`. Those get
> the new tokens for free (they use semantic classes) and are restyled/QA'd in Session 6 if
> anything slipped. If you find a hardcoded indigo literal in one of those files, LIST it in your
> report for Session 6 instead of editing it.

## Tasks

### 1. Landing page (PRODUCT §4.1, DESIGN §8.7)
`LandingView.vue` — guest marketing page: large `BrandMark`, the tagline, a one-sentence
subline, primary CTA "Get started — it's free" → `/register` and secondary `.btn-outline`
"Sign in" → `/login`; the **four value-pillar tiles** (Learn Together / Share Knowledge / Stay
Focused / Achieve More — copy from PRODUCT §1) as DESIGN §8.7 icon tiles (reuse `AppIcon`
glyphs; add any missing to the `IconName` union — that file is Session-0-owned, so if a glyph is
missing, add it locally as an inline SVG in the tile component instead of editing `AppIcon`);
a **CSS/SVG product glimpse** (a stylized fake chat bubble with a `[1]` citation chip + a
"Study Group · 4 members" chip echoing the boards — pure CSS/SVG, NO screenshots/raster); a
"How it works" 3-step row (Create a space → Invite your friends → Chat & study together); a
simple footer (brand, © {year}, Sign in / Create account). No API calls, no fake metrics. Fully
responsive; both themes (this is THE marketing surface — make it the best-looking page).

### 2. Home switcher + interim dashboard
`HomePage.vue` → `auth.isAuthenticated ? DashboardPlaceholder : LandingView`. Move the current
hero into `DashboardPlaceholder.vue` verbatim-ish (on-brand), so an authed user still has a
usable home until Session 5. Keep the switch a two-line template so S5 swaps one branch.

### 3. Auth surfaces restyle (PRODUCT §4.2–4.5)
Restyle `AuthShell.vue` and all five auth pages to Paper & Ink (cards, buttons, inputs per
DESIGN §4–§5). Make `GoogleSignInButton.vue` theme-aware: pass GIS `theme` = `filled_black` when
`useTheme().resolved === 'dark'` else `outline` (re-render the button when the resolved theme
changes — watch `resolved`, re-init or re-render GSI). Copy may reference the value pillars
(PRODUCT §1) lightly. Keep all existing behavior (redirect handling, validation, flag-gating).

### 4. Library & Study restyle (PRODUCT §4.7, §4.10)
Restyle `LibraryPage.vue`, `LibrarySubjectCard.vue`, `SpaceFilters.vue`, `NewSubjectModal.vue`,
`StudyPage.vue` and `components\study\*` on the new system: flat cards with hover-lift (DESIGN
§5), coral primary / outline secondary buttons, amber/green/coral status chips (DESIGN §6),
Playfair on the page titles + space/guide names, `.skeleton` loaders where spinners-only pages
exist. **Do not change navigation targets or add attribution chips** (S4/S5 own those) — pure
visual. The subject `<select>` switchers become brand-styled selects.

### 5. NotFound + DESIGN §12 sweep
Restyle `NotFoundPage.vue` (brand + links Home/Library). Then run the kill-list grep across your
owned files and eliminate every hit: `.btn-danger`'s job is done by Session 0's class (remove
any local danger gradients), replace `rgba(124,139,255,…)`/indigo literals with
`var(--pm-accent-tint)` / `var(--color-accent-ink)` / amber equivalents, remove `text-violet`/
`bg-violet`/stray `text-gradient`/`accent-gradient` usages (or re-point to the amber-based
redefinitions where a warm gradient is intended, e.g. a hero flourish). List any hits found in
Session-1/2-owned files for Session 6.

## Verification
`npm run build` + `npm run test:unit` green (fix/adjust any snapshot/DOM tests your restyle
touches; add a small Vitest for the Google button theme-mapping and for `HomePage` switching
guest vs authed). Manual: `/` logged-out shows the landing page; both themes look right on
Landing, all auth pages, Library, Study, NotFound; the Google button restyles when you toggle
theme; grep of your owned files returns ZERO kill-list hits. Walk DESIGN §13 for every page you
touched, in BOTH themes.

## Definition of done
Landing page live for guests; home switcher + interim dashboard; all auth surfaces + Library +
Study + NotFound restyled and dual-theme-correct; theme-aware Google button; kill-list zeroed in
owned files; builds/tests green. Commit to `feat/brand-surfaces`; no merge; no push.

## Final report
Pages/components restyled; the landing page structure; the Google-button theming approach; any
kill-list literals found in Session-1/2-owned files (for Session 6); how `HomePage` switches
(so Session 5 knows exactly which branch to replace); any DESIGN deviations; deferred items.
