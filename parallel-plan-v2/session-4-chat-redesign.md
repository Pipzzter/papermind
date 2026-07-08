# Session 4 — Chat redesign (ChatGPT-style)

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths; **read** `parallel-plan-v2/DECISIONS.md`
(esp. D4 avatars, D6 chat shape, D6a shells) + `parallel-plan-v2/CONTRACTS.md` (C6) +
`parallel-plan/TESTING.md` first.

> **Precondition:** WAVE 1 is merged to `main`. You depend on: Session 0's `UserAvatar`/`useToast`/
> `UserMenu`; Session 3's `UploadModal.vue` (mount it behind the "Add material" CTA) and multi-format
> viewer/`DocumentInfo.file_type`. If those aren't on `main`, STOP and report. **No migrations**;
> `GET /chat/conversations` is a query (C6), not a schema change.

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-chat2 -b feat/chat-redesign main
```
Work exclusively in the `-wt-chat2` worktree.

## Verified facts (trust)
- `ChatPage.vue` (~642 ln): bare shell (no `AppHeader` — `DefaultLayout.isBare` for `/chat*`); own
  slim header 413-447 (BrandMark + context chip, **no user menu**). Two-panel resizable body
  450-632: LEFT `<ChatPanel>`; RIGHT is single-purpose — either `<PdfViewerPane>` (507-514) OR the
  sidebar stack (517-630: `<ConversationHistory>` capped `max-h-[45%]`, upload toggle+notices
  528-617, `<SubjectTree>` 620-629). Divider persists width to `localStorage['papermind_chat_panel_
  width']`. Deep-link `/chat/:subjectSlug` preselects (101-109).
- `stores/chat.ts` (299 ln): `messages`, `conversationId`, `streaming`, `streamStarted`, `needsKey`,
  `conversationsBySubject: Map`; `newChat`(84), `loadConversations`(subject), `openConversation`
  (96-107, **no latest-wins guard** — audit bug), `restoreLastConversation`(113-125), `abort`(128),
  `sendMessage`(211)/`sendPageQuestion`(231), `_runStream`(142-208, SSE meta/delta/sources/error;
  403→needsKey; abort pops empty bubble), rename/delete. Persists last-open conv id per subject.
- `components/chat/`: `ChatPanel.vue` (messages + composer; composer disabled while streaming, Stop
  replaces Send), `MessageBubble.vue` (user right/accent, assistant left; **8×8 avatar already** —
  "You" text for user, sparkles for assistant, 38-50; markdown via `v-html` from `markdown.ts`
  XSS-safe citation buttons; source badges; **no timestamp, no copy, no retry**), `ThinkingIndicator
  .vue`, `ConversationHistory.vue` (per-subject list, rename/delete, `busyId`), `SubjectTree.vue`
  ("Your subjects" header 301-304, upload/new-subject/new-folder + DnD), `MaterialTree*.vue`,
  `DocumentStatusChip.vue`, `PdfViewerPane.vue`, `MoveDocumentModal.vue`. Markdown renderer
  `components/chat/markdown.ts`.
- Backend chat `backend/app/api/v1/routers/chat.py`: SSE `POST /`(117) + `POST /page`(151);
  `GET /conversations/{id}`(205), `PATCH`(244), `DELETE`(267), `GET /subjects/{id}/conversations`
  (287, own, limit 50). Models `Conversation`(user_id SET NULL, subject_id CASCADE, title),
  `Message`(role/content/sources JSONB). Agent `agents/rag_chat/agent.py`: `_get_or_create_
  conversation`(317), user msg only `flush`ed, **assistant persisted only after full stream**
  (`_persist_assistant_message` 293-315) → turns vanish on stop/drop/reload (audit bug to fix).

## File ownership
**Frontend (chat only):** `frontend/src/pages/ChatPage.vue` (relayout), `frontend/src/components/
chat/**` (new `ConversationSidebar.vue`, revised `MessageBubble.vue`, materials panel/"Add material"
CTA mounting Session 3's `UploadModal`, header with `<UserMenu>`), `frontend/src/stores/chat.ts`
(global conversation list + latest-wins guard + retry), the `chatApi`/`ConversationSummary` regions
of `services.ts`/`types/index.ts`.
**Backend (chat only):** `backend/app/api/v1/routers/chat.py` (add `GET /conversations`),
`backend/app/services/agents/rag_chat/agent.py` (persistence fix), `backend/app/schemas/chat.py`
(add `ConversationSummary`). **Do NOT** touch auth, library, study, ingestion internals, or the
retriever/access visibility (Session 3's).

## Tasks

### 1. ChatGPT-style left conversation sidebar (Part 3, DECISIONS D6)
- Backend `GET /chat/conversations` (CONTRACTS C6): the caller's conversations across ALL spaces,
  newest-activity-first, with `subject_name` and derived `updated_at` (max message time). Add
  `ConversationSummary` schema. Test owner-scoping + ordering.
- New `ConversationSidebar.vue` on the LEFT of the chat page: global list grouped by recency
  (Today / Previous 7 days / Older), a search box, a "New chat" button, per-row rename/delete, and
  the active row highlighted; each row shows title + a small space-name subtitle. Collapsible;
  persist collapsed + width to localStorage. Opening a row loads that conversation AND switches the
  active space context to its `subject_id`. "Close" a chat = just navigate away (it stays listed);
  delete removes it (confirm via `ConfirmModal`).
- Store: add a global `conversations` list + `loadAllConversations()`; keep per-space loading for
  context. Add a **latest-wins guard** to `openConversation` (audit bug: rapid switching shows the
  wrong messages) via a request id.

### 2. Materials panel + "Add material" CTA (Part 3, DECISIONS D6)
- Redesign the RIGHT panel: the space's materials tree with a prominent **"Add material"** button
  (opens Session 3's `UploadModal`) replacing the old `uploadIsGlobal` checkbox + "visible to
  everyone"/"Processing in background" notices. Show the active-space breadcrumb + a **space
  switcher** (so users aren't forced to hunt the tree). Make the PDF/doc viewer and the materials
  panel **coexist** better than today's single-purpose right panel (e.g. viewer as an overlay/tab so
  opening a citation doesn't nuke history+tree) — at minimum, provide a clear way back.
- Use Session 3's multi-format viewer for `file_type`-aware rendering.

### 3. Message UX: avatar, timestamp, copy, retry (Part 3, DECISIONS D4)
- `MessageBubble.vue`: render the **user avatar** via `<UserAvatar>` (Instagram-style; assistant
  keeps the sparkles mark); add a **timestamp** (from `created_at`, already present), a **copy**
  button on assistant messages, and a **retry** action on a failed/errored assistant turn that
  re-sends the last user message.
- Put the **`<UserMenu>`** (Session 0) in the chat header so identity/logout/settings are reachable
  without leaving chat (fixes the chat nav dead-end).

### 4. Persistence fix (DECISIONS D6, CONTRACTS C6)
In `agent.py`: commit the **user message immediately** (before streaming), and persist **partial
assistant content** on abort/stream-error (a `finally`/except path that saves what streamed), so
stopping or a network blip never loses a turn or orphans a brand-new conversation. Keep the SSE
protocol identical. Test: simulate an aborted stream → the user turn (and any partial answer) is
retrievable via `GET /chat/conversations/{id}`.

### 5. Empty/edge states
- Selecting a space with zero completed documents shows a helpful hint ("No indexed materials yet —
  add some") instead of silently answering "No relevant sources found."
- Unknown/deleted `/chat/:subjectSlug` shows a "space not found" notice, not a blank "No context".
- Don't swallow `loadConversations` errors silently (audit: currently `.catch(()=>{})` makes the
  panel read "No chats yet" on a transient error) — surface via toast.

## Verification
Backend `pytest` green (new `/chat/conversations` + persistence tests). Frontend `npm run build` +
`npm run test:unit` green; Vitest for the sidebar grouping (recency buckets) + `MessageBubble`
(copy/retry emits, avatar render) + the latest-wins guard. Manually if feasible: create chats in two
spaces, confirm they all appear in the left sidebar, rename/delete/reopen work, history survives
reload, stopping mid-stream keeps the turn, "Add material" opens the modal.

## Definition of done
Left global conversation sidebar; materials panel with "Add material" CTA; avatars+timestamp+copy+
retry on messages; user menu in chat header; persistence + latest-wins + empty-state fixes;
builds/tests green. Commit to `feat/chat-redesign`; no merge; no push.

## Final report
`chat.ts`/`chat.py`/`agent.py` changes, `services.ts`/`types` edits (the `ConversationSummary` block
Session 5's merge must keep), how you mounted Session 3's `UploadModal` + viewer, CONTRACTS
deviations, and any UX items deferred to Session 6.
