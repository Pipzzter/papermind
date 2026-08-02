# 09 — Result of refactor v4

What actually shipped across the three waves, written after the wave-2 integration pass.
Companion to `00-ORCHESTRATOR.md` (the plan); where the two disagree, this file is what is true.

---

## 1. The seven asks, and where they landed

| # | Ask | Status |
|---|---|---|
| 1 | Authed `/` becomes the profile home (identity + my spaces as rows, sortable/filterable) | done — `pages/ProfileHomePage.vue`, rendered by `HomePage.vue` for authed users |
| 2 | A "Profile settings" button on Home → the account page, moved to `/settings` | done — `pages/ProfileSettingsPage.vue`; `/profile` redirects |
| 3 | Clicking a space opens a workbench; **Learn lives there**; `/study` goes away | done — `pages/SpacePage.vue` + `components/space/LearnTab.vue`; `StudyPage.vue` deleted |
| 4 | `/library` becomes discovery-only, newest first, server-side search, mine excluded | done — `pages/LibraryPage.vue` rewritten against `GET /subjects/public` |
| 5 | One consistent shell; the header must not change shape between pages | done — one `<AppHeader>` in `layouts/DefaultLayout.vue`, driven by `meta.shell` |
| 6 | Chat's PDF pane opens wide enough for a full A4 page, and zooms | done — `components/chat/PdfViewerPane.vue` rewritten; `max-w-3xl` cap removed |
| 7 | Theme is light or dark only — "System" removed | done — `ThemePref = 'light' \| 'dark'`; OS preference read once to seed |

---

## 2. What each wave shipped

### Wave 0 — foundation

**A · backend space API** (`01-backend-spaces-api.md`)

- Migration `b6f4a9c30e17_add_subject_member_created_at` — `subject_members.created_at`
  (`server_default=func.now()`, not null), with a working downgrade.
- `SubjectResponse` gained `last_activity_at`, `joined_at`, `members` (owner first, up to 5
  email-less `UserRef`s), `relation` (`owner|member|none`). Computed in the existing batch
  builder — O(1) queries per batch, no N+1. `is_subscribed` retained for back-compat.
- `GET /subjects/` gained `q`, `sort`, `visibility`, `relation` (all sorted/filtered in SQL).
- `GET /subjects/public` gained `q`, `sort`, `limit`, `offset`, `exclude_mine`, and now returns
  `PublicSubjectListResponse { subjects, total, has_more }`.
- `GET /documents/{id}/pages/{n}/image` gained `dpi` (96–400, default 200 — byte-identical for
  existing callers).
- New tests: `tests/api/v1/routers/test_subjects_discovery.py`.

**B · shell, nav, theme** (`02-shell-nav-theme.md`)

- `layouts/DefaultLayout.vue` owns the only `<AppHeader>`; frame chosen by `meta.shell`.
- `composables/useHeaderContext.ts` — `setCrumbs()` / `crumbs`, cleared by the router's
  `afterEach`. Pages publish breadcrumbs instead of mounting headers.
- `--app-header-h: 3.5rem`; new shared classes `.row-card`, `.badge`/`.badge-muted`/`.badge-accent`.
- Header nav is **Home · Discover · Chat**. `AppHeader`'s `compact` prop deleted along with chat's
  special case. `UserMenu` "Account" → `/settings`, plus a "Home" item.
- `useTheme`: `'system'` removed from the type; a stored legacy `'system'` migrates once against
  `prefers-color-scheme`; the `matchMedia` listener is gone. `resolved` kept as an alias of `theme`.

**C · shared space UI** (`03-shared-space-ui.md`)

- `components/spaces/`: `SpaceRow.vue` (the one row, `variant: 'mine' | 'discover'`),
  `SpaceBadges.vue`, `SpaceFilterBar.vue` (250ms debounce), `MemberStack.vue`, `spaceFilters.ts`.
- `composables/useGreeting.ts` (local-time greeting + today label).
- TS mirrors of the new contract: `Subject` extensions, `MySpaceSort`, `DiscoverSort`,
  `MySpacesQuery`, `DiscoverQuery`, `PublicSubjectListResponse`; `subjectsApi.list(params)` and
  `subjectsApi.listPublic(params)`.

### Wave 1 — features

**D · profile home** — `ProfileHomePage.vue` + `components/profile/ProfileIdentityCard.vue`;
`HomePage.vue` switches guest→landing / authed→profile home; `ProfilePage.vue` renamed to
`ProfileSettingsPage.vue` (rename only — the page itself was fine); recent conversations lifted out
of `DashboardView.vue` before deleting it.

**E · Discover** — `LibraryPage.vue` rewritten against a single endpoint instead of two plus
client-side grouping: server-side search + sort, `exclude_mine: true`, "Load more" that appends,
optimistic join with Undo, and three distinct empty states.

**F · Space workbench** — `SpacePage.vue` rewritten as a `meta.shell: 'full'` split pane
(`SplitPane`, key `papermind_space_split`), materials left / tab host right with `?tab=` as the
source of truth (`overview` · `learn` · `activity` · `about`), a materials overlay viewer, and a
`Materials / Workspace` switch below 900px. `LearnTab.vue` hosts the untouched
`GuidesTab`/`QuizzesTab`/`FlashcardsTab`. `StudyPage.vue` deleted. No API change was needed.

**G · chat shell + PDF** — chat dropped its own header and `h-screen`, publishes breadcrumbs, and
its pane constants moved to `MIN 25 / MAX 78 / default 46` with a maximize toggle. `PdfViewerPane`
gained a real zoom model (`fit-width` / `fit-page` / `scale` 0.25–5, persisted under
`papermind_pdf_zoom`), Ctrl/⌘+wheel zoom-at-cursor, `+`/`-`/`0`, double-click toggle, drag-to-pan,
and a 300-DPI re-fetch above 150%.

### Wave 2 — integration (this pass)

- Lint error fixed (`QuickSwitcher.vue` destructured an unused `open`).
- `useQuickSwitcher.buildPageItems` corrected: dead `Study → /study` entry removed, `Library`
  relabelled **Discover**, `Account → /profile` became `Settings → /settings`. The now-unused
  `'graduation'` member dropped from `SwitcherIcon`.
- Remaining literal `/profile` links repointed at `{ name: 'settings' }` in `ChatPanel.vue`,
  `UploadModal.vue` and `UserProfilePage.vue`; their copy now says "in your settings".
- `UserProfilePage.vue` binds `PublicSpaceCard` under its real name (was still `LibrarySubjectCard`).
- New design token `--color-on-accent` (`#fff8f0`) replaces every raw `text-[#fff8f0]` in a `class`
  attribute (6 components) and the two literal hexes in `.btn-primary` / `.btn-danger`.
- Copy + scale consistency: "Go to library" / "Browse the library" → **Discover spaces**;
  `ProfileSettingsPage`'s `h1` matched to Home's and Discover's; Home's "no spaces match" state
  matched to Discover's heading scale and voice.
- `subjectsApi.membersSummary` **removed** — nothing called it after the avatar stacks moved onto
  the embedded `Subject.members`. A comment at the old call site records that the backend route
  (`GET /subjects/{id}/members/summary`) is still live and tested, and what to do when a "see all
  members" affordance needs its fuller payload. The `MemberSummary` TS shape is kept as the mirror
  of that route.
- Second consistency sweep across the five destination pages:
  - `SpacePage`'s error `h1` now uses the app-wide `font-bold tracking-tight` heading scale
    (it was the only `font-semibold` `h1`).
  - `ProfileSettingsPage`'s four section `h2`s gained `font-display`, matching Home's section
    headings — the section scale is now one thing app-wide.
  - Discover's `SpaceRow` list and its skeletons moved from `space-y-3` to Home's `space-y-2.5`,
    so the same row renders with the same rhythm on both pages.
  - `ProfileSettingsPage`'s space-list skeleton uses the shared `.skeleton` class instead of a
    hand-rolled `animate-pulse` block.
  - Empty-state voice: Discover's "You're in every public space — nice." lost its trailing period
    and aside; it was the only empty-state title punctuated that way.
  - Space subscribe toast said "Added to your library" — a stale name for the Discover route. Now
    "Added to your spaces".
  - Last four user-visible uses of the retired word "library": `UserProfilePage`'s 404 CTA
    ("Browse the library" → **Discover spaces**, with the `compass` icon the `NotFoundPage` CTA
    uses), `NewSubjectModal` ("publish it later from your library" → "from the space's settings",
    which is where the toggle actually lives), `SubjectSettingsModal` and `AboutTab`
    ("the community library" → "Discover"). Remaining hits are code comments only.
- The one `@ts-expect-error` wave 1 introduced (`PdfViewerPane.spec.ts`, stubbing
  `URL.revokeObjectURL` which jsdom doesn't implement) was replaced with a type-clean
  `Object.defineProperty`. No suppression was added anywhere to reach green; the only two left in
  `src/` (`components/chat/markdown.ts`, `components/chat/__tests__/DocumentViewer.spec.ts`)
  predate this refactor.
- Docs: root `README.md` updated, `frontend/README.md` replaced, this file added.

---

## 3. The route table as shipped

| path | name | component | meta |
|---|---|---|---|
| `/login` `/register` `/forgot-password` `/reset-password` | as before | unchanged | `{public:true}` → bare |
| `/` | `home` | `pages/HomePage.vue` | `{open:true, title:'Home', shell:'page'}` |
| `/library` | `library` | `pages/LibraryPage.vue` | `{title:'Discover', shell:'page'}` |
| `/settings` | `settings` | `pages/ProfileSettingsPage.vue` | `{title:'Settings', shell:'page'}` |
| `/profile` | — | redirect → `/settings` | — |
| `/u/:username` | `user-profile` | `pages/UserProfilePage.vue` | `{title:'Profile', shell:'page'}` |
| `/space/:owner/:subjectSlug` | `space` | `pages/SpacePage.vue` | `{title:'Space', shell:'full'}` |
| `/chat` · `/chat/:owner/:subjectSlug` | `chat` · `chat-subject` | `pages/ChatPage.vue` | `{title:'Chat', shell:'full'}` |
| `/study/:owner/:subjectSlug` | — | redirect → `space` with `?tab=learn` | — |
| `/study` | — | redirect → `/` | — |
| `/join/:token` | `join` | `pages/JoinPage.vue` | `{open:true, shell:'page'}` |
| `/choose-username` | `choose-username` | `pages/ChooseUsernamePage.vue` | `{shell:'bare'}` |
| `/:pathMatch(.*)*` | `not-found` | `pages/NotFoundPage.vue` | `{shell:'page'}` |

`meta.shell`: `'page'` = header + `max-w-7xl` padded main · `'full'` = header + zero-padding
`h-[calc(100dvh-var(--app-header-h))]` main · `'bare'` = no header. A `public:true` route with no
`shell` is treated as `'bare'`.

---

## 4. New / changed API params

```
GET /subjects/
    q=<text>                          ILIKE over name + description
    sort=recent|joined|name|newest    default recent
    visibility=all|public|private     default all
    relation=all|owner|member         default all
 -> { subjects: SubjectResponse[] }

GET /subjects/public
    q=<text>
    sort=newest|active|members|documents|name   default newest
    limit=1..100                                default 30
    offset=>=0                                  default 0
    exclude_mine=true|false                     default true
 -> { subjects: SubjectResponse[], total: int, has_more: bool }

GET /documents/{id}/pages/{n}/image
    dpi=96..400                                 default 200
```

`SubjectResponse` additions: `last_activity_at`, `joined_at`, `members[]`, `relation`.

DB: `subject_members.created_at` (migration `b6f4a9c30e17`).

---

## 5. Deleted

Source:

- `frontend/src/pages/DashboardView.vue` — the authed home is `ProfileHomePage.vue` now.
- `frontend/src/pages/StudyPage.vue` — Learn is a Space tab.
- `frontend/src/components/home/librarySpaces.ts` — client-side grouping; the server sorts now.
- `frontend/src/components/home/SpaceFilters.vue` — superseded by `components/spaces/SpaceFilterBar.vue`.
- `frontend/src/components/space/MemberAvatarStack.vue` — superseded by `components/spaces/MemberStack.vue`.
- Renamed: `pages/ProfilePage.vue` → `pages/ProfileSettingsPage.vue`;
  `components/home/LibrarySubjectCard.vue` → `components/profile/PublicSpaceCard.vue`.
- `subjectsApi.membersSummary` (in `api/services.ts`) — the last uncalled wrapper. **Frontend
  only**: the backend route it wrapped is untouched. See §7.

Tests deleted with the code they covered (nothing was skipped or suppressed to reach green):

- `pages/__tests__/DashboardView.spec.ts` — the component no longer exists.
- `components/home/__tests__/librarySpaces.spec.ts` — covered the client-side grouping the server
  replaced.
- `components/home/__tests__/SpaceFilters.spec.ts` — replaced by
  `components/spaces/__tests__/SpaceFilterBar.spec.ts` and `.../spaceFilters.spec.ts`.
- `pages/__tests__/ProfilePage.spec.ts` — renamed to `ProfileSettingsPage.spec.ts` (same assertions,
  plus one for the new page title).

Tests **rewritten** rather than deleted:

- `composables/__tests__/useTheme.spec.ts` — the three-way toggle assertions became two-way, and two
  new cases cover migrating a stored legacy `'system'` value in each OS direction.
- `pages/__tests__/ChatPage.header.spec.ts` — asserted chat mounted its own `<AppHeader compact>`;
  now asserts it mounts none and publishes breadcrumbs instead.
- `pages/__tests__/SpacePage.spec.ts` — extended for the tab host and the `?tab=learn` deep link.
- `composables/__tests__/useQuickSwitcher.spec.ts` + `components/ui/__tests__/QuickSwitcher.spec.ts`
  (wave 2) — page list is now `/ · /library · /chat · /settings`, labelled Home · Discover · Chat ·
  Settings; the "filtered out" assertion checks `Discover`, and the test router lost `/study` and
  `/profile`.
- `pages/__tests__/UserProfilePage.spec.ts` (wave 2) — the "Edit profile" link is matched by the
  named `settings` route instead of the `/profile` path, and the card stub key is `PublicSpaceCard`.

---

## 6. Verification

Run from a clean tree, wave-2 pass complete:

| Gate | Result |
|---|---|
| `frontend` · `npm run type-check` (`vue-tsc --build`) | pass, 0 errors |
| `frontend` · `npm run lint` (`eslint . --fix --cache`) | pass, 0 errors / 0 warnings |
| `frontend` · `npm run test:unit` (`vitest run`) | **48 files, 328 tests, all passing** |
| `backend` · `python -m pytest -q` | **497 passed**, 45 warnings (pre-existing: stray `@pytest.mark.asyncio` on sync tests, a Starlette `HTTP_422_UNPROCESSABLE_ENTITY` deprecation) — see the caveat below |
| `frontend` · `npm run build` | pass — `✓ built in 2.11s`, no warnings |

Grep sweeps under `frontend/src` return **zero** hits for `gray-*`/`slate-*`/`zinc-*`/`neutral-*`/
`stone-*` utilities, `bg-white`, `text-black`, and hex literals inside `class` attributes.
`<AppHeader>` is mounted in exactly one file (`layouts/DefaultLayout.vue`). Zero hits for
`DashboardView` / `StudyPage` / `librarySpaces` / `SpaceFilters` / `MemberAvatarStack` imports,
for literal `to="/study"` / `to="/profile"` links or `name: 'study'`, and for `'system'` outside
`useTheme`'s documented one-time migration path.

**Backend caveat.** The 497-pass run happened early in the wave-2 pass, with the test Postgres
reachable, against backend code that this pass never edited (wave 2 is frontend + docs only). A
confirmation re-run late in the pass reported **226 passed / 271 skipped** — the DB-backed tests
skip themselves with a clear message when `postgresql+asyncpg://…localhost:5432` is unreachable,
and the local Docker engine had gone down. Re-run it with the DB up before trusting a clean bill:

```
docker compose -f docker/docker-compose.yml up -d papermind-db
cd backend && .venv/Scripts/python -m pytest -q      # expect 497 passed, 0 skipped
```

Smoke check (see §7 for what this does and does not prove): `npm run dev` boots in **514 ms** with
no warnings and logs nothing further while being exercised; `/`, `/library`, `/settings`, `/chat`,
`/space/:owner/:slug` and `/u/:username` all serve 200; `main.ts`, `App.vue`, `DefaultLayout.vue`,
`AppHeader.vue`, `api/services.ts` and all five destination pages transform to 200 without a
compile error; the `text-on-accent` utility is emitted by the Tailwind pipeline.

---

## 7. Known gaps and follow-ups

Honest list. Nothing here is a blocker; all of it is deliberate.

**Not verified**

- **No browser was driven.** The smoke check above is HTTP + module-transform level; the repo has
  no Playwright/Puppeteer to drive one, and no browser automation was available to this pass.
  "Every page renders the same header" is verified *structurally* (one `<AppHeader>`, one
  `--app-header-h`, one layout, and a spec asserting chat mounts none) — not visually. Nobody has
  looked at the two themes side by side on every surface since the refactor. Runtime console
  errors (as opposed to compile errors) would not have been caught.
- **The backend was not running** during the smoke check, so the pages were never exercised with
  real data; only their error/empty states are reachable that way.
- The PDF `scale` sizing formula (`naturalWidth * value / 2`) was flagged by wave 1 as needing
  empirical checking against a real A4 page at 100%. Still unchecked.
- **The final backend re-run was DB-less** (226 passed / 271 skipped). The full 497-pass run earlier
  in the same pass is the real number for this code — wave 2 changed no backend file — but the
  confirmation could not be repeated. See the caveat in §6.

**Deliberately left**

- **`useToast` has no action support.** Discover's "Undo join" is therefore an inline strip above
  the list rather than a toast action. Adding an optional `action: { label, onClick }` to
  `useToast` + `ToastHost` and collapsing the strip is the obvious follow-up; it was out of scope
  for a wave-1 page rewrite.
- **`GET /subjects/{id}/members/summary` has no client any more.** Every avatar stack is fed by
  `Subject.members` (owner + up to 5, inline, no extra round-trip), so the `subjectsApi`
  wrapper was deleted in wave 2. The **backend route stays** — it is live, covered by tests, and
  returns strictly more (11 members + the true total) than the embedded field, which is what a
  "see all members" affordance will need. Re-add a typed wrapper then, or retire the route.
- **Discover fires one extra probe request** (`{ limit: 1, exclude_mine: false }`) — but only when
  the catalogue comes back empty *and* there is no search term. It is what separates "you're in
  every public space" from "nobody has published one", and both empty states are load-bearing copy.
  A cheap request on a rare path buying an empty state that isn't a lie is a good trade; kept.
- **Space rows vs cards.** `SpaceRow` is the row for every *browse* surface (Home, Discover).
  Two surfaces deliberately don't use it:
  - `/u/:username` keeps card-shaped `PublicSpaceCard` — a profile is a showcase, not a worklist.
  - `/settings`' owned-spaces list renders `SubjectMembers` per space; it is a member-management
    control panel, not a space browser, so a 5.25rem row with badges and an avatar stack would be
    the wrong shape. Its skeleton keeps the matching compact `h-14`.
- **Home's recent-conversation rows are hand-rolled `.row-card` markup**, not a shared component.
  They duplicate `SpaceRow`'s monogram/label/meta structure inline. There is only one such list in
  the app, so extracting a second row primitive now would be speculative; extract it if a second
  conversation list appears.
- **`components/home/` still exists** with `LandingView.vue` and `NewSubjectModal.vue`. Both are
  genuinely shared (the landing page, and the create-space modal used by Home and Discover); moving
  them would be churn.
- **Backend/DB identifiers stay `subject*`** while every user-visible string says "Space", per
  ORCHESTRATOR C7. Renaming the API is a separate, breaking change.

**Smaller notes**

- Study components (`components/study/*`) were reused inside `LearnTab` unchanged; their test
  coverage is still thin (`ScopePicker` only).
- `NotFoundPage` still links to the `/library` **URL** — correct, only the label changed.
- The 45 pytest warnings predate this refactor (sync tests carrying `@pytest.mark.asyncio`, and one
  Starlette deprecation). Worth a cleanup pass, not part of this one.
