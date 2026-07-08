# Ingestion API Contract (Session 3 → Session 5)

Background ingestion: **upload returns immediately (202)** and the render → vision-chunk → embed → store pipeline runs in an in-process async worker. The frontend must show a status chip and poll until the document reaches a terminal state.

All paths below are prefixed with the API base (`API_V1_PREFIX`, i.e. `/api/v1`). All endpoints require the `Authorization: Bearer <jwt>` header.

## Status enum

`pending → processing → completed | failed`

- `pending` — accepted, queued, worker hasn't started it yet.
- `processing` — worker is rendering/chunking/embedding pages; `pages_processed` climbs.
- `completed` — done; `ingested_at` set. May carry a partial-failure warning in `error_message` (some pages skipped after retries, but ≤ 20% so the doc is usable).
- `failed` — terminal failure; `error_message` explains why. Chunks were cleaned up; the PDF stays on disk so re-ingest can retry. Also set on startup recovery for docs interrupted by a restart (`error_message = "interrupted by restart"`).

## Schemas

**DocumentResponse** (returned by upload, list, move, reingest):
```
{ id, subject_id, folder_id, filename, total_pages, uploaded_at,
  is_global, owner_id,
  status, page_count, pages_processed, error_message, ingested_at }
```

**IngestionStatusResponse** (status endpoint):
```
{ document_id, filename, status, page_count, pages_processed,
  total_chunks, error_message, ingested_at }
```
`page_count` is `null` until the worker opens the PDF. `pages_processed` / `page_count` drive a progress bar. `total_chunks` = chunks stored so far.

## Endpoints

### Upload — `POST /subjects/{subject_id}/documents`
`multipart/form-data`: `file` (the PDF), `is_global` (bool, default false — **admin only**), `folder_id` (int, optional).
- **202** `DocumentResponse` with `status: "pending"` — returned immediately, before ingestion runs.
- Errors: **400** not a `.pdf` / bad folder; **403** no subject access or non-admin setting `is_global`; **413** exceeds `MAX_UPLOAD_SIZE_MB` (50) or `MAX_PDF_PAGES` (300); **422** content isn't a real PDF (magic-byte check) / corrupt / empty; **503** ingestion queue unavailable (nothing persisted).
- Requires the caller to have a Gemini key set (else 403 from `require_user_gemini_key`).

### List — `GET /subjects/{subject_id}/documents`
- **200** `{ documents: DocumentResponse[] }` — each item already carries the status fields, so a tree UI renders chips **without** N extra status calls. Ordered newest-first.

### Status (poll) — `GET /documents/{document_id}/status`
- **200** `IngestionStatusResponse`. Poll every **~2s** while `status` is `pending`/`processing`; stop on `completed`/`failed`. Requires document read access.

### Re-ingest — `POST /documents/{document_id}/reingest`
- **Owner or admin only.** Allowed only from a terminal state (`completed`/`failed`).
- **202** `DocumentResponse` (reset to `pending`, chunks dropped, re-enqueued).
- **409** if currently `pending`/`processing`; **403** non-owner/non-admin; **503** queue down.

### Move — `PATCH /documents/{document_id}`
Body `{ folder_id: int | null }` (null = subject root; a non-null folder must belong to the same subject). **200** `DocumentResponse`, else **400**.

### Serve PDF — `GET /documents/{document_id}/file`  → `application/pdf`
### Serve page PNG — `GET /documents/{document_id}/pages/{page_number}/image`  → `image/png` (0-indexed `page_number`)
### Delete — `DELETE /documents/{document_id}`  → **204** (owner only; removes file + chunks)

## Settings (backend `.env`)
`MAX_UPLOAD_SIZE_MB=50`, `MAX_PDF_PAGES=300`, `INGESTION_CONCURRENCY=4`.

## Breaking change Session 5 MUST handle
Upload no longer blocks until ingestion finishes. The old "await upload → refresh tree" flow now shows the new document as **`pending`**. Build a status chip (pending/processing spinner with `pages_processed`/`page_count`, completed, failed) that **polls `GET /documents/{id}/status` every ~2s** until terminal, plus a **Retry** action wired to the re-ingest endpoint for `failed` docs.
