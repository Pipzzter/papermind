# PaperMind v5 — Ten Fixes · Orchestrator

**Read this file first. Every agent reads this file first.**

Ten user-reported defects, grouped into nine agent tasks across three waves. Each fix below is
backed by an actual code investigation — the *diagnosis* is in this file so no agent has to
re-derive it, and the *contracts* are frozen here so parallel agents agree without talking.

---

## The ten reports, and what is actually wrong

| # | User report | Real root cause (verified) |
|---|---|---|
| 1 | "Guides / quizzes / flashcards take forever to load" | **N+1 COUNT storm**: `list_decks` runs 2 queries *per deck* (`study.py:506,769-801`), `list_quizzes` 1 per quiz (`study.py:280,747`). `list_guides` hydrates the full `content_md` blob and throws it away (`study.py:182`). Frontend gates all three panes on the *slowest* list (`stores/study.ts:93`, `LearnTab.vue:53,122`). Nothing prefetches (`SpaceTabs.vue:42`). No composite indexes. **No LLM runs on GET** — generation is already background-tasked. |
| 2 | "Can't get back from View public profile" | `UserProfilePage.vue` has **zero** back affordance — no back button, no crumb, no `router.back()` anywhere in the app. The only escape is the header's "Home" nav link. |
| 3 | "Documents need a double click to open" | The click target is **line 1 of the row only** (`DocumentRow.vue:63-94`); line 2 (uploader/date/pages, ~half the row height) is dead — and contains a `UserChip` **RouterLink to `/u/:user`** that navigates you *off the page*. Compounded by: folders stay collapsed after space→space nav (`MaterialsTab.vue:72-83` latch never resets), the viewer skeleton **collapses to 0×0** (`PdfViewerPane.vue:509`), and a 1-3s uncached 200-DPI PNG render that blocks the event loop (`documents.py:632`, `pdf_renderer.py:28`). |
| 4 | "Remove the space name from the navbar" | `SpacePage.vue:178-180` publishes `setCrumbs([{ label: subject.name, icon: 'book' }])`. The name is already an `<h1>` in `SpaceHeader.vue:72`. Pure duplication. |
| 5 | "Settings button — make it a real settings icon, it looks like a sun" | Correct diagnosis by the user. `AppIcon.vue:228-231` draws `settings` as a circle + **8 radial ticks** — that is a sun, not a gear. |
| 6 | "My personal profile takes me to the public view, and I can't get back" | `UserMenu.vue:126-135` "Your public profile" → `/u/:username`; `ProfileIdentityCard.vue:120-128` the same. Both are *correct* destinations but badly labelled and one-way. `isSelf` already exists (`UserProfilePage.vue:35-40`) and is unused for navigation. |
| 7 | "Let me leave a space, or delete it if I own it" | Backend already has both: `DELETE /subjects/{id}/subscribe` (`subjects.py:840-878`) and `DELETE /subjects/{id}` (`subjects.py:700-736`). **Leave has zero UI on the Space page** (only on Discover, `LibraryPage.vue:245`) and **zero tests**. Delete is buried in a modal's danger zone. |
| 8 | "Joining a space should take me to it" | `JoinPage.vue:113` already does `router.replace('/space/:owner/:slug')`. `LibraryPage.vue:196-218` does **not** — it removes the row and shows a 10s Undo strip. The two entry points are inconsistent. |
| 9 | "Upload asks public/private but it makes no difference" | Not a no-op, but **much narrower than it looks**. `is_global` only matters for a non-owner, non-member browsing a *public* space (`access.py:90-126`). Members see each other's "Only me" docs — so the label lies. It is **write-once** (no way to change it later, `documents.py:450-473`). And there are **three leaks**: study generation (`study/scope.py:62`), page chat (`chat.py:180` uses the wrong guard), and the status endpoint (`documents.py:489`). |
| 10 | "Chat with a specific document / page / folder" | **Folder scope already ships** end-to-end (`schemas/chat.py:19` → `chat.py:144` → `agent.py:271`). **Page chat already ships** as a vision agent (`POST /chat/page`, `page_agent.py`). Missing: *document* scope (retriever already accepts `document_ids`, `retriever.py:70` — it's ~15 lines), and **any explicit scope UI**. Today opening *any* document silently hijacks the composer into page mode (`ChatPage.vue:103-107`, `ChatPanel.vue:107-113`) with no way to ask a space-wide question. |

---

## Wave plan

Waves are barriers. Everything inside a wave runs in parallel and owns a **disjoint file set** —
no two agents in a wave write the same file. Wave 1 consumes contracts frozen below, so its
agents never wait on wave 0's code, only on its *shape*.

```
WAVE 0  (foundation — 4 agents in parallel)
  A  01-learn-perf-backend.md        study.py query rewrite + indexes + pool     [#1]
  B  02-visibility-membership.md     access.py/documents.py/subjects.py + leaks  [#7,#9 backend]
  C  03-chat-scope-backend.md        document scope + persisted conversation scope [#10 backend]
  D  04-frontend-contracts.md        AppIcon gear, BackButton, services.ts, types [#5 + shared]

WAVE 1  (features — 4 agents in parallel, all depend on wave 0)
  E  05-learn-perf-frontend.md       study store split loading + prefetch        [#1 frontend]
  F  06-space-workbench-ux.md        row click, crumb, leave/delete, upload copy [#3,#4,#5,#7,#9 UI]
  G  07-chat-scope-ui.md             scope picker + explicit page mode           [#10 frontend]
  H  08-nav-profile-join.md          back affordances, menu copy, join redirect  [#2,#6,#8]

WAVE 2  (integration — 1 agent, then the orchestrator verifies)
  I  09-integration-verify.md        full suite, cross-cutting cleanup, README
```

**Why this order.** Wave 0 owns every file that more than one feature touches (`AppIcon.vue`,
`services.ts`, `types/index.ts`, `access.py`, the alembic chain). Wave 1 agents are then free to
work purely inside their own feature surface. If wave 1 started early, four agents would each
invent their own gear icon and their own `documentsApi` signature.

---

## Frozen cross-cutting contracts

Wave-1 agents MUST use these exactly. Wave-0 agents MUST produce these exactly.

### C1 — Alembic chain (pre-assigned; nobody else creates a migration)

Current head is `b6f4a9c30e17`. Exactly two new revisions, in this order:

| file | `revision` | `down_revision` | owner |
|---|---|---|---|
| `a3f1c7d9e204_add_study_list_indexes.py` | `a3f1c7d9e204` | `b6f4a9c30e17` | **W0-A** |
| `b8d2e5a1c936_add_conversation_scope.py` | `b8d2e5a1c936` | `a3f1c7d9e204` | **W0-C** |

W0-C writes its file with `down_revision = "a3f1c7d9e204"` even though W0-A is running
concurrently — the chain is declared here, so there is no race and no `alembic merge`.
**W0-B creates no migration** (`documents.is_global` already exists).

### C2 — Document visibility API (owned by W0-B)

`is_global` becomes editable after upload. Extend the existing move endpoint rather than adding
a new one:

```
PATCH /documents/{document_id}
  body: DocumentUpdateRequest {
    folder_id?:  int | null      # existing behaviour, unchanged
    is_global?:  bool            # NEW
  }
  -> DocumentResponse
```
- Both fields optional; omitting a field leaves it untouched (use `model_fields_set`, not `None`,
  to distinguish "absent" from "explicit null" — `folder_id: null` legitimately means "move to root").
- `folder_id` changes: unchanged permission (`require_document_access`).
- `is_global` changes: **document owner OR space owner** only → else 403.
- `is_global=true` in a **private** space → **400** `"Visibility only applies in public spaces."`
  (Upload keeps its existing silent coercion at `documents.py:357` — do not change that.)
- The old `DocumentMoveRequest` name is retired; keep the schema module path.

**User-visible wording is frozen** (W1-F renders it, W0-B puts it in the docstring):

| `is_global` | label | help text |
|---|---|---|
| `false` | **Members only** | "Everyone who joins this space can see it." |
| `true` | **Visible to visitors** | "Anyone browsing this public space can see it, without joining." |

Never render the words "Private" or "Only me" for a document again — they are false: every member
sees every document regardless of this flag. That mismatch *is* bug #9.

### C3 — Membership endpoints (owned by W0-B) — shapes unchanged

```
POST   /subjects/{id}/subscribe   -> 204   (join; 400 if private, 400 if owner; idempotent)
DELETE /subjects/{id}/subscribe   -> 204   (leave; 400 if owner; idempotent; works in PRIVATE spaces too)
DELETE /subjects/{id}             -> 204   (owner or admin)
```
**Do not change these to return a body.** `SpaceRow` and `SpacePage` already hold
`owner_username` + `slug`, so the frontend can navigate without one. W0-B's job here is to
*verify* the private-space leave path and *cover it with tests* (it currently has none at all).

### C4 — Chat scope (owned by W0-C)

Mirror `ScopeRequest` in `schemas/study.py:26-45` — flat optional fields plus a validator, **not**
a nested object. Fully backwards compatible.

```python
class ChatRequest(BaseModel):
    message: str
    subject_id: int
    folder_id: Optional[int] = None       # existing
    document_id: Optional[int] = None     # NEW
    conversation_id: Optional[int] = None
    provider: Optional[AIProviderName] = None
    # validator: at most ONE of folder_id / document_id may be set -> 422
```

`POST /chat/page` (`PageChatRequest`, the **vision** agent) is unchanged and stays the "this page"
path. There is no `page_number` on `ChatRequest` and no page filter in the retriever — the four
scopes map onto two endpoints:

| UI scope | endpoint | body |
|---|---|---|
| Whole space | `POST /chat/` | `{subject_id}` |
| Folder | `POST /chat/` | `{subject_id, folder_id}` |
| Document | `POST /chat/` | `{subject_id, document_id}` |
| This page | `POST /chat/page` | `{document_id, page_number}` |

Scope is **persisted on the conversation** (last turn wins) so reopening restores it:

```python
# conversations table, migration b8d2e5a1c936
scope_kind        VARCHAR(16) NULL   # 'subject' | 'folder' | 'document' | 'page'
scope_folder_id   INT NULL  FK folders(id)   ON DELETE SET NULL
scope_document_id INT NULL  FK documents(id) ON DELETE SET NULL
scope_page_number INT NULL
```
and surfaced on both `ConversationResponse` and `ConversationSummary` as:
```ts
scope: { kind: 'subject'|'folder'|'document'|'page'
         folder_id: number|null; document_id: number|null; page_number: number|null
         label: string }   // server-built: "Whole space" | folder name | filename | "filename · p.7"
```
`label` is built server-side so the sidebar can render a scope chip without extra fetches. A
deleted folder/document degrades to `kind:'subject'`, `label:"Whole space"` — never a broken chip.

### C5 — Frontend shared layer (owned by W0-D)

**`AppIcon.vue`** — replace the `settings` glyph (currently a sun) with a real toothed gear, and
add two names. Everything else in the registry is untouched.

| name | status | note |
|---|---|---|
| `settings` | **REPLACE** | 8-tooth gear ring + centre circle, `stroke-width` 1.75 like its neighbours |
| `door-out` | **NEW** | leave-space action |
| `scope` | **NEW** | crosshair/target-in-frame, for the chat scope chip |

**`components/ui/BackButton.vue`** — NEW, the app's single back affordance:
```ts
defineProps<{
  to?: RouteLocationRaw    // explicit destination; when omitted uses history back
  label?: string           // default 'Back'
  fallback?: RouteLocationRaw  // used when history has no in-app entry; default { name: 'home' }
}>()
```
Behaviour: if `to` is set, render a `RouterLink`. Otherwise render a `<button>` that calls
`router.back()` **only when the app owns the previous entry** (`window.history.state?.back != null`),
else `router.replace(fallback)`. This is deliberate — a user who lands on `/u/x` from an external
link must not be bounced out of the app. Uses `arrow-left` (`AppIcon.vue:116`), `btn-ghost`.

**`api/services.ts` + `types/index.ts`** — additive only:
```ts
// services.ts
documentsApi.update(documentId, { folder_id?, is_global? }): Promise<DocumentInfo>   // replaces .move
chatApi.streamMessage(..., scope: ChatScope)                                          // see C4 table
// types/index.ts
export type ChatScopeKind = 'subject' | 'folder' | 'document' | 'page'
export interface ChatScope {
  kind: ChatScopeKind
  folder_id: number | null
  document_id: number | null
  page_number: number | null
  label: string
}
export const WHOLE_SPACE_SCOPE: ChatScope   // frozen literal, kind 'subject', label 'Whole space'
```
Keep a thin `documentsApi.move(id, folderId)` delegating to `update` so W1-F's diff stays small.

### C6 — Study list response shapes are UNCHANGED

W0-A rewrites *how* `GET /study/{guides,quizzes,decks}` are computed, never *what* they return.
`StudyGuideSummary` / `QuizSummary` / `DeckSummary` keep every field. W1-E depends on this.
W0-A additionally adds one new endpoint (see 01), which W1-E may use but must degrade without.

### C7 — File ownership map (no two agents share a file)

```
W0-A  backend/app/api/v1/routers/study.py, backend/app/db/session.py,
      backend/alembic/versions/a3f1c7d9e204_*.py, backend/tests/**/test_study*.py
W0-B  backend/app/services/access.py, .../routers/subjects.py, .../routers/documents.py,
      backend/app/schemas/document.py, backend/app/services/study/scope.py,
      backend/tests/**/test_subjects*.py, test_documents*.py, test_access.py
W0-C  backend/app/schemas/chat.py, .../routers/chat.py, backend/app/models/conversation.py,
      backend/app/services/agents/rag_chat/*, backend/alembic/versions/b8d2e5a1c936_*.py,
      backend/tests/**/test_chat.py
W0-D  frontend/src/components/ui/AppIcon.vue, frontend/src/components/ui/BackButton.vue,
      frontend/src/api/services.ts, frontend/src/types/index.ts, their __tests__

W1-E  frontend/src/stores/study.ts, components/space/LearnTab.vue, components/space/SpaceTabs.vue,
      components/study/** , their __tests__
W1-F  frontend/src/pages/SpacePage.vue, components/space/{SpaceHeader,DocumentRow,MaterialsTab,
      SpaceTreeNode,SpaceViewer}.vue, components/chat/{UploadModal,DocumentViewer,PdfViewerPane}.vue,
      backend/app/services/ingestion/pdf_renderer.py (+ the page-image route is W0-B's — see 06 §5),
      their __tests__
W1-G  frontend/src/pages/ChatPage.vue, components/chat/** EXCEPT the three files above,
      frontend/src/stores/chat.ts, their __tests__
W1-H  frontend/src/pages/{UserProfilePage,ProfileHomePage,ProfileSettingsPage,LibraryPage}.vue,
      components/profile/ProfileIdentityCard.vue, components/layout/{AppHeader,UserMenu}.vue,
      frontend/src/router/index.ts, their __tests__
```
`components/space/LearnTab.vue` and `SpaceTabs.vue` belong to **W1-E**, not W1-F — W1-F must not
touch them. If you truly need a file you do not own, put the exact requested diff in your final
report and let wave 2 apply it. **Do not edit it.**

---

## Ground rules for every agent

- **Absolute Windows paths** for every file operation:
  `C:\Users\pipoj\PycharmProjects\papermind\...` — never `/c/...`, never relative.
- Match the surrounding code. Frontend: Vue 3 `<script setup lang="ts">`, Tailwind v4 **semantic
  tokens only** (`bg-surface`, `bg-surface-soft`, `text-ink`, `text-ink-soft`, `text-ink-muted`,
  `text-ink-faint`, `border-line`, `text-accent`, `bg-accent`, `text-success`, `text-danger`) —
  **never** raw hex, never `gray-*`/`slate-*`. Both light and dark themes must look right.
- Reuse existing primitives: `AppIcon`, `AppModal`, `ConfirmModal`, `AlertBanner`, `FormField`,
  `UserAvatar`, `UserChip`, `SplitPane`, `ProviderPicker`, `.card`, `.btn-primary`, `.btn-ghost`,
  `.btn-outline`. Do not add a component library or a new dependency.
- Backend: async SQLAlchemy 2.0 style (`select(...)`, `await session.execute`), Pydantic v2,
  FastAPI dependency injection as already used. Keep docstrings in the house style — they explain
  *why*, and several encode the permission contract.
- Keep `vue-tsc` clean. Do not introduce `any`. Keep `ruff`/`black` clean on the backend.
- **Update or delete every test you invalidate.** A red suite is not "done". Add the tests your
  plan file names — several of these fixes exist precisely because a path was untested.
- Do not `git commit`. Do not `git push`. Do not create a branch.
- Do not start dev servers or Docker.

## Definition of done (the orchestrator runs this)

```
cd C:\Users\pipoj\PycharmProjects\papermind\frontend && npm run type-check && npm run lint && npm run test:unit
cd C:\Users\pipoj\PycharmProjects\papermind\backend  && python -m pytest -q
cd C:\Users\pipoj\PycharmProjects\papermind\backend  && alembic upgrade head   (chain must be linear: ... -> b6f4a9c30e17 -> a3f1c7d9e204 -> b8d2e5a1c936)
```
plus a manual walk of all ten reports against `09-integration-verify.md`'s checklist.

## Report back

Every agent ends with: what changed, what it deliberately did **not** change, any contract above
it had to bend (and why), any file it wanted but did not own, and the exact test commands it ran
with their results. Be honest about anything left failing.
