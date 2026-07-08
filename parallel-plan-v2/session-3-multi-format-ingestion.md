# Session 3 — Multi-format ingestion & upload UX

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths; **read** `parallel-plan-v2/DECISIONS.md`
(esp. D2 visibility, D7 formats) + `parallel-plan-v2/CONTRACTS.md` (C5) + `parallel-plan/TESTING.md`
+ `parallel-plan/INGESTION-API.md` first.

> **Precondition:** Session 0 merged to `main` — `documents.file_type` column + `FileType`
> constants exist, publishing is open. Branch from that `main`. If `documents.file_type` is missing,
> STOP and report. **No migrations** (the column already exists).

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-formats -b feat/multi-format-ingestion main
```
Work exclusively in the `-wt-formats` worktree. You need the DB + a Gemini key for full ingestion
verification; if no key, verify everything except live image/PDF chunking and report it.

## Verified facts (trust)
- Upload `backend/app/api/v1/routers/documents.py:142-253` (`upload_document`): access + key +
  `ensure_can_set_global`(177, now owner-allowed) checks; extension check **`.pdf` only** (184-185);
  stored as `UPLOAD_DIR/{subject_id}/{uuid4().hex}.pdf` (189-191); `_stream_upload_to_disk`(49-95)
  streams 1 MiB chunks, first chunk must start `%PDF-` (`_PDF_MAGIC` line 44, checked 74-76 → 422),
  size>limit → 413, empty → 422; PyMuPDF page-count(198-202) → 422/413; inserts `Document(PENDING)`
  then enqueues with the caller's decrypted key (242). `UPLOAD_DIR = backend/app/static/uploads`.
- Serving: `GET /documents/{id}/file`(381) → `FileResponse application/pdf`; `GET /documents/{id}/
  pages/{n}/image`(401) → PNG via `PdfRenderer`, 400 if page out of `[0,total_pages)`.
- Ingestion `backend/app/services/ingestion/`: `pipeline.py IngestionPipeline.__init__`(80-93,
  already parameterized `renderer=/chunker=/embedder=`), `ingest_document`(95): `get_page_count`
  → PROCESSING → per-page concurrent render+`chunker.extract_chunks`+`embed_batch`+
  `_insert_page_chunks` (search_vector via `to_tsvector('simple', ...)`), `_finalize`(280, FAIL if
  >20% pages fail). `PdfRenderer` (`pdf_renderer.py`, PyMuPDF 200 DPI) is the only PDF dependency.
  `VisionChunker` (`vision_chunker.py`): `_call_vision`(191) builds
  `types.Part.from_bytes(data=..., mime_type="image/png")` at **line 200 (hardcoded PNG — must be
  parameterized)**; retries via tenacity; JSON schema output. `embedder.py GeminiEmbedder.embed_batch
  (texts, api_key)`. Queue `queue.py` (in-process asyncio, recovery on startup).
- `DocumentChunk` (`models/document_chunk.py`): `page_number` **NOT NULL**(13), `chunk_type`(16,
  default text), `embedding Vector(1024)`, `search_vector TSVECTOR`.
- Visibility `backend/app/services/access.py`: `subject_accessible`(47-55), `document_accessible`
  (58-74, `D.is_global` short-circuits true), `require_document_access`(136), `require_user_gemini_
  key`(228). Retriever `agents/rag_chat/retriever.py HybridRetriever.search(..., api_key)` filters
  by `subject_id` + optional `document_ids`. Agent `agents/rag_chat/agent.py` builds the
  `document_ids` (folder subtree) and calls `retriever.search`.
- Frontend upload today lives in `ChatPage.vue` (session-wide `uploadIsGlobal` checkbox + "New
  uploads visible to everyone" copy at ~530-550; multi-PDF sequential upload `onFileSelected`
  260-314) → `materials.uploadDocument`(materials.ts:244) → `documentsApi.upload`(services.ts:164,
  multipart `file`+`is_global`+`folder_id`). Status chip `components/chat/DocumentStatusChip.vue`;
  poll in `materials.ts` (2s). Viewer `components/chat/PdfViewerPane.vue` (authed blob object-URL,
  page image fetch, staleness guard). `DocumentInfo` type in `types/index.ts:68-89`.

## File ownership
**Backend:** `backend/app/api/v1/routers/documents.py` (upload validation + serving media types),
`backend/app/services/ingestion/**` (new format strategies: a `text_loader.py`/`image` path, and
`pipeline.py`/`vision_chunker.py` mime parameterization; a small factory selecting strategy by
`file_type`), `backend/app/services/access.py` (add `visible_document_ids` + tighten
`list_documents`/retriever candidate set for per-doc visibility), `backend/app/api/v1/routers/
subjects.py`?? (NO — leave to S2; if `list_documents` lives in `documents.py`, it's yours),
`backend/app/schemas/document.py` (add `file_type`), `backend/app/services/agents/rag_chat/
retriever.py` + `agent.py` (pass visibility-filtered `document_ids`), `backend/app/models/
document.py` (only if you need a helper on `FileType` — the column exists).
**Frontend:** new `frontend/src/components/chat/UploadModal.vue` (the explicit public/private
upload dialog, built on `AppModal`), the upload wiring in `ChatPage.vue` (replace the checkbox +
notice — coordinate: Session 4 redesigns chat *after* you; keep your upload changes cohesive and
leave a clear `UploadModal` component S4 can mount), `frontend/src/components/chat/PdfViewerPane.vue`
→ generalize into a document viewer that also renders image/markdown/text (or add sibling
`DocumentViewer.vue`), `documentsApi`/`DocumentInfo` regions in `services.ts`/`types/index.ts`.
**Do NOT** touch auth, library page, study, or the chat message/streaming components.

## Tasks

### 1. Backend: accept & ingest PDF/MD/TXT/images (DECISIONS D7, CONTRACTS C5)
- Extend upload validation: map extension → `file_type`; parameterize magic-byte checks (pdf/png/
  jpg/webp; text/markdown → UTF-8 decodability, else 422); preserve the real extension in the stored
  uuid filename; skip PyMuPDF page-count for non-pdf (`total_pages=page_count=1`). Set
  `Document.file_type`.
- Format strategies: keep PDF path unchanged. Add a **text/markdown loader** (read file → chunk by
  markdown headings / paragraph+size for txt; `chunk_type='text'`, `page_number=0`,
  `section_title` from headings) that bypasses `PdfRenderer`/`VisionChunker` and embeds directly.
  Add an **image path** feeding raw bytes to `VisionChunker` with the correct mime (parameterize
  `vision_chunker.py:200`), `page_number=0`, `total_pages=1`. Select the strategy by `file_type`
  (inject into `IngestionPipeline` via its existing `renderer=/chunker=` params, or a small
  `build_pipeline_for(file_type, api_key)` factory). `_finalize`'s page-failure ratio still applies
  (a 1-"page" doc fails wholesale if its single unit fails — acceptable).
- Serving: `serve_document_file` media type per `file_type`; `serve_page_image` → 400 for non-pdf.

### 2. Backend: per-document visibility in public spaces (DECISIONS D2, CONTRACTS C5)
- Add `visible_document_ids(session, subject, user)` (or a reusable filter) enforcing: owner sees
  all; members see all; non-member/non-owner of a public space sees only `is_global=true` docs.
- Apply it in `list_documents` (the requester's document list) AND in the RAG retrieval candidate
  set (pass the filtered ids into `HybridRetriever.search` from `agent.py`), so a community member
  chatting a public space never lists or retrieves an "Only me" document. Keep `document_accessible`
  (by-id) behavior for direct fetches of a user's own/global docs.
- Upload `is_global` semantics: force `False` when the parent space is private; honor the chosen
  value when public. Tests: a second user (member vs non-member) sees the right subset; retrieval
  excludes private docs for a non-member.

### 3. Frontend: `UploadModal` with explicit public/private (Part 3 of the request, DECISIONS D2)
- Build `UploadModal.vue` on `AppModal`: drag-drop + file picker accepting the new types; a list of
  selected files with per-file progress (reuse the sequential-upload pattern from `ChatPage.
  onFileSelected`); and — **only when the target space is public** — a clear **visibility choice**
  ("Only me" default / "Shared with everyone") with plain-language help. In a private space, show a
  note that materials are private to the space. Emits results so the tree refreshes + polling starts.
- Replace the current session-wide `uploadIsGlobal` checkbox and the "New uploads visible to
  everyone" / "Processing runs in the background" notice in `ChatPage.vue` with this modal, launched
  from the existing upload entry points. (Session 4 will re-home the launcher into an "Add material"
  CTA — keep the modal self-contained so S4 just mounts it.)
- Fix the misleading 403 handling: distinguish "missing Gemini key" from "no permission" by the
  error `detail` (today every 403 shows the key banner).

### 4. Frontend: multi-format viewer
Generalize `PdfViewerPane.vue` (or add `DocumentViewer.vue`) to render by `file_type`: pdf as today;
image → authed-blob `<img>`; markdown → rendered (reuse a markdown renderer) via authed-blob text;
text → preformatted authed-blob text. "Ask about this page" stays PDF-only. Add `file_type` to
`DocumentInfo`.

## Verification
Backend `pytest` green incl. new tests: upload accepts each type + rejects bad magic/mismatched
ext; a txt/md doc ingests to chunks with `page_number=0`; per-doc visibility filtering
(list + retrieval). Frontend `npm run build` + `npm run test:unit` green; Vitest for `UploadModal`
(visibility control visibility, per-file progress) + viewer type switch. Manually if a Gemini key
is available: upload a .md, .txt, and .png and confirm they reach `completed` and render + are
chattable; else report the gap.

## Definition of done
Multi-format upload+ingest+serve+view working with per-doc visibility enforced in listing AND
retrieval; explicit public/private upload modal; builds/tests green. Commit to
`feat/multi-format-ingestion`; no merge; no push.

## Final report
Exact `access.py` changes (S1/S2 don't touch it, but Session 6 must know the new visibility rule),
new ingestion files/factory, `documents.py` + serving changes, `services.ts`/`types` edits, the
`UploadModal` component API (Session 4 mounts it), CONTRACTS deviations, and verification gaps.
