# Session 3 — Ingestion Pipeline Overhaul

You are working on **PaperMind**, a RAG-based study assistant at `C:\Users\pipoj\PycharmProjects\papermind`. Work **autonomously to completion**: do not ask the user questions; make reasonable decisions and list them in your final report. Use absolute Windows paths for all file operations.

## Context

- **Backend** (`backend/`): FastAPI + async SQLAlchemy (asyncpg/Postgres) + pgvector. Ingestion today: `POST` upload endpoint in `app/api/v1/routers/documents.py` saves the PDF to `backend/app/static/uploads/{subject_id}/` then runs the ENTIRE pipeline **synchronously inside the HTTP request** — `app/services/ingestion/pipeline.py`: PyMuPDF renders each page to PNG → `vision_chunker.py` sends each page image to Gemini for structured chunk extraction (sequential, one call per page) → `embedder.py` (local sentence-transformers BAAI/bge-m3, 1024-dim) embeds chunks → rows inserted with vector + tsvector. A 100-page PDF ≈ 100 serial Gemini calls in one request: guaranteed client timeout, and every sync CPU call (PyMuPDF render `pipeline.py:82`, embedding `pipeline.py:91`, `shutil.copyfileobj` `documents.py:110`) **blocks the event loop** — one upload freezes the whole server.
- LLM calls use the uploading user's Gemini API key via `app/services/agents/llm_client.py`. Note: `vision_chunker.py:98` calls the raw client, **bypassing** the existing `_call_with_retry` helper; malformed JSON at `:109` raises and aborts the whole document.
- There is NO ingestion status tracking: `schemas/document.py` has an `IngestionStatusResponse` whose `status` is hardcoded `"completed"`; the `Document` model has no status/progress columns.
- Upload flaws you own: `documents.py:108` uses the client filename verbatim (`file_path = subject_dir / file.filename` — path traversal via `..\..\evil.pdf` on this Windows host); same-name uploads silently overwrite each other's files while both Document rows point at one file (delete of one destroys the other's data, `documents.py:220`); no file-size or page-count limit; content never validated beyond the `.pdf` extension check at `documents.py:102`.
- Alembic head at branch time: `c3d8e1f29a47`. `tenacity` is pinned in requirements (unused — for you).
- Session 0 ran already: tests use real Postgres (read `parallel-plan/TESTING.md`), CI exists. Sessions 1 (security: serving/delete endpoints, `access.py`, admin role) and 2 (chat: `services/agents/**`) run in parallel — their files are off-limits.

## Setup (do this first)

```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-ingestion -b feat/ingestion-overhaul main
```

Work exclusively in `C:\Users\pipoj\PycharmProjects\papermind-wt-ingestion`. Backend venv + tests per `parallel-plan/TESTING.md`.

## File ownership

**You own:** `backend/app/services/ingestion/**`, the **upload + status + re-ingest** endpoints in `backend/app/api/v1/routers/documents.py`, `backend/app/models/document.py` (and chunk model), `backend/app/schemas/document.py`, one new alembic migration, a new worker module (e.g. `backend/app/services/ingestion/queue.py`), startup hook additions in `app/main.py` **limited to** registering the worker start/stop + recovery (keep the diff minimal — Session 1 also edits `main.py`; small additive changes merge fine).

**You must NOT touch:** `services/agents/**` except you MAY call `llm_client` as today (Session 2 owns it — if you need a retry-wrapped vision call, implement the retry on YOUR side with `tenacity` around the existing client surface), `routers/chat.py`, `routers/subjects.py`/`user.py`/`auth.py`, `services/access.py` (call it, don't edit it), the serve/delete endpoints in `documents.py` (Session 1 owns those), anything under `frontend/` (Session 5 builds the status UI against your API).

## Tasks

### 1. Status tracking (model + migration)
Add to `Document`: `status` (enum/string: `pending | processing | completed | failed`), `page_count` (int, nullable), `pages_processed` (int, default 0), `error_message` (text, nullable), `ingested_at` (timestamp, nullable). One alembic migration, `down_revision = "c3d8e1f29a47"`, descriptive name (`add_document_ingestion_status`); existing rows backfill to `completed`. Expose all of it in `DocumentResponse` and make `IngestionStatusResponse` real (status, pages_processed, page_count, error_message).

### 2. Background execution — in-process async worker
Deliberate architecture choice (do not use Celery/Redis): a bounded in-process queue.
- New module `app/services/ingestion/queue.py`: an `asyncio.Queue` + N worker tasks (N=1–2) started on app startup (lifespan), drained gracefully on shutdown. Jobs are `document_id`s; each worker opens its own DB session per job (do NOT reuse request sessions).
- **Startup recovery**: on boot, any document stuck in `processing` or `pending` → mark `failed` with `error_message="interrupted by restart"` (in-process queues don't survive restarts; re-ingest covers recovery).
- Upload endpoint flow becomes: validate → save file → create `Document(status=pending)` → commit → enqueue → return **202** with the `DocumentResponse` immediately.

### 3. Upload hardening (you own this endpoint)
- **Never use the client filename for storage**: store as `{uuid4().hex}.pdf` inside the subject dir; keep the original name only in `Document.filename` (display). Kills path traversal AND the silent-overwrite/shared-file bug in one move.
- Validate: extension AND magic bytes (`%PDF-` header), `MAX_UPLOAD_SIZE_MB` (new setting, default 50, enforce while streaming to disk — reject oversize without buffering it all), and after opening with PyMuPDF a `MAX_PDF_PAGES` (new setting, default 300). Add both to `config.py` + `.env.example`.
- Save with `await asyncio.to_thread(...)` (the `shutil.copyfileobj` at `documents.py:110` currently blocks the loop).
- Authorization: keep existing subject-access checks via `services/access.py`. Session 1 adds an `ensure_can_set_global(user, is_global)` helper there for the `is_global` form field — call it if present on your branch; if it isn't (parallel work), enforce the same rule inline with a `# MERGE-NOTE` comment so Session 6 unifies it.
- On any validation failure or enqueue failure: delete the saved file (no orphans).

### 4. Pipeline rework (`pipeline.py` + `vision_chunker.py`)
- Set `status=processing` + `page_count` at start; update `pages_processed` as pages complete (commit progress periodically — e.g. every page or small batch — so polling sees movement).
- **Parallelize Gemini page calls** with `asyncio.Semaphore` (default 4, setting `INGESTION_CONCURRENCY`); pages render → chunk → collect.
- **Retries**: wrap the vision call with `tenacity` (e.g. 3 attempts, exponential backoff, retry on transient API errors and JSON parse failures — `vision_chunker.py:98` currently bypasses retry entirely and `:109` raises on malformed JSON). Harden JSON parsing (strip code fences, tolerate trailing text).
- **Per-page failure tolerance**: a page that still fails after retries is recorded (page number in a failures list) and skipped. If > 20% of pages fail → whole document `failed` with a summary in `error_message`; otherwise `completed` (note partial failures in `error_message` as a warning).
- **Offload sync CPU work**: PyMuPDF rendering (`pipeline.py:82`) and sentence-transformers embedding (`pipeline.py:91`) via `asyncio.to_thread`; batch-embed chunks rather than one-by-one if not already.
- **Fix wasted work**: `pipeline.py:100` computes `search_text` then discards it (recomputed at `:120`); the tsvector currently updates via a per-chunk UPDATE loop — set it in the INSERT (SQL expression `func.to_tsvector(...)`) or one `UPDATE ... FROM` statement.
- **Atomicity/cleanup**: on terminal failure, delete any partially-inserted chunks for the document and keep the PDF on disk (so re-ingest can retry); status `failed`.

### 5. New endpoints (in `documents.py`)
- `GET /documents/{id}/status` → real `IngestionStatusResponse` (guarded by the existing document-access dependency).
- `POST /documents/{id}/reingest` → owner (or admin) only; allowed when `completed` or `failed`; deletes existing chunks, resets status/progress, re-enqueues. 409 if currently `pending`/`processing`.
- Ensure the per-subject document list includes the new status fields so a tree UI can render chips without N extra calls.

### 6. API contract doc
Write `parallel-plan/INGESTION-API.md`: exact request/response shapes for upload (202 + body), status polling, re-ingest, the status enum + progress semantics, and recommended polling cadence (e.g. 2s while pending/processing). Session 5 builds the UI strictly from this file.

## Migration rule

Exactly one migration, `down_revision = "c3d8e1f29a47"`. Sessions 1 and 4 also add migrations from the same base — the plan re-chains heads into a linear order at merge time; not your problem. Verify `alembic upgrade head` on a fresh scratch DB in your worktree.

## Testing requirements

(Real-Postgres infra per `parallel-plan/TESTING.md`; mock the Gemini vision boundary and, where useful, the embedder — never call real APIs in tests.)
- Upload: 202 + `pending`; stored filename is a uuid (original preserved in response); traversal name `..\..\evil.pdf` neutralized; non-PDF magic bytes → 422; oversize → 413; duplicate display names coexist without file collision.
- Pipeline unit tests: happy path → `completed` with correct `pages_processed`; one page failing after retries → completes with warning; >20% failing → `failed` + chunks cleaned up; progress commits observable mid-run.
- Status endpoint reflects transitions; re-ingest resets and re-enqueues, 409 while processing; startup recovery marks stuck docs failed.
- Concurrency sanity: two documents enqueued → both complete (semaphore respected can be asserted via mock call ordering/counts).
- `pytest` green including pre-existing tests.
- Manual smoke (if a Gemini key + db are available): upload a real small PDF via `curl`/httpx script, poll status to completion, confirm chunks in DB and chat retrieval still works. Report if skipped.

## Definition of done

- Upload returns in <1s regardless of PDF size; ingestion proceeds in background with visible progress; server stays responsive during ingestion (no event-loop blocking calls remain in your files).
- All endpoints + contract doc written; migration verified; new settings in `config.py` + `.env.example` (`MAX_UPLOAD_SIZE_MB`, `MAX_PDF_PAGES`, `INGESTION_CONCURRENCY`).
- Work committed to `feat/ingestion-overhaul` in logical commits. Do not merge to `main`; do not push to any remote.

## Final report

List: new columns/migration filename, worker architecture summary, endpoint contracts (or point to `INGESTION-API.md`), settings added, test coverage, any `# MERGE-NOTE` comments left for Session 6, and the breaking change Session 5 must handle (upload no longer blocks until ingestion completes — the old UI's "await upload then refresh tree" flow shows docs as `pending` until the status UI exists).
