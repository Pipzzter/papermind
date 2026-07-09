# PaperMind — Groups, Identity & Rebrand (Plan v3)

Seven self-contained session prompts that take PaperMind from v1.1 (+ username handles /
owner-scoped URLs) to **v1.2.0**: invite-link groups ("group-only knowledge"), public user
profiles with GitHub links, per-material attribution + space activity feeds, a dedicated
split-screen **Space page**, the exact dark+light **"Paper & Ink" rebrand** from the owner's
brand boards, and **universal navigation** (global header everywhere — including chat — plus a
Ctrl+K quick switcher and a public landing page).

The prompts are written for **Claude Opus 4.8** sessions working **autonomously to completion**.
Each session embeds facts verified during planning; trust them (spot-checks fine) and do not
re-explore the repo broadly. **v3 anchors facts to file paths + symbol names, not line numbers**
(symbols survive drift; `grep` for them).

Four companion documents are the shared source of truth — every session reads the ones it's
told to before writing code:

- **`PRODUCT.md`** — vision, page-by-page spec (what belongs on every screen), demo path,
  business framing and non-goals.
- **`DESIGN.md`** — the complete Paper & Ink design system (both themes' exact tokens,
  components, logo SVG, contrast rules). The brand-board images are fully transcribed here —
  sessions never need them.
- **`DECISIONS.md`** — locked product/design choices. Do not re-litigate.
- **`CONTRACTS.md`** — exact API/type contracts for everything new or changed.

## How to run

1. Open a fresh Claude Code session (model: **Opus 4.8**, max thinking recommended) in
   `C:\Users\pipoj\PycharmProjects\papermind`.
2. Paste the **entire contents** of one `session-N-*.md` file as the first message.
3. Sessions in the same wave run **in parallel** (one Claude Code session each), each in its
   own git worktree.
4. Between waves, **merge** (below), then start the next wave.

## Execution order

```
Session 0  — Foundations: migration, theme engine, shell primitives   (ALONE, on main)
                          |
        ┌─────────────────┼─────────────────┐
Session 1             Session 2         Session 3          (WAVE 1 — parallel)
Invite links          Profiles &        Brand surfaces
& join flow           attribution       & landing page
        └─────────────────┼─────────────────┘
                  MERGE WAVE 1 → main
                          |
                 ┌────────┴────────┐
           Session 4          Session 5                    (WAVE 2 — parallel)
           Space page         Navigation, home
           (split-screen)     dashboard & chat shell
                 └────────┬────────┘
                  MERGE WAVE 2 → main
                          |
Session 6  — Integration, QA & release v1.2.0               (ALONE, on main)
```

Wave 2 is deliberately after Wave 1: the Space page (S4) consumes S1's `InviteManagerModal`,
S2's `uploaded_by`/activity/members-summary APIs, and S3's styling; S5 rewires links into pages
S3/S4 finish and builds the authed dashboard on S2's data.

## Branches & worktrees

| Session | Branch | Worktree path |
|---|---|---|
| 0 | `main` (direct) | main repo |
| 1 | `feat/invite-links` | `C:\Users\pipoj\PycharmProjects\papermind-wt-invites` |
| 2 | `feat/profiles-attribution` | `C:\Users\pipoj\PycharmProjects\papermind-wt-profiles` |
| 3 | `feat/brand-surfaces` | `C:\Users\pipoj\PycharmProjects\papermind-wt-brand` |
| 4 | `feat/space-page` | `C:\Users\pipoj\PycharmProjects\papermind-wt-space` |
| 5 | `feat/navigation` | `C:\Users\pipoj\PycharmProjects\papermind-wt-nav` |
| 6 | `main` (direct) | main repo |

## Migrations rule

**Only Session 0 creates an Alembic migration** — exactly one, chaining from head
`c9e2a7f4b1d8` (CONTRACTS C1: `users.github_url`/`bio`, `subject_invites`,
`activity_events`). Any other session that hits a schema need STOPS that sub-task and reports
it. `alembic heads` must stay single-headed throughout.

## Merging a wave

After all sessions in a wave report done (each leaves committed work on its branch):

```powershell
# Wave 1, in the main repo:
git checkout main
git merge --no-ff feat/invite-links
git merge --no-ff feat/profiles-attribution
git merge --no-ff feat/brand-surfaces

# Wave 2:
git merge --no-ff feat/space-page
git merge --no-ff feat/navigation
```

**Known overlaps (all additive — keep BOTH sides):**

- Wave 1: `frontend/src/api/services.ts` + `frontend/src/types/index.ts` (S1 invites region,
  S2 profiles/attribution region — per-session commented blocks, CONTRACTS C8);
  `frontend/src/router/index.ts` (S1 adds `/join/:token`, S2 adds `/u/:username` + retitles
  `/profile`, S3 touches only the `home` route's view wiring); `backend/app/api/v1/routers/__init__.py`
  (S1 registers the invites router — only S1 touches it); `components/profile/SubjectMembers.vue`
  is S1-only (invite manager entry); `ProfilePage.vue` is S2-only; S3 must NOT restyle files
  owned by S1/S2 in this wave (listed in session 3's prompt).
- Wave 2: `router/index.ts` again (S4 adds `/space/...`, S5 edits the `home` route view);
  `LibrarySubjectCard.vue` is S4's (link → space page); `ChatPage.vue` + `MaterialsPanel.vue`
  are S5's. S4/S5 are otherwise disjoint by design.

After each wave merge run: backend `pytest` (from `backend/`), frontend `npm run build` +
`npm run test:unit` (from `frontend/`), and `alembic upgrade head` against a fresh DB, before
starting the next wave. Optionally clean worktrees: `git worktree remove <path>`,
`git branch -d <branch>`.

## What each session delivers

- **0 — Foundations:** the single migration + `SubjectInvite`/`ActivityEvent` models +
  `record_activity` service; the entire Paper & Ink theme engine (dual-theme tokens via
  `@theme inline`, `useTheme`, `ThemeToggle`, FOUC guard, fonts, BrandMark v2, favicon);
  `AppHeader` v2 (nav links + compact/context API); shared primitives (`UserChip`, `CopyField`,
  `SplitPane`, `.skeleton`); router `meta.open` support; commits this plan folder.
- **1 — Invite links:** the full invite system — backend router/schemas/tests (create/list/
  revoke owner-side; public preview; guarded accept with expiry/max-uses/revocation),
  `member_joined(via=invite)` activity, `InviteManagerModal` + `invitesApi` + `/join/:token`
  page with guest→login→join round-trip.
- **2 — Profiles & attribution:** `PATCH /users/me` (bio/GitHub), `GET /users/{username}`
  public profile, the owner-scoped Space resolver (`GET /subjects/by-owner/{username}/{slug}`,
  200/403/404), members-summary endpoint, `uploaded_by` on documents, `owner` on subjects,
  activity recording in existing routers + the activity feed endpoint; `/u/:username` page,
  Account-page profile section, UserMenu "Your profile".
- **3 — Brand surfaces & landing:** the guest landing page (tagline, pillars, CSS product
  glimpse); auth/Library/Study/NotFound restyles on the new system; the hardcoded-color kill
  list sweep (DESIGN §12); theme-aware Google button; dual-theme QA of every existing page.
- **4 — Space page:** `/space/:owner/:subjectSlug` split-screen page — materials with uploader
  chips + preview pane, Activity and About tabs, member avatar stack, owner actions (Invite/
  Settings/Upload), lock/404/empty states; Library cards now open the Space page.
- **5 — Navigation, home & chat shell:** chat adopts the compact global header (dead-end
  fixed), materials attribution micro-chips, the authed Home dashboard (recent chats/spaces),
  Ctrl+K quick switcher, breadcrumb→Space-page links, final terminology/a11y sweep.
- **6 — Integration, QA & release:** merge verification, full suites, docker E2E of the golden
  demo path (PRODUCT §5 — including a two-account invite-link join), dual-theme visual pass,
  README + env docs, tag **v1.2.0**.

## Global rules (baked into every prompt)

- Work **autonomously to completion**; make reasonable decisions within `DECISIONS.md` and
  document them in the final report. No questions back to the user.
- Absolute Windows paths for all file operations.
- Read the companion docs your prompt lists BEFORE writing code.
- Stay strictly inside your file-ownership list; the plan depends on it.
- No Alembic migrations outside Session 0. Never push to any remote. Never commit to `main`
  (except Sessions 0 and 6).
- Every new surface satisfies `DESIGN.md` §10 contrast rules and the §13 dual-theme checklist.
- Tests where the infra supports it (`parallel-plan/TESTING.md` describes the Postgres-backed
  backend setup); `pytest`, `npm run build`, `npm run test:unit` green before reporting done.
- Commit in logical increments on your branch with descriptive messages.
