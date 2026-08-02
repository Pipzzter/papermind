# 07 — Chat: adopt the shared shell, and a real PDF viewer

**Wave 1 · Agent G.** Depends on wave 0 (B in particular). Read `00-ORCHESTRATOR.md`.

## Why

Two asks:

> "I need to make the same consistent styling with the chat page honestly. Right now the navbar changes."

Chat mounts its **own** `<AppHeader compact>`; every other page gets the tall one from the layout.
Agent B made the layout render one header everywhere — your job is to *stop* chat from mounting a
second one and to feed its breadcrumb through `useHeaderContext` instead.

> "In the chat the PDF default opening window should be bigger in order to represent a full A4 page
> correctly on screen, and the user should be able to zoom in on the page."

The right pane defaults to **38%** of the window and the page image is capped at
`max-w-3xl` (768px). On a 1440px screen that's a ~520px-wide A4 page — unreadable — and there is
**no zoom control of any kind**.

## Files you own

```
frontend\src\pages\ChatPage.vue                              (edit)
frontend\src\pages\__tests__\ChatPage.header.spec.ts         (rewrite)
frontend\src\components\chat\PdfViewerPane.vue               (rewrite)
frontend\src\components\chat\DocumentViewer.vue              (edit)
frontend\src\components\chat\MaterialsPanel.vue              (edit)
frontend\src\components\chat\__tests__\PdfViewerPane.spec.ts (new)
```
(all under `C:\Users\pipoj\PycharmProjects\papermind\`)

`components/chat/ConversationSidebar.vue`, `ChatPanel.vue`, `SubjectTree.vue`,
`MaterialTree.vue` and `stores/chat.ts` should not need changes. If one does, keep it minimal
and report it.

## 1. Shell alignment

- Delete the `<AppHeader compact>` instance from `ChatPage.vue` and its import. The layout renders
  the header now (`meta.shell === 'full'`).
- Replace the inline breadcrumb chip with `setCrumbs()` (ORCHESTRATOR C2):
  `[{ label: space.name, to: { name:'space', params:{owner, subjectSlug} } }]`, plus a second crumb
  for the selected folder/document when there is one. Watch it so it tracks selection.
- The page body becomes the full `h-[calc(100dvh-var(--app-header-h))]` box the layout hands it —
  drop the page's own `h-screen` and the header row from its flex column.
- Keep the "Space not found" banner, but render it inside the body.
- The `MaterialsPanel` header currently carries a breadcrumb + a space `<select>`. The breadcrumb is
  now in the app header — remove it from the panel and keep the space switcher and "Add material".

## 2. Pane sizing — a full A4 page by default

In `ChatPage.vue`:
- `MIN_PANEL` 20 → **25**, `MAX_PANEL` 60 → **78**, default 38 → **46**
- fix the divider's `aria-valuemin`/`aria-valuemax`, which are hardcoded `40`/`80` and have never
  matched the real clamp — set them from `MIN_PANEL`/`MAX_PANEL`
- **when a document is opened and the user has never resized the pane**, widen to 55% so the first
  PDF a user opens fills properly. Track "user has resized" via the presence of the
  `papermind_chat_panel_width` key, so we only auto-size for people who've never expressed a
  preference. Never override a stored width.
- add a **maximize** toggle in the viewer toolbar that expands the pane to `MAX_PANEL` and back
  (store the previous width; icon `expand`/`collapse`)

Sanity check the arithmetic: at 46% of a 1512px viewport the pane is ~695px; minus padding, an A4
page at 1:√2 renders ~660×933 — a genuinely full page. At `MAX_PANEL` it's ~1180px wide.

## 3. `PdfViewerPane.vue` — zoom

Current render is `<img class="mx-auto w-full max-w-3xl">`. Replace with a real zoom model.

**State**
```ts
type ZoomMode = { kind: 'fit-width' } | { kind: 'fit-page' } | { kind: 'scale'; value: number }
```
- default **`fit-page`** — the ask is "represent a full A4 page correctly on screen", which means
  the whole page visible, not the top third of it
- `scale` clamped **0.25 – 5**, steps `[.5, .75, 1, 1.25, 1.5, 2, 3, 4, 5]`
- persist the mode to `localStorage['papermind_pdf_zoom']` and restore it
- **remove the `max-w-3xl` cap** — that cap is the actual bug

**Sizing.** Measure the scroll container with a `ResizeObserver` and the natural image size from
the loaded `<img>` (`naturalWidth`/`naturalHeight` — the backend renders at 200 DPI, so A4 arrives
as ~1654×2339 and there is plenty of resolution to zoom into).
- `fit-width` → image width = container width − gutters
- `fit-page` → image width = `min(containerW - gutters, (containerH - gutters) * naturalW/naturalH)`
- `scale` → width = `naturalWidth * value / 2` (200 DPI ⇒ /2 makes `1.0` ≈ 100 CSS-px-per-inch·
  actual-size; verify against a real A4 and adjust the divisor so `100%` looks like a page, not a poster)
Recompute on resize, page change, and pane drag.

**Controls** (toolbar, right side): `−` · a percentage button that opens a menu
(Fit page / Fit width / 50 / 75 / 100 / 150 / 200 / 400%) · `+` · maximize.
**Interactions**:
- `Ctrl`/`Cmd` + wheel zooms around the cursor and `preventDefault()`s the browser zoom
- `+` / `-` / `0` (reset to fit-page) keys when the pane has focus
- double-click toggles fit-page ⇄ 200%
- when zoomed beyond the container, the pane scrolls both axes; drag-to-pan with `cursor-grab`
- pinch-zoom on touch is a bonus, not required

**Quality.** At `scale > 1.5`, re-request the page image at a higher DPI:
`documentsApi.getPageImageObjectUrl(id, page, { dpi: 300 })` — agent A added the `dpi` query param
(96–400, default 200). Debounce it 300ms, keep the existing monotonic `pageImageRequestId`
staleness guard, and keep the low-res image on screen until the high-res one decodes so the view
never flashes empty. Revoke replaced object URLs.

**Don't regress**: prev/next paging, `page + 1 / total_pages`, download / open-in-new-tab, the
"Ask about this page" footer button and its `canAskPage` gate, the loading skeleton, and object-URL
revocation on unmount.

Add `aria` on the controls and keep every colour on semantic tokens (the PDF sits on
`bg-canvas-soft`; it must not glow white-on-white in light mode or blaze in dark mode — a
subtle `border-line` + `shadow-elevated` frame around the page is right).

## 4. `DocumentViewer.vue`

Images get the same zoom treatment for free if you extract the zoom logic into
`components/chat/useDocumentZoom.ts` and use it from both the PDF and image branches. Do that only
if it stays clean; a PDF-only implementation is acceptable. Markdown/text branches are unchanged.

## 5. Tests

`ChatPage.header.spec.ts` currently asserts the page renders its own header — rewrite it to assert
it does **not**, and that `setCrumbs` receives the space name.
`PdfViewerPane.spec.ts`: fit-page computes the expected width for a known container/natural size,
the zoom-in button advances through the step ladder and clamps at 5, and the mode persists to
localStorage.

## Report back

The final `MIN/MAX/default` pane numbers, the zoom model, whether you extracted the shared zoom
composable, and any file outside your list you had to touch.
