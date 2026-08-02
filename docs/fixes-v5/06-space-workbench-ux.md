# 06 — The Space workbench: one click, no crumb, real gear, leave/delete, honest upload

**Wave 1 · Agent F.** Read `00-ORCHESTRATOR.md` first. This is the biggest task in the round.
Fixes **#3**, **#4**, **#7 (UI)**, **#9 (UI)**, and consumes W0-D's gear for **#5**.

## Files you own

```
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\pages\SpacePage.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\space\SpaceHeader.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\space\DocumentRow.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\space\MaterialsTab.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\space\SpaceTreeNode.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\space\SpaceViewer.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\chat\UploadModal.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\chat\DocumentViewer.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\chat\PdfViewerPane.vue
C:\Users\pipoj\PycharmProjects\papermind\backend\app\services\ingestion\pdf_renderer.py
+ the __tests__ for each of the above
```
**Not yours:** `LearnTab.vue` and `SpaceTabs.vue` (W1-E), `AppIcon.vue` and `services.ts` (W0-D),
`components/space/{Overview,Activity,About}Tab.vue` (nobody — leave them alone),
`backend/app/api/v1/routers/documents.py` (W0-B — §5 tells you how to hand off).

---

## 1. Report #3 — "documents need a double click"

> "when i click on each document on the space level, i want it to instantly open a document.
> right now i have to double click or something."

There is **no `@dblclick` anywhere in the space UI**. `DocumentRow.vue:49-52` is a plain single
click. Four separate things make it *feel* like two clicks. Fix all four.

### (a) Only the top half of the row is clickable — the root cause

`DocumentRow.vue:63-94` — the `<button>` wraps **line 1 only** (icon + filename, `pt-2`, ~26px).
`DocumentRow.vue:97-111` — line 2 (uploader chip, date, "N pages", status chip, `pb-2 pt-1`,
~26px) is inert markup, and the outer `<div>` at `:56-60` has **no click handler at all**.

On a ~54px row, roughly half the surface plus the gutters is dead. Users aim at the middle of a
row, hit nothing, then click again higher and it works.

Worse: that dead half contains a `UserChip` that is a **`RouterLink` to `/u/:username`**
(`DocumentRow.vue:98`, `UserChip.vue:73-81`). Clicking there navigates you off the Space page
entirely — the click did something, just something wrong.

**Fix:** make the whole row the click target. Move `@click="onSelect"` to the `:56` wrapper with
proper semantics — either restructure so a single `<button>` contains both lines, or keep the
wrapper a `<div>` with `role="button"`, `tabindex="0"`, and a `keydown.enter`/`keydown.space`
handler. Prefer the real `<button>` if you can get the layout right; it is free accessibility.

Then eliminate the nested-interactive trap: render the attribution chip as
`<UserChip :link="false">` — the prop already exists (`UserChip.vue:52`). A link inside a button
is invalid HTML and unpredictable across browsers.

The Move / Delete buttons (`DocumentRow.vue:114-137`) already use `@click.stop` — keep that, and
verify the stop still works once the parent is the handler.

### (b) Folders collapse on every space→space navigation

`MaterialsTab.vue:72-83`:
```ts
const expanded = reactive(new Set<number>())
let didInitExpand = false
watch(() => props.folders, (folders) => {
  if (!didInitExpand && folders.length > 0) { folders.forEach(f => expanded.add(f.id)); didInitExpand = true }
}, { immediate: true })
```
`didInitExpand` is an instance latch that is **never reset**, and `MaterialsTab` is **not keyed**
(`SpacePage.vue:409`, `:452`). `SpacePage` deliberately re-resolves in place rather than
remounting (`SpacePage.vue:183`). So: open space A → folders auto-expand → navigate to space B →
**every folder in B is collapsed**, and `expanded` still holds A's ids (which can spuriously open
an unrelated folder when ids collide). Now the user genuinely needs two clicks: folder, then doc.

**Fix:** pass `subjectId` into `MaterialsTab` and, on change, `expanded.clear()` and reset the
latch. Add `:key="subject.id"` on the `MaterialsTab` usages as a belt-and-braces remount. Do both;
they guard different failure modes.

### (c) The viewer skeleton collapses to 0×0, so the pane looks blank

`PdfViewerPane.vue:509-513`:
```html
<div v-else-if="pageImageLoading && !pageImageObjectUrl"
     class="aspect-[1/1.414] h-full max-h-full w-auto max-w-full animate-pulse …" data-testid="pdf-skeleton" />
```
The parent (`:495`) is `flex min-h-full w-fit min-w-full items-center justify-center`. It has
`min-h-full`, **not** `height`, so the child's `h-full` resolves to `auto`; as a flex item with
`w-auto` and no content its base width is 0, and `aspect-ratio` then yields height 0. **The
skeleton is invisible and the pane just looks empty** for the whole load. Identical bug at
`DocumentViewer.vue:321-324` for the image placeholder.

**Fix:** give the skeleton real dimensions — set an explicit height on the `:495` wrapper instead
of `min-h-full`, or size the skeleton directly (e.g. `h-[min(100%,80vh)] w-[min(100%,56rem)]`
preserving the A4 ratio). Verify it is actually visible by asserting a non-zero box in the test,
not by eyeballing the class list.

### (d) `:disabled` on non-completed documents gives zero feedback

`DocumentRow.vue:65-66`: `:disabled="doc.status !== 'completed'"` with `disabled:cursor-default`,
plus the guard at `:50`. Ingestion is fully async and the store polls every 2000ms
(`stores/materials.ts:25`), so a freshly uploaded document is un-openable for the whole ingestion
window and a `failed` one is un-openable forever. A `title` on a `disabled` button is not reliably
surfaced by browsers, and the cursor gives no signal. Click → nothing → click again.

**Fix:** drop `disabled`. Keep the button enabled with `aria-disabled="true"` and
`cursor-not-allowed`, and on click give real feedback: a toast or inline hint for
pending/processing ("Still processing — you can open it when ingestion finishes"), and for
`failed` route the click straight to the existing Retry action rather than doing nothing.

---

## 2. Report #4 — remove the space name from the navbar

> "when i am inside of a space, there is the name of the space in the navbar. remove it."

`SpacePage.vue:178-180`:
```ts
watchEffect(() => { if (subject.value) setCrumbs([{ label: subject.value.name, icon: 'book' }]) })
```
Delete this `watchEffect` and the now-unused `setCrumbs` import. The name is already an `<h1>` in
`SpaceHeader.vue:72-74` — this was pure duplication.

Nothing else needs doing: `router.afterEach` clears crumbs on every navigation
(`router/index.ts:212-216`), so the header simply renders no crumb nav (`AppHeader.vue:78`
is `v-if="crumbs.length"`). **Leave `ChatPage.vue`'s crumbs alone** — the user did not complain
about chat, and that file is W1-G's.

Keep the `document.title` override at `SpacePage.vue:172-177`. That is the browser tab, not the
navbar, and it is useful.

---

## 3. Report #5 — use the real gear

`SpaceHeader.vue:145-154` already renders `<AppIcon name="settings" />`. W0-D replaced the glyph
behind that name (it was a sun: a circle plus eight radial ticks). **You do not change this
markup** — just confirm at review time that the button now shows a gear. If W0-D's icon reads
badly at `h-4 w-4` next to `upload` and `users`, say so in your report rather than editing
`AppIcon.vue`.

---

## 4. Report #7 — leave and delete, from inside the space

> "when i join a space, i want to have option to leave the space as well, or delete it if i am the
> owner you know? make this possible."

Both endpoints exist (contract C3). Today the Space page can only *subscribe*
(`SpacePage.vue:285-299`, `SpaceHeader.vue:105-118`); **leaving is only possible from Discover**
(`LibraryPage.vue:245`), and delete is buried in a modal's danger zone. Surface both where the
user is.

`SpacePage.vue` already computes the roles you need at `:126-129`.

**In `SpaceHeader.vue`,** the trailing action cluster becomes role-dependent:

| role | actions |
|---|---|
| **owner** | Chat · Upload · Invite · **⚙ Settings** (delete stays in its danger zone) |
| **member** (not owner) | Chat · Upload · **Leave space** |
| **public browser** (not a member) | Chat · **Add to library** (existing subscribe, unchanged) |

Render **Leave space** as an icon+label `btn-ghost` using W0-D's new `door-out` icon. Do not hide
it behind an overflow menu — the user asked for it because they could not find it.

**In `SpacePage.vue`,** add `onLeaveSpace` next to the existing `onSubscribe`:
- confirm first with the existing `ConfirmModal` (the delete-space flow at `SpacePage.vue:533-544`
  is your template). Title "Leave this space?". No type-to-confirm phrase — leaving is reversible
  for a public space.
- The body **must state what happens to their data**, because nothing cleans it up:
  "Your uploaded materials, conversations and study sets stay in this space and remain visible to
  the owner. You can rejoin a public space at any time." For a **private** space add: "This space
  is private — you will need a new invite to come back." Read `subject.is_global` to pick.
- `await subjectsApi.unsubscribe(subject.id)` → toast → `router.push('/')`. Do not try to keep the
  user on a page they may no longer be able to see.
- Errors: a 400 means the caller is the owner (contract C3) — surface the server message rather
  than a generic failure.

**Delete** already works (`SpacePage.vue:302-329` + `SubjectSettingsModal.vue:120-142`). Keep the
type-to-confirm phrase — deleting a space cascades documents, chunks, conversations, folders,
invites, activity and every study artifact, and it is irreversible. Two improvements worth making:
say so explicitly in the confirm body, and make sure the owner can reach it — the ⚙ Settings
button is owner-only (`SpaceHeader.vue:145`), so it already is.

---

## 5. Report #9 — upload copy that tells the truth

> "it asks me if it should be private or public. but it makes no difference if the repo is public."

The flag is real but the label lies. `is_global` only hides a document from a **non-member
browsing a public space**; every member sees everything regardless (`access.py:90-126`). So
"Only me" (`UploadModal.vue:293-302`) is false, and that is the actual defect.

**Use contract C2's frozen wording — do not invent your own:**

| `is_global` | label | help text | icon |
|---|---|---|---|
| `false` | **Members only** | "Everyone who joins this space can see it." | `users` |
| `true` | **Visible to visitors** | "Anyone browsing this public space can see it, without joining." | `globe` |

In `UploadModal.vue:284-323`:
- Keep the `v-if="subjectIsGlobal"` gate — the control is correctly hidden in a private space.
- Replace both radio labels, help text and the `lock` icon per the table. The word "private" must
  not appear next to a document again.
- Improve the private-space note at `:316-323` to match: "This space is private, so materials are
  visible to its members only."
- Keep `data-testid="visibility-control"` and `data-testid="private-note"` — tests use them.
- The payload is unchanged (`is_global` boolean, `UploadModal.vue:147`, `services.ts:387-400`).

**Make it changeable after upload.** W0-B turned `PATCH /documents/{id}` into a general update and
W0-D exposed `documentsApi.update(id, { is_global })` (contracts C2/C5). Add a visibility toggle to
the document row's action cluster (`DocumentRow.vue:114-137`), visible only when the space is
public and the caller is the document owner or the space owner — those are exactly the actors the
backend allows, so anything else renders a 403. The `globe` badge already shown at
`DocumentRow.vue:88` is the natural affordance; make it an actual toggle with a tooltip carrying
the C2 help text. Use `@click.stop` so it never triggers row selection.

---

## 6. While you are in the viewer: the 1-3s blank pane

Contributing factor (c) above hides the wait, but the wait is real. `GET /documents/{id}/pages/{n}/image`
(`documents.py:632-669`) has **no `Cache-Control` and no `ETag`**, and `render_page_to_bytes`
(`pdf_renderer.py:28-51`) does `fitz.open()` + `get_pixmap()` + `tobytes("png")` at **200 DPI**
(~1654×2339, multi-MB) **synchronously inside an `async def` route** — blocking the event loop, so
it also stalls the concurrent materials polling.

**You own `pdf_renderer.py`.** Make the render offloadable: expose the blocking work so the route
can `await run_in_threadpool(...)`, or do the offload inside the renderer itself if its API allows
without changing the signature. **You do not own `documents.py`** (W0-B) — if the route needs the
`await`/caching-header change, put the exact diff in your report for wave 2 and do not edit it.

Also delete the dead dependency: `pdfjs-dist` is in `frontend/package.json:27` but **never imported
anywhere in `frontend/src`** (only a test comment at `SpacePage.spec.ts:62`). PDFs are rendered
server-side to PNG. Removing it is a real win and touches no logic — but `package.json` is not in
your file list, so **report it, do not remove it**.

---

## 7. Tests

- `DocumentRow.spec.ts`: clicking **line 2** (the metadata line) emits `select` — the direct
  regression test for #3(a); the uploader chip is not a link; a `pending` doc click does not emit
  `select` but does surface feedback; a `failed` doc click triggers `reingest`.
- `MaterialsTab.spec.ts`: changing `subjectId` clears `expanded` and re-auto-expands the new
  space's folders — the regression test for #3(b).
- `SpacePage.spec.ts`: publishes **no** crumbs (#4); a member sees Leave and not Settings; an owner
  sees Settings and not Leave; confirming Leave calls `unsubscribe` then routes to `/`; the confirm
  body mentions data staying behind; the private-space variant mentions needing a new invite.
- `SpaceHeader.spec.ts`: the three role variants render the right action sets.
- `UploadModal.spec.ts`: the existing spec asserts the old copy — update it to C2's wording; the
  control is still hidden in a private space.
- `PdfViewerPane.spec.ts`: the skeleton has non-zero computed dimensions (#3c). Assert the box, not
  the class string.

## Verify

```
cd C:\Users\pipoj\PycharmProjects\papermind\frontend
npm run type-check && npm run lint && npm run test:unit
cd C:\Users\pipoj\PycharmProjects\papermind\backend && python -m pytest -q
```
(the backend run is because you touched `pdf_renderer.py`)

## Report back

The final row-click structure and how you kept Move/Delete from firing it, how you reset the
folder-expansion latch, the skeleton dimensions you settled on, the three role-dependent action
sets, the exact upload copy shipped, and the two hand-off diffs (`documents.py` caching/threadpool,
`package.json` `pdfjs-dist` removal).
