# Session 2 — Library redesign ("Knowledge Spaces")

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths; **read** `parallel-plan-v2/DECISIONS.md`
(esp. D1 terminology, D2 visibility, D8 UI) + `parallel-plan-v2/CONTRACTS.md` (C4) +
`parallel-plan/TESTING.md` first.

> **Precondition:** Session 0 merged to `main` (publishing is now open to all users; `useToast`,
> `UserAvatar`, `ConfirmModal`, `AppModal` exist). Branch from that `main`. If publishing is still
> admin-gated in `access.py`, STOP and report. **No migrations.**

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-library -b feat/library-redesign main
```
Work exclusively in the `-wt-library` worktree.

## Verified facts (trust)
- Page `frontend/src/pages/LibraryPage.vue` (443 ln): header 180-192; three sections computed at
  52-67 — `privateOwned` (owner & !global), `publicOwned` (owner & global), `community`
  (!owner). Section markup 230-294 / 296-356 / 358-438; grids `grid gap-4 sm:grid-cols-2
  lg:grid-cols-3`; skeletons 214-226; load-error card 200-212; action-error `AlertBanner` 196-197.
  `loadAll` 69-88 calls `subjectsApi.list()` + `listPublic()`; every mutation calls `refresh()`
  (103-110). Make-public/make-private buttons currently `v-if="auth.isAdmin"` (259, 326) — **remove
  that gate; publishing is open now.** No search/filter/sort. **Cards are not clickable** (no
  navigation to a space) — a key gap to fix.
- Card `frontend/src/components/home/LibrarySubjectCard.vue`: `<article>` with icon tile, a
  `badge` prop (private/public), title=`subject.name`, optional description (line-clamp-2), counts
  row (`document_count` docs / `member_count` members), and an `#actions` slot. There is also an
  **unused** `frontend/src/components/home/SubjectCard.vue` — adapt or delete it.
- Create modal `frontend/src/components/home/NewSubjectModal.vue` (name + auto-slug + description +
  admin-only global toggle at 109-130 — **open the toggle to all users** now). Reachable from
  ChatPage + ProfilePage, **not** the Library — add a "Create space" entry point on the Library.
- Backend `backend/app/api/v1/routers/subjects.py`: `list`(106), `listPublic`(161, **N+1
  member_count** at 192 — fix per C4), `create`(202), `update`(249), `delete`(300, owner/admin),
  `getBySlug`(339), subscribe/unsubscribe(356/387), members(421-506). `SubjectResponse` shape
  unchanged (`schemas/subject.py:27-36`). `SubjectBase.name/.slug` have **no length caps** (C4 adds
  them). Detail strings say "subject" (e.g. 271, 319, 375) — rename user-facing ones to "space".
- Chat route `/chat/:subjectSlug` (name `chat-subject`) pre-selects a space (`ChatPage.vue`
  matches the slug). This is the click-through target for a card.
- `stores/materials.ts` holds the chat-side subject list; the Library page uses `subjectsApi`
  directly (local refs), not a store — keep it that way (simplest) unless a store helps.

## File ownership
**Frontend:** `frontend/src/pages/LibraryPage.vue`, `frontend/src/components/home/**`
(`LibrarySubjectCard.vue`, `NewSubjectModal.vue`, the dead `SubjectCard.vue`, new filter/section
components), and the `subjectsApi`/`types` regions you need in `services.ts`/`types/index.ts`
(additive). You MAY add a `frontend/src/components/home/SpaceFilters.vue` and reuse `UserAvatar`
for a members preview if cheap.
**Backend:** `backend/app/api/v1/routers/subjects.py` (N+1 fix + user-facing detail strings),
`backend/app/schemas/subject.py` (validation caps).
**Do NOT** touch chat components, `access.py` (S0/S3 own it), documents, study, auth, or the
`materials` store internals beyond reading.

## Tasks

### 1. Redesign the Library page (Part 2 of the request)
Rebuild `LibraryPage.vue` for clear hierarchy and scannability, keeping it on the aurora theme:
- **Header**: "Your knowledge library" hero, honest subcopy (publishing is open to everyone now).
- **Search + filters + sort bar** at the top (new `SpaceFilters.vue`): a search input (matches
  name/description), filter chips/segmented control for **visibility** (All / Private / Public),
  **membership** (All / Owned / Added-from-community), a **has-documents** toggle, and a **sort**
  select (Name A–Z, Most documents, Most members, Newest). All filtering/sorting is **client-side**
  over the already-loaded `list()` + `listPublic()` data (no backend change) — dedupe items that
  appear in both responses (owned-global appears in both).
- **Layout**: keep the three logical groupings but present them cleanly (tabs OR clearly separated,
  filterable sections). Reduce the three ~70-line duplicated card blocks into ONE card usage. Cards
  become **clickable** → navigate to `/chat/:slug` (open the space) with an obvious affordance; the
  action buttons (publish/add/remove) stop propagation. Improve spacing/density so cards scan well.
- **Card**: refine `LibrarySubjectCard.vue` — clearer visibility badge, counts, a small members hint
  (optional), and a primary "Open" affordance. Terminology → "Space" (D1).
- **Create space from the Library**: add a "New space" button (open `NewSubjectModal`) and route the
  private empty-state CTA to it (today it dead-links to `/chat`).
- **Publish/unpublish for everyone** (D2): remove the `auth.isAdmin` gates (259, 326) and the
  admin-only toggle in `NewSubjectModal` — any user publishes their own space. Wrap publish and
  unpublish in a `ConfirmModal` that explains the consequence ("Publishing makes this space
  discoverable by the community; documents you mark 'Only me' stay private" — the per-doc control is
  Session 3, so phrase forward-compatibly). Use `useToast` for outcomes.
- Keep skeletons, load-error retry, and per-action error feedback; move action errors to toasts.

### 2. Terminology sweep (D1 — user-facing only)
Rename visible "Subject" → "Space" across the files you own: `LibraryPage.vue`,
`LibrarySubjectCard.vue`, `NewSubjectModal.vue`, and the **backend `HTTPException` detail strings**
in `subjects.py` that surface in the UI (e.g. "Subject not found" → "Space not found"). Do NOT
rename code identifiers, types, routes, or table names. (ProfilePage/Chat/Study strings are Session
5's — don't touch them.)

### 3. Backend correctness (CONTRACTS C4)
- Fix the `list_public_subjects` N+1 (`subjects.py:192`) using the single grouped-subquery
  `member_count` pattern from `list_subjects` (94-103). Add/adjust a test that the public list
  returns correct counts without per-row queries.
- Add validation caps to `schemas/subject.py`: `name` min1/max200 strip_whitespace, `slug` max200 +
  `^[a-z0-9-]+$`, `description` max2000. Add a schema test. Ensure existing subject tests still pass.

## Verification
`npm run build` + `npm run test:unit` green; backend `pytest` green. Add Vitest for the filter/sort
logic (pure function over a sample list: search, visibility, membership, sort). Manually (if
feasible): filters narrow the list correctly; a card click opens the space in chat; a non-admin can
publish/unpublish with the confirm + toast; over-long names are rejected with a friendly message.

## Definition of done
Library redesigned with search/filter/sort, clickable cards, create-from-library, open publishing
with consequence-confirms, terminology → "Space" in-scope, N+1 + validation fixed; builds/tests
green. Commit to `feat/library-redesign`; no merge; no push.

## Final report
Components added/changed, the dead `SubjectCard.vue` disposition, exact `services.ts`/`types` edits,
backend detail-string renames (list them — Session 5 must not re-touch), CONTRACTS deviations, and
any terminology instances you intentionally left for Session 5.
