# Session 6 — Integration, QA & release (v1.2.0)

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths. You run **ALONE, last, directly on
`main`** after BOTH waves are merged. Read `parallel-plan-v3/PLAN.md`, `PRODUCT.md` (§5 golden
demo path is your acceptance script; §6–§7 framing/non-goals), `DECISIONS.md`, `CONTRACTS.md`,
and `DESIGN.md` (§10 contrast, §12 kill list, §13 dual-theme checklist), plus every session's
**Final report** (they flag deviations and cross-session hand-offs you must reconcile).

> **Precondition:** Wave 1 (`feat/invite-links`, `feat/profiles-attribution`,
> `feat/brand-surfaces`) and Wave 2 (`feat/space-page`, `feat/navigation`) are merged to `main`
> per PLAN.md. If a merge is outstanding, do it first (order in PLAN.md), resolving the additive
> overlaps (services.ts/types/index.ts per-session regions; router.ts route blocks) by keeping
> BOTH sides.

## Goals
Ship a coherent, demo-ready **v1.2.0**: verify the migration chain, get all suites green, walk
the golden path in a real browser in BOTH themes, fix integration seams, reconcile deviations,
update docs, and tag.

## Tasks

### 1. Merge & migration verification
- `alembic heads` prints exactly ONE head (Session 0's `add profiles, subject invites, activity
  events`). `alembic upgrade head` on a FRESH DB succeeds; `alembic downgrade -1` then `upgrade
  head` round-trips. Confirm no session snuck in a second migration (grep
  `backend\alembic\versions\` for revisions newer than `c9e2a7f4b1d8` — there must be exactly
  one).
- Reconcile every "DEVIATION"/"report" flag from the session final reports against CONTRACTS;
  where a session updated CONTRACTS on its branch, make sure the merged CONTRACTS.md is coherent
  (no contradictory duplicate blocks).

### 2. Suites green
- Backend: `pytest` from `backend\` — all green (Postgres+pgvector per `parallel-plan/
  TESTING.md`). Investigate/fix any failure caused by merge interaction (e.g. activity recording
  changing a mutation's response, `uploaded_by`/`owner` joins, invite access rules).
- Frontend: `npm run build` + `npm run test:unit` from `frontend\` — all green (type-check
  included). Fix merge-induced type errors in `services.ts`/`types/index.ts` (duplicate/overlapping
  regions) and any test broken by the restyle.

### 3. Cross-session seam fixes (the integration bugs live here)
- **De-dup `formatActivity`**: Sessions 2 and 4 may each have one — keep a single shared util
  (prefer a `frontend\src\utils\` or `components\space\activity.ts` location) and point both the
  Space page Activity tab (S4) and anywhere else at it.
- **Links resolve**: every `/space/:owner/:slug` link built by Session 5 (chat breadcrumb, quick
  switcher, dashboard) and Session 4 (library cards) now hits the real `SpacePage`. Click each.
- **Invite → Space round-trip**: `/join/:token` accept redirects to the Space page (S1 chose the
  target; confirm it resolves now that S4's route exists). New-user round-trip: guest opens an
  invite → register/Google → choose-username → lands back on `/join/:token` → joins → Space page.
  Fix any dropped `?redirect` across login/gate/join.
- **Attribution end-to-end**: a member (not the owner) uploads a doc → their `UserChip` shows on
  the Space page AND the chat materials panel; the Activity feed logs `document_uploaded` by them.
- **Header everywhere**: confirm the global `AppHeader` (nav + ThemeToggle + UserMenu) renders on
  Home(dashboard)/Library/Study/Profile/UserProfile/Space AND chat (compact) — no page is a
  dead end; no double scrollbars in chat.
- **Reserved handles**: `/u/me`, `/u/space`, `/u/join`, `/u/u` and space/owner collisions behave
  (reserved set covers `u`, `space`, `join`, `me`).

### 4. Golden-path E2E in a real browser (PRODUCT §5), both themes
Bring the stack up (`docker\docker-compose.yml`, then `alembic upgrade head` inside the backend
container per the resilient-boot design), or run backend + `npm run dev` locally. Drive the
FULL path with two accounts using the `/run` or `/verify` skill (real browser):
Landing → Google/password sign-in → dashboard → create space → upload 2 files (status chips →
completed) → copy invite link → second account opens link → joins → uploads 1 file → first
account's Space page shows both uploaders' chips + Activity feed + member stack → open chat, ask
a question → cited answer → click citation (preview) → Study tab, generate a quiz → visit the
friend's `/u/:username` (GitHub link opens) → toggle dark↔light mid-session (no reload, nothing
breaks). Capture a screenshot of the Space page and the chat in BOTH themes. Fix anything that
breaks; re-run until the whole path is clean.

### 5. Dual-theme + a11y + kill-list pass (DESIGN §12/§13)
- Grep the WHOLE `frontend\src` for the kill list (`#e11d48|124, 139, 255|91, 108, 255|139, 92,
  246|violet|text-gradient|accent-gradient`) — resolve every remaining hit (including the ones
  Session 3 flagged in Session-1/2-owned files). Zero indigo/violet remains.
- Walk DESIGN §13 on every page in BOTH themes: text/border/focus/status/modal/backdrop/Google-
  button/viewer legibility; toasts; selection color. Spot-check the §10 contrast pairs on real
  rendered surfaces (coral text never on light captions; amber never text-on-light).
- Keyboard: tab through the header nav, quick switcher, invite modal, space actions — visible
  focus throughout; `prefers-reduced-motion` honored.

### 6. Docs & release
- Update `README.md`: v1.2.0 features (invite-link groups, public profiles + GitHub, Space page,
  activity/attribution, dark+light theming, universal nav + Ctrl+K, landing page), the theme
  toggle, and the invite/join flow. Note known gaps / future work aggregated from session
  reports (custom avatar upload, invite emails, moderation, light/dark parity caveats, the
  business-framing deferrals from PRODUCT §6–§7).
- Env docs: confirm NO new required env vars (v3 added none); `.env.example` files still valid.
- Final report + version bump: any user-facing version string, then tag:
  ```powershell
  git -C C:\Users\pipoj\PycharmProjects\papermind tag v1.2.0
  ```
  (Tag only; do not push. Recent tags: `v1.0.0`, `v1.1.0`.)

## Verification
Single alembic head + fresh-DB upgrade/downgrade clean; `pytest` + `npm run build` +
`npm run test:unit` all green; the golden path completes end-to-end in a real browser in both
themes with two accounts; kill-list grep is empty; README updated; `v1.2.0` tagged.

## Definition of done
Merges reconciled, migration chain linear+single-headed, all suites green, golden demo path
verified in-browser (both themes, two accounts), integration seams fixed, dual-theme/a11y/kill-
list clean, README + docs updated, `v1.2.0` tagged on `main`. No push.

## Final report
Merge order + conflicts resolved; migration verification output; test results (backend +
frontend counts); the golden-path walkthrough result with the theme screenshots; every
integration bug found and how you fixed it; deviations reconciled against CONTRACTS; the
aggregated known-gaps/future-work list (feeding a potential v4 / the business-framing roadmap);
confirmation of the `v1.2.0` tag.
