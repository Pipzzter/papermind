# 06 — Space page becomes the workbench (materials + Learn)

**Wave 1 · Agent F.** Depends on wave 0. Read `00-ORCHESTRATOR.md` first.
This is the largest task in the refactor.

## Why

> "On click of the space, I would need all the materials of the same space on the left or right,
> and on the same page I need to have the learn functionalities. So learn is on level of repository."

Today Learn is a separate top-level page (`/study/:owner?/:slug?`, 240 lines) with its **own space
picker** — you pick a space in the nav, then pick it again in Study. That's the "makes no sense"
part. Study artifacts are already scoped per subject server-side (`?subject_id=`), so moving the
UI inside the space is a pure frontend move with no API change.

## Files you own

```
frontend\src\pages\SpacePage.vue                     (rewrite)
frontend\src\pages\StudyPage.vue                     (DELETE)
frontend\src\pages\__tests__\SpacePage.spec.ts       (rewrite)
frontend\src\components\space\*                      (all of it)
frontend\src\components\study\*                      (all of it)
frontend\src\components\space\__tests__\*
frontend\src\components\study\__tests__\*            (new — study has zero tests today)
```
(all under `C:\Users\pipoj\PycharmProjects\papermind\`)

`stores/study.ts` and `stores/materials.ts` are shared but nobody else in wave 1 edits them —
you may edit them if needed; say so in your report.

## 1. Layout

`meta.shell === 'full'` (agent B set this), so the page owns a
`h-[calc(100dvh-var(--app-header-h))]` box and must manage its own scrolling. Never let the
outer document scroll on this page.

```
┌ SpaceHeader ────────────────────────────────────────────────────────────┐
│ ◧ Linear Algebra  @ada  [Public][Owner]   ●●●+9    [Chat] [Upload] [⚙]  │
├──────────────────┬──────────────────────────────────────────────────────┤
│ MATERIALS        │  [ Overview | Learn | Activity | About ]             │
│ [search]  [+]    │                                                      │
│                  │  ← tab content, or the document viewer when a        │
│ ▾ Lectures       │    material is selected                              │
│   week1.pdf      │                                                      │
│   week2.pdf      │                                                      │
│ ▾ Problem sets   │                                                      │
│   ps1.pdf        │                                                      │
└──────────────────┴──────────────────────────────────────────────────────┘
```

- Keep `SplitPane` with the existing `papermind_space_split` key; **left is materials, always**
  (raise the default to 32%, min 22, max 50 — the right pane now holds Learn and needs the room).
- Below 900px (`matchMedia` — the page already does this) collapse to a single column with a
  segmented `Materials / Workspace` switch at the top. Selecting a material switches to Workspace.
- The right pane is a tab host. **`?tab=` is the source of truth**, synced with `router.replace`,
  so `/space/a/b?tab=learn` deep-links (agent B's `/study/...` redirect lands exactly here).
  Valid: `overview` (default) · `learn` · `activity` · `about`. Selecting a material shows the
  viewer *over* the tab content with a back affordance; it does not change `?tab=`.

## 2. Header

Fold today's `SpaceHeader.vue` into the new shape: name, `@owner`, `SpaceBadges` (wave 0 shipped
it), a `MemberStack` (from `space.members`), and actions **Chat** → `/chat/{owner}/{slug}`,
**Upload** (existing `UploadModal`), **Settings** (existing `SubjectSettingsModal`), **Invite**
(existing `InviteManagerModal`) — the last two owner-only. **Delete the "Study" button** — Learn
is a tab now.

Call `setCrumbs([{ label: space.name }])` (ORCHESTRATOR C2) so the global header shows where you
are. Clear happens automatically on navigation.

Keep the existing 403 → `SpaceLockCard` / 404 → `not-found` resolution behaviour and the
`document.title` override.

## 3. Materials pane

Reuse `components/space/SpaceTreeNode.vue` + `MaterialsTab.vue` + `DocumentRow.vue` as the base.
Additions:
- a client-side filter input at the top (filename contains) — no API for this, filter the loaded tree
- keep the ingestion status chips and the existing polling via `materials.ensurePolling`
- keep upload/move/delete/reingest actions and their modals
- selecting a material sets `selectedDocumentId`; the right pane renders it

## 4. The **Learn** tab — the core of this task

Port `StudyPage.vue`'s content into `components/space/LearnTab.vue`, minus the space picker:

- sub-tabs **Guides · Quizzes · Flashcards** (local ref, `<KeepAlive>`), reusing
  `GuidesTab.vue` / `QuizzesTab.vue` / `FlashcardsTab.vue` unchanged in behaviour
- `subjectId` comes from the resolved space — never from a picker
- keep `stores/study.ts` as-is (already keyed by subject id) including generation polling
- keep the `auth.hasAnyAiKey` gate, but the "Add an AI API key" banner now links
  `{ name: 'settings' }` (not `/profile`)
- `ScopePicker.vue`: drop its "which space" concern; it keeps **Whole space / folder / document**.
  Better: when a material is selected in the left pane, default the scope to that document — that
  is the "study this doc" entry point the app never had.
- `GenerateModal`, `QuizRunner`, `ReviewSession`, `GuideReader` all keep working. `QuizRunner` and
  `ReviewSession` are immersive — render them full-height inside the right pane, not in a modal.

Delete `StudyPage.vue` only after the tab renders. Grep for `name: 'study'` / `to="/study"` and
fix any stragglers you own (agent B already handled the router and header nav).

## 5. Overview / Activity / About tabs

- **Overview** (new default): description, a few stat tiles (materials, members, guides/quizzes/decks
  counts if already loaded — do not fetch extra for this), the member list, and 3–5 recent activity
  entries with a "See all" that switches to the Activity tab. Keep it cheap: no new endpoints.
- **Activity**: existing `ActivityTab.vue`, unchanged (owner/member only — it 403s for public
  browsers; render a muted explanatory state rather than an error toast).
- **About**: existing `AboutTab.vue`.

## 6. Tests

- `SpacePage.spec.ts`: resolves a space, `?tab=learn` opens Learn directly, selecting a material
  shows the viewer, 403 renders the lock card.
- New `components/study/__tests__/`: at minimum `LearnTab` renders the three sub-tabs and gates on
  the missing-AI-key state. The study components have no tests at all today; add what's cheap,
  don't chase coverage.

## Report back

The tab model, what moved from `StudyPage`, anything in `stores/study.ts` you changed, and any
study component whose behaviour you had to alter (as opposed to relocate).
