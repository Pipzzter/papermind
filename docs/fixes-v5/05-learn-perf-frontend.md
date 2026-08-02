# 05 — Learn is slow: the frontend half

**Wave 1 · Agent E.** Read `00-ORCHESTRATOR.md` first. Frontend half of **#1**.
W0-A fixed the queries; you fix the *perceived* wait, which is the part the user actually
described.

## Why

> "on learn, when i click on guides or quizzes or flashcards they take forever to load."

Three compounding frontend problems:

1. **Nothing starts until the click.** `SpaceTabs.vue:42-48` keeps `learnMounted = false` until
   `modelValue === 'learn'`, so every request begins the instant the tab is clicked. The user
   stares at Overview for ten seconds and then pays the full round-trip.
2. **All three panes wait for the slowest one.** `stores/study.ts:77-81` fires the three list
   calls in parallel (good) but only flips `loaded`/`loading` after **all three** settle
   (`stores/study.ts:93-94`). `LearnTab.vue:122-129` then renders one full-pane skeleton
   `v-if="loading"` with all three panes behind a `<template v-else>`. So **Guides — the default
   pane and the cheapest query — is held hostage by Decks**, which was the slowest by far.
   Perceived latency is the max of three, when it could be the min.
3. **Unconditional refetch.** `LearnTab.vue:61-68` calls `study.loadAll(id)` from a
   `watch(..., { immediate: true })` with no freshness guard. Harmless on repeat visits (the
   `!loaded` check at `LearnTab.vue:53` keeps the cache visible — effectively
   stale-while-revalidate), but it is wasted bandwidth on every navigation.

Separately, the **Generate** button feels slow for its own reason: `ScopePicker.vue:44-74`
re-fetches folders *and* documents on every modal open, with no cache, ignoring the already
populated `materials` store.

## Files you own

```
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\stores\study.ts
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\space\LearnTab.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\space\SpaceTabs.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\study\**              (all of it)
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\stores\__tests__\study*.spec.ts
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\space\__tests__\LearnTab.spec.ts
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\study\__tests__\**
```
**`SpacePage.vue` is W1-F's** — you cannot add a prefetch call there. §3 works around that
deliberately. `stores/materials.ts` is shared and nobody in wave 1 writes it; you may **read** from
it (§4) but do not modify it.

## 1. Per-list loading state in `stores/study.ts`

Replace the single `loading`/`loaded` pair with per-list flags so each pane commits the moment its
own request lands.

```ts
// per subject entry
guidesLoading / quizzesLoading / decksLoading : boolean
guidesLoaded  / quizzesLoaded  / decksLoaded  : boolean
fetchedAt: number | null
```
In `loadAll`, attach a `.then()` to each of the three promises that writes **that list** into the
store and clears **that flag** — do not `await Promise.allSettled` and then commit. Errors stay
per-list too: a failed Decks request must not blank Guides. Keep the existing per-subject `Map`
keying (`stores/study.ts:54`) and the existing generation-polling behaviour untouched.

Keep a derived `loading` getter (any of the three in flight) if something outside `LearnTab` reads
it — grep before you delete it.

Add a freshness guard: if `fetchedAt` is within **30s**, `loadAll` returns immediately. Give it an
explicit `loadAll(subjectId, { force = false })` escape hatch, and use `force: true` after a
generation completes so a newly generated artifact appears without a stale-window delay.

**If W0-A shipped `GET /study/overview`** (one request, one auth check, all three lists —
contract C6), prefer it in `loadAll`: one round trip beats three. **Degrade gracefully** — on a
404/405 from `/overview`, fall back to the three individual calls and remember that for the
session. Do not hard-depend on it; W0-A may have dropped it.

## 2. Per-pane skeletons in `LearnTab.vue`

Delete the global `v-if="loading"` gate at `LearnTab.vue:122-129`. Render the sub-tab strip
**immediately** — it is static, and seeing the tabs is most of what makes an app feel responsive —
and give each of Guides / Quizzes / Flashcards its own skeleton driven by its own flag.

Rules:
- Show a skeleton only when that list is **loading AND not yet loaded**. On a revisit the cached
  list renders instantly while a background revalidate runs (the current behaviour at
  `LearnTab.vue:53` — keep it).
- Skeletons must have **real dimensions**. A zero-height skeleton is worse than none; see the
  identical bug W1-F is fixing in the PDF pane. Match the height of a real row.
- Per-list error state: an inline `AlertBanner` with a Retry inside that pane, not a page-level
  error.
- Keep the `auth.hasAnyAiKey` gate and its "Add an AI API key" banner exactly as they are.

## 3. Prefetch without touching `SpacePage.vue`

The natural place is `SpacePage.resolve()`, but that file belongs to W1-F. Do it in
`SpaceTabs.vue` instead, which already holds `subjectId` (it passes it to `LearnTab`):

- On `mouseenter` **and** `focus` of the Learn tab button, call `study.loadAll(subjectId)`. The
  store's 30s guard makes repeat hovers free. This alone usually hides the entire wait — the user
  moves the mouse to the tab before clicking.
- Additionally, kick off one idle prefetch shortly after the Space page settles: in `SpaceTabs`,
  when `subjectId` first becomes available and the active tab is *not* `learn`, schedule
  `study.loadAll(subjectId)` on `requestIdleCallback` (with a `setTimeout(..., 1500)` fallback —
  Safari has no `requestIdleCallback`). Cancel it if the component unmounts or `subjectId` changes.

Keep the existing `learnMounted` latch (`SpaceTabs.vue:42-48`) so the *component* still mounts
lazily — you are prefetching **data**, not mounting UI. And keep the `v-show`-based keep-alive so
switching Space tabs does not remount Learn.

## 4. Make `ScopePicker` stop refetching

`ScopePicker.vue:44-74` fetches folders and documents on every `GenerateModal` open
(`GenerateModal.vue:86` is `v-if="open"`, so it remounts each time). The `materials` store already
holds both for the current subject.

Read from `materials` first for the same `subjectId`, and fetch only when it is empty. Do not add
a second cache and do not write to the materials store — read-only.

While you are here, note for your report: W1-F is making the Space page's document selection the
natural entry point for study. If `ScopePicker` can accept an optional initial scope prop without
touching any file you do not own, add it; if it needs a change in `SpacePage.vue` or `LearnTab`'s
parent wiring beyond your files, just report the hook you exposed.

## 5. Tests

`frontend/src/components/space/__tests__/LearnTab.spec.ts` exists; the study components have very
little coverage.

- **The headline regression test:** with Guides resolving fast and Decks hanging, the Guides list
  renders while the Decks pane still shows its skeleton. This is the fix; assert it directly.
- A failing Decks request shows an error only in the Decks pane; Guides and Quizzes still render.
- `loadAll` within the freshness window makes **no** network call; `{ force: true }` does.
- Hovering the Learn tab triggers `loadAll` before any click.
- If you implemented the `/overview` path: a 404 from `/overview` falls back to the three
  individual calls and still populates all three lists.
- `ScopePicker` with a populated `materials` store issues no folder/document request.

Mock at the `services.ts` boundary, matching how `stores/__tests__/chat.spec.ts` and the existing
study specs already do it. Do not introduce a new mocking approach.

## Explicitly NOT your job

- `SpacePage.vue`, `SpaceHeader.vue`, `MaterialsTab.vue`, `DocumentRow.vue` — all W1-F's.
- `stores/materials.ts` — read only.
- Any backend file.
- Redesigning the Learn tab's visual layout. This is a latency fix; the only visual changes are
  skeletons and error placement.

## Verify

```
cd C:\Users\pipoj\PycharmProjects\papermind\frontend
npm run type-check && npm run lint && npm run test:unit
```

## Report back

The final store shape, whether `/overview` was available and used, where prefetch is triggered
from and why (given you could not touch `SpacePage.vue`), and any hook you exposed for W1-F.
