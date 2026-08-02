# 05 — `/library` becomes a discovery catalogue

**Wave 1 · Agent E.** Depends on wave 0. Read `00-ORCHESTRATOR.md` + `03-shared-space-ui.md`.

## Why

> "On library page, there should be repos represented as GitHub represents them, but make them
> global, and each new public space should be on top. And a search functionality of course. The
> library should be mainly for users exploring new spaces — once they add the space to their
> profile it is redundant to show it in the library, since it is already owned. It's more like a
> discovery place."

Today `LibraryPage.vue` (488 lines) merges my spaces with public ones, groups them into
"Your private / Your public / Community", filters client-side, and owns publish/unpublish/delete
management UI. All of that now belongs on Home (list) and Settings (management). The Library
becomes one thing: **a global, searchable, newest-first catalogue of public spaces I'm not in.**

## Files you own

```
frontend\src\pages\LibraryPage.vue                          (rewrite)
frontend\src\pages\__tests__\LibraryPage.spec.ts            (new)
frontend\src\components\home\librarySpaces.ts               (DELETE)
frontend\src\components\home\SpaceFilters.vue               (DELETE)
frontend\src\components\home\LibrarySubjectCard.vue         (see §4)
frontend\src\components\home\__tests__\librarySpaces.spec.ts    (DELETE)
frontend\src\components\home\__tests__\SpaceFilters.spec.ts     (DELETE)
```
(all under `C:\Users\pipoj\PycharmProjects\papermind\`)

`components/home/NewSubjectModal.vue` is shared — leave it exactly as is.

## 1. The page

```
Discover spaces
Public spaces shared by the PaperMind community.

[ search  ...................... ]   [ Sort: Newest ▾ ]        (SpaceFilterBar mode="discover")

┌─────────────────────────────────────────────────────────────┐
│ @ada / linear-algebra                        [Public]        │
│ Lecture notes and problem sets for MATH 221                  │
│ ▣ 24 materials  · 12 members ·  created 2 days ago    [Join] │
└─────────────────────────────────────────────────────────────┘
... 30 rows ...
                     [ Load more ]   showing 30 of 214
```

- `subjectsApi.listPublic({ q, sort, limit: 30, offset, exclude_mine: true })`
- **Newest first by default** — `sort=newest` maps to `created_at DESC`, which is literally
  "each new public space on top". Sort options: Newest · Most active · Most members · Most
  materials · Name.
- Search is **server-side** (the bar debounces 250ms). Changing `q` or `sort` resets `offset` to 0.
- Pagination is "Load more", appending to the list; disable while loading; show
  `showing {list.length} of {total}` and hide the button when `!has_more`.
- Rows are `SpaceRow variant="discover"` — the GitHub-repo look (`@owner / name`, description,
  stat line, badges) is already built into that component.

## 2. Join / leave

`Join` on a row → `subjectsApi.subscribe(space.id)`.

On success the space is no longer discoverable (`exclude_mine=true`), so **remove the row with a
brief confirmation**: toast `Joined "{name}" — it's on your home page now.` with an Undo action
that calls `unsubscribe` and restores the row. Set `busy` on the row while in flight. Decrement
`total`. Do not silently re-fetch the whole page — that makes the list jump.

Handle the failure modes the API actually returns: 400 "not global" / "owner cannot subscribe"
→ toast the detail and drop the row (it shouldn't have been listed).

## 3. Empty / edge states

- No results for a query → "No public spaces match "{q}"" + Clear search
- No public spaces at all and none of my own → invite to create one (`NewSubjectModal`)
- **All public spaces already joined** → a friendly "You're in every public space — nice." with a
  link Home. This is the state `exclude_mine` creates and it must not look like an error.
- Loading first page → 5 skeleton rows. Loading more → spinner on the button only.
- Guest access: `/library` is auth-gated by the router, so no guest state is needed.

## 4. `LibrarySubjectCard.vue`

It is still imported by `UserProfilePage.vue` (public profile → that user's public spaces) and
possibly by agent D's home page (it should use `SpaceRow` instead). **Keep the file**, but:
- verify it still type-checks against the extended `Subject`
- if after your rewrite the only remaining consumer is `UserProfilePage.vue`, move it to
  `frontend\src\components\profile\PublicSpaceCard.vue` and update that one import.
  `UserProfilePage.vue` is otherwise not yours — touch only the import line.

## 5. Tests

`pages/__tests__/LibraryPage.spec.ts` with a stubbed `subjectsApi.listPublic`:
- renders rows from the first page, newest-first param sent by default
- typing in search re-queries with `q` and `offset: 0`
- "Load more" sends the next `offset` and appends
- Join removes the row and decrements the count
- the all-joined empty state renders when the API returns `{subjects: [], total: 0}`

## Report back

Net line delta, the query params sent for each control, and the list of files deleted.
