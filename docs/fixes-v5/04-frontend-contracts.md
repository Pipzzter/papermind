# 04 — Frontend shared layer: the gear, the back button, the API surface

**Wave 0 · Agent D.** Read `00-ORCHESTRATOR.md` first. Owns contract **C5**. Fixes **#5**
outright and unblocks all four wave-1 agents.

## Why this is one agent and not four

`AppIcon.vue`, `services.ts` and `types/index.ts` are touched by every feature in this round. If
each wave-1 agent edited them, you would get four gear icons, two `documentsApi.update`
signatures, and a merge mess. You make every shared change **up front, additively**, from the
frozen contracts — you do not need any wave-0 backend code to exist first, only its agreed shape.

Your diff should be small and boring. That is the point.

## Files you own

```
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\ui\AppIcon.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\ui\BackButton.vue        (NEW)
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\ui\__tests__\BackButton.spec.ts  (NEW)
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\api\services.ts
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\types\index.ts
```

## 1. Fix the settings icon — report #5

> "on space level, there is some settings button, make it real icon of setting, that looks like a sun."

The user diagnosed this correctly. `AppIcon.vue:228-231` currently draws `settings` as a circle
plus **eight radial ticks**:
```html
<circle cx="12" cy="12" r="3" />
<path d="M12 2.5v2.2M12 19.3v2.2M4.2 7l1.9 1.1M17.9 15.9l1.9 1.1M4.2 17l1.9-1.1M17.9 8.1 19.8 7M2.5 12h2.2M19.3 12h2.2" />
```
That is a sun. Replace the `<path>` with a real **toothed gear ring** — a closed outline whose
teeth touch the centre circle's orbit, not detached spokes. Keep:
- the `<circle cx="12" cy="12" r="3" />` centre,
- the shared `<svg>` attributes it inherits (`viewBox="0 0 24 24"`, `fill="none"`,
  `stroke="currentColor"`, `stroke-width="1.75"`, round caps/joins) — do **not** add per-icon
  `stroke-width` or `fill`, every other glyph in the registry relies on the shared ones,
- the `name="settings"` key, so `SpaceHeader.vue:145-154` and every other caller keep working.

Render it mentally at 16px (`h-4 w-4`, the size `SpaceHeader` uses): 8 teeth is the most that
stays legible; 6 is safer if your outline reads as mush. Optically match its neighbours' weight —
next to `upload` and `users` in the same toolbar it must not look heavier or larger.

## 2. Add two icons

| name | for | shape |
|---|---|---|
| `door-out` | W1-F's "Leave space" button | door outline with an arrow exiting right |
| `scope` | W1-G's chat scope chip | crosshair inside a rounded frame (a "focus" mark) |

Same construction rules — outline only, `currentColor`, no fill, no per-icon stroke overrides.
Add them to the `IconName` union at `AppIcon.vue:6-61` and to the `v-if`/`v-else-if` chain in the
existing alphabetical-ish grouping. The union is **not exported** today (consumers narrow with
literal-typed maps, e.g. `SpaceTabs.vue:34`) — **export it now** as
`export type IconName = ...` so wave-1 agents can type their icon maps properly. That is a purely
additive change; leave every existing consumer's local narrowing alone.

## 3. `BackButton.vue` — the app's single back affordance

There is **no back button component anywhere** today, and **no `router.back()` / `history.back()`
call anywhere in `frontend/src`**. Every back affordance is hand-rolled markup with `arrow-left`
(`ProfileSettingsPage.vue:205`, `SpaceViewer.vue:58`, `GuideReader.vue:38`, `QuizRunner.vue:80`,
`ReviewSession.vue:137`, `DocumentViewer.vue:181`, `PdfViewerPane.vue:280`, the two auth pages).
W1-H needs one for reports #2 and #6 and must not invent it.

```ts
defineProps<{
  to?: RouteLocationRaw        // explicit destination -> renders a RouterLink
  label?: string               // default 'Back'
  fallback?: RouteLocationRaw  // default { name: 'home' }
}>()
```

Behaviour:
- `to` set → render a `<RouterLink :to>`. Deterministic, preferred, use it wherever the
  destination is known.
- `to` absent → render a `<button>` that goes back **only when the app owns the previous history
  entry**: check `window.history.state?.back != null` (vue-router populates this) and call
  `router.back()`; otherwise `router.replace(fallback)`.

That guard is the whole reason this is a component. A user who arrives at `/u/someone` from an
external link, or as their first page load, must land somewhere sensible in the app — not get
bounced out of the SPA into whatever tab they came from.

Markup: `btn-ghost`, `<AppIcon name="arrow-left" class="h-4 w-4" />` + the label. Semantic tokens
only. Give the button an `aria-label` when the label is visually hidden at small sizes.

**Do not** retrofit the existing hand-rolled back links — those files belong to other agents and
churning them is not worth the conflict. Ship the component; wave 2 can consolidate.

**Test** (`__tests__/BackButton.spec.ts`): renders a link when `to` is given; calls `router.back()`
when history has an in-app entry; calls `router.replace(fallback)` when it does not.

## 4. `services.ts` — additive API changes

Read the surrounding style first (`services.ts:387-400` for the multipart upload, `:499-508` for
chat streaming) and match it exactly, including the doc comments.

**Documents — contract C2.** W0-B is turning `PATCH /documents/{id}` into a general update.
```ts
documentsApi.update(
  documentId: number,
  patch: { folder_id?: number | null; is_global?: boolean },
): Promise<DocumentInfo>
```
Send **only the keys present in `patch`** — the backend distinguishes an absent `folder_id` ("leave
it") from an explicit `null` ("move to space root") via `model_fields_set`. Do not spread a fully
populated object with `undefined`s and rely on `JSON.stringify` dropping them; build the payload
explicitly so the intent is readable.

Keep a thin `documentsApi.move(documentId, folderId)` that delegates to `update({ folder_id })`,
so W1-F's existing call sites need no change.

**Chat — contract C4.** `chatApi.streamMessage` gains scope. Take a `ChatScope` and map it to the
right endpoint and body:

| `scope.kind` | endpoint | body |
|---|---|---|
| `subject` | `POST /chat/` | `{ message, subject_id, conversation_id?, provider? }` |
| `folder` | `POST /chat/` | `+ folder_id` |
| `document` | `POST /chat/` | `+ document_id` |
| `page` | `POST /chat/page` | `{ message, document_id, page_number, conversation_id?, provider? }` |

Prefer folding this into the existing `streamMessage` over adding a fifth exported function —
`streamPageQuestion` (`services.ts:503-508`) can stay as the thin internal path `streamMessage`
delegates to for `kind: 'page'`. Never send both `folder_id` and `document_id`; the backend 422s.

## 5. `types/index.ts` — additive types

```ts
export type ChatScopeKind = 'subject' | 'folder' | 'document' | 'page'

export interface ChatScope {
  kind: ChatScopeKind
  folder_id: number | null
  document_id: number | null
  page_number: number | null
  /** Human label for the scope chip. Server-built on conversations; client-built on a fresh pick. */
  label: string
}

/** The default, and what every conversation degrades to when its target is gone. */
export const WHOLE_SPACE_SCOPE: ChatScope = Object.freeze({
  kind: 'subject', folder_id: null, document_id: null, page_number: null, label: 'Whole space',
})
```
Also add the `scope: ChatScope` field to the existing `ConversationSummary` and conversation-detail
types (W0-C is adding it to both server responses) — make it **optional or nullable** on the TS
side so a stale server response cannot break rendering, and have W1-G fall back to
`WHOLE_SPACE_SCOPE`.

`DocumentInfo.is_global` already exists (`DocumentRow.vue:88` reads it) — verify, don't re-add.

## Constraints

- **Additive only.** Do not rename or remove an existing export, and do not change an existing
  function's behaviour. Four agents are about to build on this file; a rename costs them all.
- No new npm dependency. In particular do not add an icon library — the registry is hand-written
  inline SVG by design (`AppIcon.vue:66-364`).
- `npm run type-check` must be clean when you finish, even though nothing consumes the new types
  yet.

## Verify

```
cd C:\Users\pipoj\PycharmProjects\papermind\frontend
npm run type-check && npm run lint && npm run test:unit
```

## Report back

The gear's final path data and how it reads at 16px, the exact `BackButton` API and its history
guard, the final `documentsApi.update` / `chatApi.streamMessage` signatures, and anything a
wave-1 agent will need that you decided *not* to add (so they know to ask rather than assume).
