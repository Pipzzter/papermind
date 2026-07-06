# Session 2 — Chat Experience: Streaming, History, Safety

You are working on **PaperMind**, a RAG-based study assistant at `C:\Users\pipoj\PycharmProjects\papermind`. Work **autonomously to completion**: do not ask the user questions; make reasonable decisions and list them in your final report. Use absolute Windows paths for all file operations.

## Context

- **Backend** (`backend/`): FastAPI + async SQLAlchemy (asyncpg/Postgres) + pgvector hybrid search. RAG chat lives in `app/services/agents/` — `llm_client.py` (Gemini via `google-genai`, default `gemini-3.5-flash`, per-user API keys), `rag_chat/agent.py` (RAG agent), `rag_chat/page_agent.py` (vision chat about a specific PDF page), `rag_chat/retriever.py` (vector + tsvector RRF fusion). Router: `app/api/v1/routers/chat.py` — `POST /chat/` (returns a complete `ChatResponse`, no streaming), `POST /chat/page`, `GET` conversation detail, `GET` conversations per subject. Conversations/messages are persisted (models exist).
- **Frontend** (`frontend/`): Vue 3 + Vite + TS + Pinia + Tailwind v4. `src/pages/ChatPage.vue` is a ~700+ line monolith containing the subject/material tree sidebar, the PDF page viewer, the chat pane, upload UI, and a resizable divider. Chat components: `src/components/chat/` (SubjectTree, MaterialTree(+Node), MessageBubble, ThinkingIndicator). Chat messages are local refs in ChatPage — no store, wiped on refresh/subject-switch. API layer: `src/api/client.ts` (fetch wrapper: JSON, form, blob; parses `{detail}` errors into `ApiError` with `.status`) and `src/api/services.ts`.
- Session 0 already ran: tests run against real Postgres (read `parallel-plan/TESTING.md`), the `to_tsquery` crash in `retriever.py` is already fixed, CI exists.
- Sessions 1 (security, non-chat backend) and 3 (ingestion) run in parallel on sibling branches — their domains are off-limits to you.

## Setup (do this first)

```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-chat -b feat/chat-experience main
```

Work exclusively in `C:\Users\pipoj\PycharmProjects\papermind-wt-chat`. Set up backend venv + tests per `parallel-plan/TESTING.md`; `npm ci` in `frontend/`.

## File ownership

**You own:** `backend/app/api/v1/routers/chat.py`, `backend/app/services/agents/**`, `backend/app/schemas/chat.py`, `backend/app/models/conversation*.py`/`message*.py` (wherever Conversation/Message live — find them in `app/models/`), and on the frontend: `src/pages/ChatPage.vue`, `src/components/chat/**`, the chat sections of `src/api/services.ts` + `src/types/index.ts`, and a new `src/stores/chat.ts` if you create one.

**You must NOT touch:** `routers/documents.py`, `routers/subjects.py`, `routers/user.py`, `routers/auth.py`, `app/services/ingestion/**`, `app/services/access.py`, `app/core/**`, `app/main.py`, `models/user.py`, and on the frontend: `LibraryPage.vue`, `ProfilePage.vue`, `HomePage.vue`, router, stores other than a new chat store. The upload UI code currently inside ChatPage must survive your refactor **functionally unchanged** (Session 5 rebuilds it against Session 3's new API).

## Tasks

### 1. Conversation security — IDOR fixes (critical, do first)
Verified vulnerabilities:
- `rag_chat/agent.py:188-194` and `page_agent.py:197-203` load any `conversation_id` with **no ownership check** — a user can append to and exfiltrate (via prompt history, `agent.py:148`) any other user's conversation. Enforce `conversation.user_id == current_user.id` (404 on mismatch) and that the conversation belongs to the request's subject.
- `chat.py:94-132` (conversation detail) and `chat.py:135-163` (list) never filter by `user_id` — any subject member (or anyone, for global subjects) reads everyone's chats. Conversations are private: filter both by `current_user.id`.
Add regression tests: user B requesting/continuing user A's conversation → 404.

### 2. SSE streaming end-to-end
- `llm_client.py`: add a streaming generation method (`google-genai` supports streamed responses; keep the existing non-stream method for other callers). Preserve the per-user-key pattern and existing retry helper.
- `rag_chat/agent.py` + `page_agent.py`: expose an async-generator path — yield text deltas; on completion persist the assistant message + sources exactly as today.
- `chat.py`: make `POST /chat/` and `POST /chat/page` return `StreamingResponse` with `media_type="text/event-stream"`. Event protocol (document it in the code): `event: meta` first (JSON: `conversation_id`, message ids), then `event: delta` per chunk (JSON: `{"text": ...}`), then `event: sources` (JSON array), then `event: done`. Errors mid-stream → `event: error` with `{detail}`. Set headers to defeat proxy buffering (`Cache-Control: no-cache`, `X-Accel-Buffering: no`).
- Frontend: the current `client.ts` wrapper can't stream — add a dedicated streaming helper (fetch + `ReadableStream` reader + SSE parsing, with auth header). Render deltas progressively into the assistant bubble (markdown re-render per chunk is fine at this scale), then swap in citations when `sources` arrives. Abort support: cancel button wires to `AbortController`.
- Delete the "dead air" ThinkingIndicator-only phase: show the indicator until the first delta, then stream.

### 3. Conversation history (backend endpoints exist, UI doesn't)
- Backend additions in `chat.py`: `DELETE /chat/conversations/{id}` (owner-only, 204) and `PATCH /chat/conversations/{id}` (rename title, owner-only). Check the Conversation model for a `title` column — if titles are currently derived/absent, add auto-titling on first message (first ~60 chars of the user prompt) rather than a migration; only create a migration if a column is genuinely missing (rule below).
- Frontend: a **history panel** in the chat sidebar area (design consistent with SubjectTree/Tailwind tokens): lists conversations for the active subject (`GET` endpoints already exist in `services.ts:199-204`, currently unused), newest first, active one highlighted. Clicking loads its messages into the chat pane and continues that `conversation_id`. "New chat" button. Rename (inline) + delete (confirm) actions. Persist last-open conversation per subject (localStorage) and restore on mount — fixes "refresh wipes the chat" (`ChatPage.vue:99-113`).
- Introduce `src/stores/chat.ts` (Pinia) to own: active conversation id, message list, streaming state, per-subject conversation cache.

### 4. Fix the dead "Ask about this page" button
`ChatPage.vue:685`: the button's handler is `@click="inputMessage = ''"` — it just erases the user's input. Make it work: sends the current composer text (or a default like "Explain this page") to `POST /chat/page` with the currently viewed document + 0-indexed page number, rendered as a distinct "page question" message style. Validate a document page is actually open; disable the button otherwise.

### 5. Citation rendering — XSS fix (critical)
`ChatPage.vue:353-360` injects unescaped `title="${src.filename}…"` into an HTML string rendered via `v-html` (`MessageBubble.vue:67`). Filenames come from **other users' uploads** in shared/global subjects → attribute breakout XSS (`x" onmouseover=...`). Also the `[\d]`-style regex replacement can mangle citation markers inside code blocks.
**Fix properly:** stop string-splicing HTML around markdown output. Render markdown, then handle citation markers as structured data — e.g. post-process the rendered tree/tokens (markdown-it plugin or safe token replacement) so filename/page go through attribute-safe escaping (or render citations as real Vue elements outside `v-html`). Citations must remain clickable → jumps the viewer to that page (existing behavior — keep). Verify with a document literally named `x" onmouseover=alert(1) .pdf`.

### 6. Correctness fixes in your domain
- **403 no-Gemini-key**: `client.ts:21` promises a friendly message, but ChatPage's send paths never branch on it — show a styled inline banner with a link to `/profile` to add a key (the upload flow already has this pattern at `ChatPage.vue:734-755` — match it).
- **page_number validation**: `page_agent.py` accepts any int — negative renders the last page via fitz, out-of-range raises a 500 `ValueError`. Validate bounds against the document's page count → 422. Also the document is loaded twice (router + agent) — load once, pass it through.
- **RRF placeholder bug**: `retriever.py` `_rrf_combine` builds placeholder objects with `document_id=0, filename=""` that `agent.py:118-127` mutates later; chunks deleted between the two queries yield silently empty sources. Restructure so combined results carry real chunk/document data (single join or lookup dict), dropping missing rows.
- **Event-loop blocking in your files**: the sentence-transformers embedding call at `retriever.py:88` and PyMuPDF page render at `page_agent.py:72` run on the event loop — wrap in `asyncio.to_thread` (or `run_in_executor`). Do NOT touch `services/ingestion/**` (Session 3 fixes those).
- **Unstable message keys**: `ChatPage.vue:224,246` uses `Date.now()`/`Date.now()+1` as `:key` — collision-prone. Use a monotonic counter or `crypto.randomUUID()`.

### 7. ChatPage refactor (enables Session 5)
Split `ChatPage.vue` into focused components under `src/components/chat/` — suggested: `ChatPanel.vue` (messages + composer + streaming), `ConversationHistory.vue`, `PdfViewerPane.vue` (page image viewer: keep the existing request-id staleness guard, objectURL revocation, error+retry — that code is solid), keeping tree sidebar + upload + divider logic in ChatPage or extracted verbatim. Pure restructuring beyond your feature work — behavior identical.

## Migration rule

Prefer **zero** migrations. If (and only if) the Conversation model truly lacks a needed `title` column, add exactly one migration with `down_revision = "c3d8e1f29a47"`; the plan re-chains heads at merge time. Verify `alembic upgrade head` on a fresh scratch DB if you add one.

## Testing requirements

- Backend (`backend/tests/`, real-Postgres infra per `parallel-plan/TESTING.md`): conversation ownership matrix (owner 200 / other-user 404 for detail, continue, delete, rename), conversation CRUD, auto-titling, page_number bounds → 422, streaming endpoint smoke (consume the SSE response in-test with a mocked LLM client — mock at the `llm_client` boundary so no real Gemini calls).
- Manual browser verification (mandatory): run backend (`uvicorn`) + `npm run dev` with a real Gemini key; verify streaming renders progressively, abort works, history panel lists/loads/renames/deletes, "Ask about this page" answers about the visible page, the XSS filename test is inert, refresh restores the last conversation.
- `pytest` green, `npm run build` + type-check green.

## Definition of done

- All 7 task groups implemented; SSE protocol documented in code comments near the endpoint.
- Tests + builds green; manual browser pass done (or explicitly reported as blocked with reason — e.g. no Gemini key available).
- Work committed to `feat/chat-experience` in logical commits. Do not merge to `main`; do not push to any remote.

## Final report

List: endpoints added/changed (with the SSE event protocol), IDOR fixes verified by tests, new components/store, migration (if any) filename, decisions made, and anything Session 5 (frontend polish) or Session 6 (integration) must know — especially the final component layout of the former ChatPage monolith.
