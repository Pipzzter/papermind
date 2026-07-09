# Session 0 — Foundations: migration, theme engine, shell & primitives

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths. Read `parallel-plan-v3/DECISIONS.md`
(all), `parallel-plan-v3/CONTRACTS.md` (C1, C6, C7, C8), `parallel-plan-v3/DESIGN.md`
(§2–§11 are your build spec), and `parallel-plan/TESTING.md` first. You work **directly on
`main`** (no worktree) — you run ALONE; nothing else touches the repo until you're done.

> **You are the foundation.** Three parallel sessions build on your migration, tokens, and
> primitives immediately after you merge. Contract fidelity (names, props, paths) matters more
> than polish. If you must deviate from CONTRACTS, update `parallel-plan-v3/CONTRACTS.md` in
> the same commit and flag it in your report.

## Verified facts (trust; anchors are symbols, not line numbers)

- Alembic head is **`c9e2a7f4b1d8`** (`add_user_username_per_owner_subject_slug.py`); chain
  listed in each migration's `down_revision`. Config: `backend\alembic\env.py` reads
  `settings.database_url` (sync psycopg2); app uses `get_async_database_url()`.
- Models live one-per-file in `backend\app\models\` and are re-exported in
  `models\__init__.py`; backend tests create schema via `Base.metadata.create_all` against a
  disposable Postgres DB (see `backend\tests\conftest.py`), so new models must be imported
  there to exist in tests.
- `backend\app\models\user.py`: `User` has `username`(String(30), unique idx), `google_id`,
  `avatar_url`, nullable `hashed_password`, `gemini_api_key_encrypted`, `is_admin`,
  reset-token fields, `created_at/updated_at`.
- `backend\app\core\config.py`: frozen `Settings` dataclass; `frontend_base_url` already
  exists (used for reset links). No new env vars are needed for v3.
- Frontend tokens: `frontend\src\assets\main.css` — Tailwind v4 CSS-first; a single `@theme`
  block defines `--color-canvas/-soft`, `--color-surface(-soft/-strong/-hover)`,
  `--color-line(-soft/-strong)`, `--color-ink(-soft/-muted/-faint)`,
  `--color-accent(-strong/-soft/-ink)`, `--color-violet(-strong)`, `--color-success/danger/
  warn`, `--radius-xl2/xl3`, `--shadow-soft/elevated/glow`, three `--animate-*`; then `@layer
  base` (body + a `body::before` aurora gradient to DELETE, focus-visible, ::selection),
  `.scroll-thin`, `.text-gradient`, `.accent-gradient`, and `@layer components` with
  `.btn-primary` (indigo gradient), `.btn-ghost`, `.btn-danger` (has literal `#e11d48`),
  `.card` (gradient bg), `.eyebrow`; then global `.markdown` and `.citation-btn` (several
  `rgba(124, 139, 255, …)` literals). Fonts: `--font-sans` "Inter", `--font-mono` "JetBrains
  Mono" — **neither is actually loaded** (no @font-face, no link in `frontend\index.html`).
- `frontend\src\components\ui\BrandMark.vue` renders the logo + wordmark with the old indigo
  gradient. `frontend\public\favicon.ico` + `frontend\dist\favicon.ico` exist; index.html
  links the .ico.
- `frontend\src\components\layout\AppHeader.vue`: sticky header — BrandMark→`/`, links Home
  (always) + Library + Study (authed), "Start chatting" btn-primary → `/chat`, `sessionUnreachable`
  Reconnect button, `<UserMenu>`. `frontend\src\layouts\DefaultLayout.vue` hides it via
  `isBare = isChatPage || isAuthPage` (`route.path.startsWith('/chat')`, `meta.public`).
- Router `frontend\src\router\index.ts`: `beforeEach` — 404 passthrough; guests off non-public
  routes to `/login?redirect=`; **authed users are bounced OFF `meta.public` routes to home**;
  then `usernameGateRedirect` (pure fn in `router\usernameGate.ts`, unit-tested in
  `src\__tests__\router\usernameGate.spec.ts`). `afterEach` sets the title.
- Pinia setup-style stores in `frontend\src\stores\` (`auth`, `chat`, `materials`, `study`);
  toasts are module-level in `composables\useToast.ts`; shared UI in `components\ui\`
  (`AppModal`, `ConfirmModal`, `FormField`, `AlertBanner`, `ToastHost`, `UserAvatar`,
  `AppIcon` with an `IconName` union to extend for new glyphs).
- Frontend tests: Vitest + jsdom, specs in `src\**\__tests__\*.spec.ts` (17 files). Build =
  `npm run build` (type-check + vite), tests = `npm run test:unit` — run in `frontend\`.

## File ownership (yours alone)

Backend: new `models\subject_invite.py`, `models\activity_event.py`, `models\__init__.py`,
`models\user.py` (2 columns), new `services\activity.py`, the ONE new migration in
`backend\alembic\versions\`, matching tests. Frontend: `assets\main.css`, `index.html`,
`main.ts` (font imports), `package.json` (fontsource deps), `components\ui\{BrandMark,
UserChip, CopyField, SplitPane, ThemeToggle}.vue`, `composables\useTheme.ts`,
`components\layout\AppHeader.vue`, `router\index.ts` + `router\usernameGate.ts` (meta.open),
`public\favicon.svg`, `types\index.ts` (UserRef region), new unit tests. Plus committing
`parallel-plan-v3\`.

## Tasks

### 1. Migration + models + activity service (CONTRACTS C1)
Exactly one revision from `c9e2a7f4b1d8`, message `add profiles, subject invites, activity
events`. Add `users.github_url` (String(255) NULL), `users.bio` (String(500) NULL); create
`subject_invites` and `activity_events` per C1 (FKs, indexes, server defaults). New models
`SubjectInvite` (+ helper property `is_active` and `ActivityEvent.TYPES` frozenset per C5) —
re-export in `models\__init__.py`. `services\activity.py` `record_activity(...)` per C1:
best-effort (log+swallow its own errors), no commit. Tests: migration upgrades on a fresh DB
(the suite's create_all covers models); a small `record_activity` test (writes a row; a
failure — e.g. bad subject id — logs and does not raise).

### 2. Theme engine (DESIGN §2 — implement the skeleton verbatim)
Rewrite `main.css`: `--pm-*` palettes on `:root` + `html[data-theme="dark"]`, `@theme inline`
mapping (ALL existing token names preserved; violet aliased to amber), radii 0.75/1rem, warm
shadows, delete the aurora `body::before`, retint `::selection`/`.markdown code`/
`.citation-btn`, add `color-scheme`, add `.skeleton`. Rewrite `.btn-primary` (solid coral),
`.btn-ghost`, new `.btn-outline`, `.btn-danger` (solid, no `#e11d48`), `.card` (flat),
`.eyebrow` (accent-ink) per DESIGN §4–§6. Keep `.text-gradient`/`.accent-gradient` defined but
re-based on ink→accent / amber→coral. Add the FOUC script to `index.html` `<head>` (DESIGN §2
verbatim). `useTheme.ts` + `ThemeToggle.vue` per C6 (singleton state; system listener;
localStorage `papermind_theme`). Fonts: add `@fontsource-variable/playfair-display`, `inter`,
`jetbrains-mono` to package.json; import the three in `main.ts`; set the font tokens incl.
`--font-display`. Unit-test `useTheme` (persistence, system resolution via matchMedia mock,
dataset application).

### 3. Brand (DESIGN §11)
`BrandMark.vue` v2: Playfair wordmark `paper` + arch-M SVG (gradient `#F5B645→#E76F51`, the
path in DESIGN §11) + `ind`; keep the existing size props/usage sites working. New
`public\favicon.svg` (ink tile + arch-M) linked from `index.html` before the .ico fallback.
No other logo assets.

### 4. AppHeader v2 + open routes (C6, C7, DESIGN §8.6)
AppHeader: add **Chat** to the link set (Home · Library · Chat · Study, authed-gated as
today except Home), active-link underline style, `ThemeToggle` before `UserMenu`, and the
`compact` prop + `#context` slot (compact: 52px, context slot rendered, center links collapse
to a popover under 1024px). Non-compact default rendering must stay visually coherent on
existing pages (this session's only page-visible change is the restyle). Router: implement
`meta.open` in the guard per D7 — open routes skip the guest→login and authed→home bounces;
flip `/` to `{ open: true, title: 'Home' }`. Extend `usernameGateRedirect` inputs/tests only
if needed (gate continues to apply to authed users on open routes; guests untouched). Update
`usernameGate.spec.ts` accordingly. Note: with `/` open, an authed user hitting `/login`
still bounces to `home` (unchanged `public` handling) — verify a test covers both metas.

### 5. Shared primitives (C6, DESIGN §7)
`UserChip.vue` (UserRef-shaped prop, sizes xs/sm/md, RouterLink to `/u/${username}` when
`link !== false` — the route lands in Wave 1; RouterLink to a not-yet-registered path is fine
as it's only rendered from Wave-1+ code, but guard `link` to require `username`),
`CopyField.vue` (clipboard + execCommand fallback + toast), `SplitPane.vue` (props/behavior
per C6; keyboard-resizable divider with `role="separator"` `aria-orientation="vertical"`).
Add `UserRef` to `types\index.ts` in a `// --- v3 (S0): shared ---` region. Vitest for
UserChip (link vs plain, fallback name) and SplitPane (storage persistence, clamping).

### 6. Commit the plan folder
`git add parallel-plan-v3` and commit it (plus your work) in logical increments on `main`.

## Verification

Backend: `pytest` green from `backend\`; `alembic upgrade head` on a fresh DB single-headed.
Frontend: `npm run build` + `npm run test:unit` green from `frontend\`. Manual: run the app —
light theme by default, toggle→dark→system persists across reload, no aurora background, no
indigo anywhere in the shell/buttons/cards, Playfair renders on headings that use
`font-display`, favicon shows the new mark, `/` renders for a logged-out user (existing
HomePage hero is acceptable until S3), authed nav shows Home/Library/Chat/Study + toggle.
Both themes checked per DESIGN §13 on: Home, Login, Library, Profile, Chat, Study.

## Definition of done

Migration + models + `record_activity`; dual-theme token engine live with FOUC guard and
fonts; BrandMark/favicon; AppHeader v2 (+compact API, unused yet); `meta.open` guard; the
four primitives + UserRef type; plan folder committed; suites green. All committed to `main`;
no push.

## Final report

List: migration revision id; every new/changed file; exact primitive APIs as built (props/
emits) vs C6; any CONTRACTS/DESIGN deviations (updated in-file); notes for Wave-1 sessions
(e.g. gotchas in the guard or theme engine); confirmation `alembic heads` == your revision.
