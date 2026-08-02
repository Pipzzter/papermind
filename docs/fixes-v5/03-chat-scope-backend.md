# 03 — Chat with a document, a page, or a folder: the backend half

**Wave 0 · Agent C.** Read `00-ORCHESTRATOR.md` first. Backend half of **#10**, plus one
security fix inherited from W0-B. W1-G builds the UI on contract **C4** — do not deviate.

## Why

> "In the chat, i want to be able to chat with specific document, specific page and specific folder."

Two of the four scopes already ship, which is the good news:

- **Folder** is complete end-to-end: `ChatRequest.folder_id` (`schemas/chat.py:19`) →
  `require_folder_in_subject` (`chat.py:144-147`) → `collect_folder_subtree_document_ids`
  (`agent.py:271-277` → `access.py:268-312`) → intersected with `visible_document_ids` by
  `_intersect_scopes` (`agent.py:44-60,285`) → `retriever.search(document_ids=...)` (`agent.py:287`).
- **Page** already ships as a *vision* agent: `POST /chat/page` (`chat.py:158-190`) →
  `page_agent.py` renders the page to PNG (`page_agent.py:173-178`), pulls text chunks from pages
  N-1/N+1 (`page_agent.py:268-303`), and streams a multimodal answer. It does **no** vector search
  at all, which is exactly right for diagrams and formulas.

Missing: **document** scope, and the fact that scope is invisible and unrememberable.
`HybridRetriever.search` already accepts `document_ids` (`retriever.py:70,81-84`), so document
scope is ~15 lines. The interesting work is §3 and §4.

## Files you own

```
C:\Users\pipoj\PycharmProjects\papermind\backend\app\schemas\chat.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\api\v1\routers\chat.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\models\conversation.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\services\agents\rag_chat\agent.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\services\agents\rag_chat\retriever.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\services\agents\rag_chat\page_agent.py
C:\Users\pipoj\PycharmProjects\papermind\backend\alembic\versions\b8d2e5a1c936_add_conversation_scope.py  (NEW)
C:\Users\pipoj\PycharmProjects\papermind\backend\tests\api\v1\routers\test_chat.py
```
You **call** `services/access.py` but W0-B owns it — do not edit it.

## 1. Add `document_id` to `ChatRequest` — contract C4

Mirror `ScopeRequest` (`schemas/study.py:26-45`): flat optional fields plus a validator, not a
nested object. This keeps every existing client working unchanged.

```python
class ChatRequest(BaseModel):
    message: str
    subject_id: int
    folder_id: Optional[int] = None
    document_id: Optional[int] = None     # NEW
    conversation_id: Optional[int] = None
    provider: Optional[AIProviderName] = None
```
Add a model validator rejecting **both** `folder_id` and `document_id` set → 422. Copy the shape
of the existing validator at `schemas/study.py:39-41` so the two read alike.

**There is deliberately no `page_number` on `ChatRequest`** and no page filter in the retriever.
Page scope routes to the existing `POST /chat/page` vision endpoint. Four UI scopes, two
endpoints (contract C4's table). Resist the urge to unify them — the vision path sees the rendered
page, the RAG path sees text chunks, and they are good at different things.

## 2. Validate and apply document scope

**Router** (`chat.py:144-147`, next to the existing folder check): if `document_id` is set, load
the document and reject a mismatch. `_validate_scope` in `routers/study.py:98-128` already does
exactly this — **404** if the document does not exist, **400** if it belongs to another subject.
Match those status codes; the frontend will rely on them.

**Agent** (`agent.py:271-285`): before the `_intersect_scopes` call at `agent.py:285`, set the
scope list to `[request.document_id]` when `document_id` is set, keeping the existing folder branch
for `folder_id`. Nothing downstream changes — `visible_document_ids` still intersects, so a
non-member never retrieves a hidden document even if they name its id.

**Watch this trap.** `retriever.py:132` and `:174` both read `if document_ids:` — an **empty list
is falsy**, so calling `_vector_search`/`_bm25_search` directly with `[]` silently drops the filter
and searches the whole subject. It is currently safe only because `search()` short-circuits `[]` at
`retriever.py:91-92`. Tighten both to `is not None` semantics while you are in there; it is two
characters and it removes a live footgun.

## 3. Persist the scope on the conversation

Today scope lives only in a frontend ref (`ChatPage.vue:47`) and is re-sent each turn. Reload the
page or reopen a conversation from the sidebar and it is gone — which makes "chat with this
document" feel broken even once it works.

**Migration** `b8d2e5a1c936_add_conversation_scope.py`, `down_revision = "a3f1c7d9e204"`
(contract C1 — W0-A is writing `a3f1c7d9e204` concurrently; the chain is declared, so just write
it, do not run `alembic merge`).

```
ALTER TABLE conversations ADD COLUMN scope_kind        VARCHAR(16) NULL
ALTER TABLE conversations ADD COLUMN scope_folder_id   INTEGER NULL REFERENCES folders(id)   ON DELETE SET NULL
ALTER TABLE conversations ADD COLUMN scope_document_id INTEGER NULL REFERENCES documents(id) ON DELETE SET NULL
ALTER TABLE conversations ADD COLUMN scope_page_number INTEGER NULL
```
All nullable, no server default — an existing conversation has `scope_kind IS NULL`, which reads
as "whole space". `ON DELETE SET NULL` (not CASCADE) is deliberate: deleting a document must not
delete the conversation about it.

Mirror the columns on `models/conversation.py` and write a real `downgrade()`.

**Write path.** Both `POST /chat/` and `POST /chat/page` set the scope columns on the conversation
for the turn being handled — **last turn wins**. A user who narrows to a document and then widens
back to the whole space ends with `scope_kind='subject'`. Do this in the same commit that persists
the message so a failed turn does not move the scope.

**Read path.** Expose it on both `ConversationResponse` (`schemas/chat.py:43-49`) and
`ConversationSummary` (`schemas/chat.py:73-90`) as one nested object, exactly per C4:

```python
class ConversationScope(BaseModel):
    kind: Literal["subject", "folder", "document", "page"]
    folder_id: int | None = None
    document_id: int | None = None
    page_number: int | None = None
    label: str
```

**Build `label` server-side.** The sidebar renders a scope chip per conversation and must not fire
a request per row to name it:
- `subject` → `"Whole space"`
- `folder` → the folder name
- `document` → the filename
- `page` → `f"{filename} · p.{page_number}"`

Resolve every label with **one batched query per list response**, not one per conversation — the
conversation list is exactly where an N+1 would hurt most (`chat.py:201` powers the global
sidebar). Collect the distinct folder ids and document ids across the page of conversations, run
one `select` each, and build a lookup dict.

**Degrade, never break.** If the referenced folder or document was deleted (the FK is now NULL) or
the caller can no longer see it, return `kind:'subject'`, `label:"Whole space"` rather than a
dangling chip. Reuse `visible_document_ids` for the "can no longer see it" case so a user who left
a space does not read hidden filenames out of their own conversation history.

## 4. Fix the page-chat access guard (inherited from W0-B)

`chat.py:180` uses `require_document_access`, which passes for **any** document in a public space
via the `subject_accessible` fallback (`access.py:87`). A non-member can therefore page-chat an
`is_global=False` document by id. Change it to **`require_document_fetch_access`**
(`access.py:201-233`) — the guard that layers `visible_document_ids` on top and returns 404,
already used by `documents.py:618` and `:655`.

While you are in `page_agent.py`: `_validate_page_number` (`page_agent.py:236-246`) does not catch
a non-PDF document, because `total_pages=0` is falsy and page 0 slips through. `PdfRenderer` will
then be handed a markdown or image file. Add an explicit `file_type == 'pdf'` check in the router
(or at the top of the agent) returning **422** with a clear message. W1-G will stop *sending* those
requests, but the endpoint should not depend on a well-behaved client.

## 5. Tests

`backend/tests/api/v1/routers/test_chat.py` already has the perfect template:
`test_chat_retrieval_scopes_docs_by_visibility:210` monkeypatches `HybridRetriever.search` and
asserts on `kwargs["document_ids"]` (`:240-256`). Follow it.

- `document_id` scope passes exactly `[document_id]` to `search`
- `document_id` **intersected with visibility**: a non-member of a public space naming a hidden
  document gets an empty candidate set (and the answer path handles it gracefully — check what
  `agent.py` does with `[]` today and assert the actual behaviour, do not assume)
- `folder_id` scope still passes the folder subtree — **this has no test today**, add it
- both `folder_id` and `document_id` set → 422
- `document_id` belonging to another subject → 400; nonexistent → 404
- scope round-trip: POST a turn with `document_id`, then `GET` the conversation and assert
  `scope.kind == 'document'` and `scope.label == <filename>`
- a conversation whose scoped document is deleted reads back as
  `kind:'subject'`, `label:'Whole space'`
- the conversation **list** endpoint builds labels without an N+1 (assert with a query counter, or
  at minimum assert correct labels for a list of 3 conversations with 3 different scopes)
- page chat on a non-PDF document → 422
- page chat by a non-member on a hidden document in a public space → 404

Run `python -m pytest -q` from `C:\Users\pipoj\PycharmProjects\papermind\backend`.

## Explicitly NOT your job

- Any frontend file — W1-G owns `ChatPage.vue`, `stores/chat.ts`, and `components/chat/**`
  except `UploadModal.vue`, `DocumentViewer.vue`, `PdfViewerPane.vue` (W1-F).
- A page filter on the retriever, or merging `/chat/page` into `/chat/`.
- `services/access.py` — W0-B owns it. If you need a new helper there, put the diff in your report.
- Changing how streaming/SSE works. The scope is a filter, not a transport change.

## Report back

The final `ChatRequest` shape, how you resolved the `[]`-vs-`None` retriever footgun, how scope
labels are batched, what a degraded (deleted-target) scope looks like on the wire, confirmation
that the page-chat guard is fixed, and the pytest output.
