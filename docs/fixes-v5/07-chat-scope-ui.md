# 07 — Chat scope: pick a space, a folder, a document, or a page

**Wave 1 · Agent G.** Read `00-ORCHESTRATOR.md` first. Frontend half of **#10**.
Build on contracts **C4** (backend shape) and **C5** (`ChatScope`, `chatApi.streamMessage`,
the `scope` icon).

## Why

> "In the chat, i want to be able to chat with specific document, specific page and specific folder."

Most of the machinery exists. What is missing is that **scope is invisible and implicit**, and one
of the four modes is chosen *for* the user behind their back:

- **Folder scope ships and works** — `SubjectTree.vue:118-120` → `ChatPage.vue:383-386` →
  `chat.sendMessage({ folderId })` (`stores/chat.ts:284-303`) → `folder_id` on the wire. But there
  is **no chip, no label, nothing on screen** saying you are folder-scoped. Users cannot tell.
- **Page scope ships** as a vision agent, but the mode switch is a side effect: `pageContext` is
  computed purely from *whether any document is open in the viewer* (`ChatPage.vue:103-107`), and
  `ChatPanel.onSubmit` (`ChatPanel.vue:107-113`) silently posts to `/chat/page` instead of `/chat/`.
  **Opening a document to read it hijacks your composer.** There is no way to ask a space-wide
  question while a document is open except closing the viewer.
- The "Ask about this page" button (`PdfViewerPane.vue:541-551`) does not actually ask anything —
  it emits `ask-page`, which travels to `ChatPage.vue:634` and **only scrolls the chat panel**.
- **Document scope does not exist.** Clicking a document row in the tree (`SubjectTree.vue:122-124`
  → `ChatPage.vue:388-390`) opens the viewer and does **not** scope retrieval.
- A real bug falls out of the implicitness: `pageContext` is not gated on `file_type === 'pdf'`,
  while the "Ask about this page" button is PDF-only. Open a markdown or image document, hit
  Enter, and you POST to `/chat/page`, which hands a non-PDF to `PdfRenderer`.

The fix is to make scope **explicit, visible, and user-chosen**.

## Files you own

```
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\pages\ChatPage.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\stores\chat.ts
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\chat\**
    EXCEPT UploadModal.vue, DocumentViewer.vue, PdfViewerPane.vue   (all three are W1-F's)
+ the __tests__ for the files you own
```
`components/chat/ChatPanel.vue`, `SubjectTree.vue`, `MaterialTree.vue`, `MaterialTreeNode.vue`,
`MaterialsPanel.vue`, `ConversationSidebar.vue`, `MessageBubble.vue` **are** yours.

You need `DocumentViewer.vue`/`PdfViewerPane.vue` to emit a page-scope request (§3). They already
emit `ask-page` (`PdfViewerPane.vue:541-551` → `DocumentViewer.vue:167` → `ChatPage.vue:634`) —
**use the existing event**, do not ask W1-F to add one.

## 1. A scope chip above the composer — the core of this task

One always-visible control in `ChatPanel.vue`, immediately above the input. It shows the current
scope and opens a picker. There is a partial precedent to borrow from, not import:
`components/study/ScopePicker.vue` (kind toggle `:113-129`, folder select `:137-154`, document
select `:156-175`, emit `:77-85`).

```
┌──────────────────────────────────────────────┐
│ ⌖ Whole space          ▾                     │   ← click to change; ⌖ = W0-D's `scope` icon
├──────────────────────────────────────────────┤
│ Ask anything about this space…          [→]  │
└──────────────────────────────────────────────┘
```

Chip label comes straight from `ChatScope.label` (contract C5):

| kind | chip reads |
|---|---|
| `subject` | **Whole space** |
| `folder` | **📁 {folder name}** |
| `document` | **📄 {filename}** |
| `page` | **📄 {filename} · p.{n}** |

The picker offers the four kinds. `document` and `page` are only selectable when a document is
resolvable (from the viewer or the tree); `page` additionally requires `file_type === 'pdf'` —
gate it and say why when it is unavailable, rather than hiding it silently.

Default is `WHOLE_SPACE_SCOPE` (C5). The chip is never empty and never hidden — invisible scope is
the bug.

## 2. Kill the implicit page mode

Delete the `pageContext` → endpoint inference at `ChatPanel.vue:107-113` and the derivation at
`ChatPage.vue:103-107`. The endpoint is now chosen by `scope.kind` alone (contract C4's table),
inside `chatApi.streamMessage` which W0-D already wired.

Opening a document in the viewer must **no longer change the scope by itself.** Instead, when a
document opens, surface a one-click *offer*: a subtle inline affordance near the chip —
"Chatting with the whole space · **Focus {filename}**". Clicking it sets `kind: 'document'`. The
user stays in control and the common case (read the doc, ask a broad question) stops breaking.

Keep the existing "Clear" affordance (`ChatPanel.vue:246-262`) but repoint it: it now resets the
scope to `WHOLE_SPACE_SCOPE` rather than closing the viewer. Closing the viewer and changing scope
are different actions and should stop being the same one.

## 3. Wire the three entry points into scope

- **Tree — folder row** (`SubjectTree.vue:118-120` → `ChatPage.vue:383-386`): keep today's
  behaviour, but now set a full `ChatScope` with `kind:'folder'` and the folder's name as `label`
  so the chip updates. This is mostly re-plumbing existing state.
- **Tree — document row** (`SubjectTree.vue:122-124` → `ChatPage.vue:388-390`): today it opens the
  viewer only. Keep opening the viewer **and** show the "Focus {filename}" offer from §2. Do not
  auto-scope — that is the mistake §2 exists to undo.
- **"Ask about this page"** (`PdfViewerPane.vue:541-551`, currently a no-op scroll at
  `ChatPage.vue:634`): make it set `kind:'page'` with the current `document_id` + `page_number`,
  then focus the composer. That button finally does what its label says.

## 4. Send and restore scope

**Send.** `stores/chat.ts` `sendMessage` currently takes `{ folderId }` (`:284-303`) and
`sendPageQuestion` is separate (`:306-327`). Collapse to a single `sendMessage(text, scope)` that
delegates to `chatApi.streamMessage(..., scope)` (contract C5); keep `sendPageQuestion` only if
something outside your files still calls it — grep first, and delete it if not.

Never send both `folder_id` and `document_id`; the backend 422s (contract C4). The `ChatScope`
type makes this representable, so validate at the boundary where you build the request.

**Restore.** W0-C persists scope on the conversation and returns it on `ConversationResponse` and
`ConversationSummary` with a server-built `label` (contract C4). So:
- Opening a conversation from the sidebar restores its scope into the chip.
- The sidebar (`ConversationSidebar.vue`) renders a small scope chip per conversation using that
  same `label` — no extra fetch, the label is already in the list payload.
- A conversation whose scoped folder/document was deleted comes back as
  `kind:'subject'`, `label:'Whole space'`. Render that as-is; do not special-case it.
- Treat `scope` as **possibly absent** on the TS side (C5) and fall back to `WHOLE_SPACE_SCOPE`.
  A stale server response must not blank the composer.

## 5. Non-PDF safety

Gate `kind: 'page'` on `file_type === 'pdf'`. W0-C also hardened the endpoint (422), but the UI
should never send a request it knows is invalid — and it should explain, not just grey out: "Page
questions are available for PDFs."

## 6. Tests

- Scope chip renders "Whole space" by default and updates for each of the four kinds.
- Selecting `document` scope sends `document_id` (and **no** `folder_id`) to `POST /chat/`.
- Selecting `folder` scope sends `folder_id` — this has no test today at any layer, add it.
- **The regression test for the hijack:** with a document open in the viewer and scope left at
  `subject`, submitting posts to `/chat/` — *not* `/chat/page`.
- "Ask about this page" sets `page` scope and posts to `/chat/page` with the right
  `document_id` + `page_number`.
- `page` scope is unavailable for a non-PDF document, with the explanatory copy shown.
- Opening a conversation with a persisted `document` scope restores the chip label.
- A conversation with `scope` absent from the payload falls back to `WHOLE_SPACE_SCOPE`.

Existing specs to keep green (and update where you changed behaviour):
`stores/__tests__/chat.spec.ts`, `stores/__tests__/chatStreaming.spec.ts` (page chat at `:131`),
`components/chat/__tests__/ChatPanel.streaming.spec.ts`, `pages/__tests__/ChatPage.header.spec.ts`.

## Explicitly NOT your job

- `UploadModal.vue`, `DocumentViewer.vue`, `PdfViewerPane.vue` — W1-F's. Consume their existing
  events; if you truly need a new one, put the diff in your report.
- Any backend file.
- `services.ts` / `types/index.ts` — W0-D's. If a signature does not fit, report it; do not edit.
- Chat's header crumbs (`ChatPage.vue:129,134,154`). Report #4 was about the **Space** page only;
  leave chat's breadcrumb alone.
- Redesigning the chat layout, sidebar grouping, or streaming.

## Verify

```
cd C:\Users\pipoj\PycharmProjects\papermind\frontend
npm run type-check && npm run lint && npm run test:unit
```

## Report back

The final `ChatScope` flow from picker → store → API, how you replaced the implicit page mode and
what the "Focus {filename}" offer looks like, whether `sendPageQuestion` survived, how the sidebar
renders per-conversation scope, and anything you needed from W1-F's three files.
