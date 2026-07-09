"""Documents API router — upload, list, serve PDFs/page images (auth-protected)."""

import asyncio
import codecs
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.db.session import get_session
from app.models.document import Document, FileType, IngestionStatus
from app.models.folder import Folder
from app.models.user import User
from app.schemas.document import (
    DocumentListResponse,
    DocumentMoveRequest,
    DocumentResponse,
    IngestionStatusResponse,
)
from app.schemas.user import UserRef
from app.services.access import (
    ensure_can_set_global,
    require_document_access,
    require_document_fetch_access,
    require_document_owner,
    require_subject_access,
    require_user_gemini_key,
    visible_document_ids,
)
from app.services.activity import record_activity
from app.services.ingestion.pdf_renderer import PdfRenderer
from app.services.ingestion.pipeline import (
    count_document_chunks,
    delete_document_chunks,
)
from app.services.ingestion.queue import get_ingestion_queue
from app.services.ingestion.strategies import image_mime_for_path

logger = logging.getLogger(__name__)
router = APIRouter()

UPLOAD_DIR = Path(__file__).resolve().parents[3] / "static" / "uploads"

#: Size of chunks read while streaming an upload to disk.
_UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MiB

#: Accepted upload extension (lower-case) -> ``FileType`` (DECISIONS D7 / C5).
_EXT_TO_FILE_TYPE = {
    ".pdf": FileType.PDF,
    ".md": FileType.MARKDOWN,
    ".markdown": FileType.MARKDOWN,
    ".txt": FileType.TEXT,
    ".png": FileType.IMAGE,
    ".jpg": FileType.IMAGE,
    ".jpeg": FileType.IMAGE,
    ".webp": FileType.IMAGE,
}

_UNSUPPORTED_TYPE_DETAIL = (
    "Unsupported file type. Allowed: PDF, Markdown, TXT, PNG, JPG, WebP"
)

#: Per-format leading magic bytes for binary uploads. Text/markdown are absent
#: here — they are validated by UTF-8 decodability instead (see below).
_PDF_MAGIC = b"%PDF-"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"


def _document_response(doc: Document, uploader: User | None) -> DocumentResponse:
    """Build a DocumentResponse, attaching the uploader as a UserRef (C4).

    ``uploader`` is the user joined from ``documents.owner_id`` (which IS the
    uploader — DECISIONS D5); ``None`` when the owner row was deleted, so the UI
    renders "Unknown".
    """
    data = DocumentResponse.model_validate(doc)
    data.uploaded_by = UserRef.model_validate(uploader) if uploader is not None else None
    return data


async def _document_response_with_owner(
    session: AsyncSession, doc: Document
) -> DocumentResponse:
    """DocumentResponse for a single doc, loading its uploader for ``uploaded_by``."""
    uploader: User | None = None
    if doc.owner_id is not None:
        uploader = (
            await session.execute(select(User).where(User.id == doc.owner_id))
        ).scalar_one_or_none()
    return _document_response(doc, uploader)


def _magic_ok(ext: str, header: bytes) -> bool:
    """Return True if ``header`` matches the magic bytes expected for ``ext``."""
    if ext == ".pdf":
        return header.startswith(_PDF_MAGIC)
    if ext == ".png":
        return header.startswith(_PNG_MAGIC)
    if ext in (".jpg", ".jpeg"):
        return header.startswith(_JPEG_MAGIC)
    if ext == ".webp":
        # RIFF container tagged WEBP: "RIFF" <4-byte size> "WEBP".
        return header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    return False


async def _stream_upload_to_disk(
    file: UploadFile, dest: Path, max_bytes: int, *, ext: str, file_type: str
) -> None:
    """Stream ``file`` to ``dest`` in chunks, enforcing size + per-format content.

    Validation is parameterized by ``file_type``/``ext``:
    - binary formats (pdf, png, jpg/jpeg, webp) must start with their magic
      bytes (checked on the first chunk) -> 422 on mismatch;
    - text/markdown carry no magic, so the byte stream must decode as UTF-8
      (checked incrementally across chunk boundaries) -> 422 on invalid UTF-8.

    Raises ``HTTPException`` (413 oversize / 422 bad content / 422 empty) as soon
    as the condition is detected, *before* buffering the whole file. Blocking
    disk writes run in a worker thread so the event loop is never blocked. On any
    failure the partial file is removed.
    """
    is_text = file_type in (FileType.TEXT, FileType.MARKDOWN)
    # Incremental UTF-8 decoder tolerates multi-byte chars split across chunks.
    decoder = codecs.getincrementaldecoder("utf-8")() if is_text else None

    total = 0
    first_chunk = True
    handle = await asyncio.to_thread(open, dest, "wb")
    try:
        while True:
            chunk = await file.read(_UPLOAD_CHUNK_SIZE)
            if not chunk:
                break
            if first_chunk and not is_text and not _magic_ok(ext, chunk):
                raise HTTPException(
                    status_code=422,
                    detail="File content does not match its extension",
                )
            first_chunk = False
            if decoder is not None:
                try:
                    decoder.decode(chunk)
                except UnicodeDecodeError:
                    raise HTTPException(
                        status_code=422,
                        detail="Text file is not valid UTF-8",
                    )
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=(
                        f"File exceeds the maximum upload size of "
                        f"{max_bytes // (1024 * 1024)} MB"
                    ),
                )
            await asyncio.to_thread(handle.write, chunk)
        if first_chunk:
            # Empty upload never hit the content check.
            raise HTTPException(status_code=422, detail="Uploaded file is empty")
        if decoder is not None:
            # Flush: a trailing truncated multi-byte sequence is invalid UTF-8.
            try:
                decoder.decode(b"", final=True)
            except UnicodeDecodeError:
                raise HTTPException(
                    status_code=422, detail="Text file is not valid UTF-8"
                )
    except BaseException:
        await asyncio.to_thread(handle.close)
        _safe_unlink(dest)
        raise
    else:
        await asyncio.to_thread(handle.close)


def _safe_unlink(path: Path) -> None:
    """Delete a file if it exists, ignoring errors (orphan cleanup)."""
    try:
        if path.exists():
            path.unlink()
    except OSError:  # pragma: no cover - best-effort cleanup
        logger.warning("Could not remove file %s", path)


async def _probe_pdf_page_count(stored_path: Path, settings) -> int:
    """Open a stored PDF with PyMuPDF and return its page count (PDF-only).

    Enforces ``1 <= pages <= MAX_PDF_PAGES``; on a corrupt/unreadable or
    out-of-range PDF it removes the stored file and raises 422/413. Offloaded to
    a worker thread (PyMuPDF is a blocking C call).
    """
    renderer = PdfRenderer()
    try:
        page_count = await asyncio.to_thread(
            renderer.get_page_count, str(stored_path)
        )
    except Exception:  # noqa: BLE001 - corrupt/unreadable PDF
        _safe_unlink(stored_path)
        raise HTTPException(
            status_code=422, detail="Could not read the PDF (file may be corrupt)"
        )
    if page_count < 1:
        _safe_unlink(stored_path)
        raise HTTPException(status_code=422, detail="PDF has no pages")
    if page_count > settings.max_pdf_pages:
        _safe_unlink(stored_path)
        raise HTTPException(
            status_code=413,
            detail=(
                f"PDF has {page_count} pages, exceeding the limit of "
                f"{settings.max_pdf_pages}"
            ),
        )
    return page_count


async def _require_folder_in_subject(
    session: AsyncSession, *, folder_id: int, subject_id: int
) -> None:
    """Validate that ``folder_id`` exists and belongs to ``subject_id`` (else 400)."""
    result = await session.execute(select(Folder).where(Folder.id == folder_id))
    folder = result.scalar_one_or_none()
    if folder is None:
        raise HTTPException(status_code=400, detail="Folder not found")
    if folder.subject_id != subject_id:
        raise HTTPException(
            status_code=400,
            detail="Target folder must belong to the document's subject",
        )


@router.get("/subjects/{subject_id}/documents", response_model=DocumentListResponse)
async def list_documents(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """List documents for an accessible subject, filtered by per-doc visibility.

    Owners/members see every document; a community member browsing a *public*
    space sees only its ``is_global`` ("Shared") documents — never another
    user's "Only me" materials (DECISIONS D2 / CONTRACTS C5).
    """
    subject = await require_subject_access(session, subject_id=subject_id, user=user)

    # Single joined query: each document + its uploader (owner_id -> users), so
    # ``uploaded_by`` is populated without an N+1 (CONTRACTS C4). Outer join keeps
    # a document whose owner was deleted (uploader -> None -> "Unknown").
    result = await session.execute(
        select(Document, User)
        .outerjoin(User, User.id == Document.owner_id)
        .where(Document.subject_id == subject_id)
        .order_by(Document.uploaded_at.desc())
    )
    rows = result.all()

    # None => no restriction (owner/member); a list => only those ids are visible.
    allowed = await visible_document_ids(session, subject, user.id)
    if allowed is not None:
        allowed_set = set(allowed)
        rows = [(doc, uploader) for doc, uploader in rows if doc.id in allowed_set]

    return DocumentListResponse(
        documents=[_document_response(doc, uploader) for doc, uploader in rows]
    )


@router.post(
    "/subjects/{subject_id}/documents",
    response_model=DocumentResponse,
    status_code=202,
)
async def upload_document(
    subject_id: int,
    user: CurrentUser,
    file: UploadFile = File(...),
    is_global: bool = Form(False),
    folder_id: int | None = Form(None),
    session: AsyncSession = Depends(get_session),
):
    """
    Upload a document (PDF, Markdown, TXT, or image) and queue it for ingestion.

    Requires the subject to be accessible AND the caller to have a Gemini key.
    Returns **202 Accepted** with the created ``DocumentResponse`` (status
    ``pending``) immediately; the per-format ingestion pipeline runs in a
    background worker. Poll ``GET /documents/{id}/status``. Optionally drops the
    file directly into ``folder_id`` (must be same-subject).

    Accepted extensions map to a ``file_type`` (DECISIONS D7): ``.pdf`` -> pdf;
    ``.md``/``.markdown`` -> markdown; ``.txt`` -> text; ``.png``/``.jpg``/
    ``.jpeg``/``.webp`` -> image. Unknown -> 400.

    ``is_global`` is honored ONLY when the parent space is public; in a private
    space it is forced ``False`` (per-document visibility, DECISIONS D2).

    Hardening: the client filename is never used for storage (a ``uuid4`` name +
    the real extension is used, killing path traversal and same-name overwrites);
    content is validated by extension AND per-format magic bytes (text/markdown
    by UTF-8 decodability); size is capped mid-stream (``MAX_UPLOAD_SIZE_MB``) and
    PDF page count after opening (``MAX_PDF_PAGES``; non-PDFs are a single unit).
    """
    settings = get_settings()

    # Enforce subject access and per-user Gemini key before doing any work.
    subject = await require_subject_access(session, subject_id=subject_id, user=user)
    user_api_key = require_user_gemini_key(user)

    # Per-document visibility (DECISIONS D2): only honor is_global inside a PUBLIC
    # space; in a private space every document is private, so force it False.
    effective_is_global = bool(is_global) and bool(subject.is_global)
    # Publishing is open to any owner (ensure_can_set_global is a no-op now, but
    # kept as the single documented publish gate for future moderation).
    ensure_can_set_global(user, effective_is_global)

    if folder_id is not None:
        await _require_folder_in_subject(
            session, folder_id=folder_id, subject_id=subject_id
        )

    # Map the extension (case-insensitive) -> file_type; unknown -> 400.
    if not file.filename:
        raise HTTPException(status_code=400, detail=_UNSUPPORTED_TYPE_DETAIL)
    ext = Path(file.filename).suffix.lower()
    file_type = _EXT_TO_FILE_TYPE.get(ext)
    if file_type is None:
        raise HTTPException(status_code=400, detail=_UNSUPPORTED_TYPE_DETAIL)

    # Store under a random uuid name — NEVER the client filename (kills path
    # traversal + same-name overwrite) — but PRESERVE the real extension so the
    # ingester + file server can key off it.
    subject_dir = UPLOAD_DIR / str(subject_id)
    subject_dir.mkdir(parents=True, exist_ok=True)
    stored_path = subject_dir / f"{uuid.uuid4().hex}{ext}"

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    # Streams to disk with size + per-format content checks; cleans up on failure.
    await _stream_upload_to_disk(
        file, stored_path, max_bytes, ext=ext, file_type=file_type
    )

    # PDFs are probed for their page count (bounded by MAX_PDF_PAGES); every other
    # format is a single non-paginated unit (total_pages = page_count = 1).
    if file_type == FileType.PDF:
        page_count = await _probe_pdf_page_count(stored_path, settings)
    else:
        page_count = 1

    logger.info(
        "Saved %s document to %s (%d unit(s))", file_type, stored_path, page_count
    )

    # Create the pending Document (display name = original filename), commit,
    # then enqueue. If enqueue fails, roll back and delete the file (no orphans).
    document = Document(
        subject_id=subject_id,
        folder_id=folder_id,
        filename=file.filename,
        file_path=str(stored_path),
        file_type=file_type,
        total_pages=page_count,
        page_count=page_count,
        owner_id=user.id,
        is_global=effective_is_global,
        status=IngestionStatus.PENDING,
        pages_processed=0,
    )
    session.add(document)
    await session.commit()
    await session.refresh(document)

    try:
        await get_ingestion_queue().enqueue(document.id, api_key=user_api_key)
    except Exception:  # noqa: BLE001 - queue down: undo the row + file
        logger.exception("Failed to enqueue document %s", document.id)
        await session.delete(document)
        await session.commit()
        _safe_unlink(stored_path)
        raise HTTPException(
            status_code=503,
            detail="Ingestion service unavailable; please retry the upload",
        )

    # Record the upload only on true success (after the row is committed AND the
    # ingestion job is enqueued), so a rolled-back upload leaves no event (C5).
    # Best-effort: a recording failure never fails the already-accepted upload.
    await record_activity(
        session,
        subject_id=subject_id,
        actor_user_id=user.id,
        event_type="document_uploaded",
        payload={"document_id": document.id, "filename": document.filename},
    )
    await session.commit()

    # The uploader is the current user (owner_id == user.id was set above).
    return _document_response(document, user)


@router.patch("/documents/{document_id}", response_model=DocumentResponse)
async def move_document(
    document_id: int,
    data: DocumentMoveRequest,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Move a document into a folder (or to root with ``folder_id: null``).

    Requires access to the document's subject. The move stays within the same
    subject: a non-null target folder must belong to that subject (else 400).
    """
    document = await require_document_access(session, document_id, user)

    if data.folder_id is not None:
        await _require_folder_in_subject(
            session, folder_id=data.folder_id, subject_id=document.subject_id
        )

    document.folder_id = data.folder_id
    await session.commit()
    await session.refresh(document)

    return await _document_response_with_owner(session, document)


@router.get(
    "/documents/{document_id}/status", response_model=IngestionStatusResponse
)
async def get_document_status(
    document_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Return live ingestion status/progress for a document (read access required).

    Poll this (recommended every ~2s) while ``status`` is ``pending`` or
    ``processing``. ``total_chunks`` reflects chunks stored so far.
    """
    document = await require_document_access(session, document_id, user)
    total_chunks = await count_document_chunks(session, document_id)

    return IngestionStatusResponse(
        document_id=document.id,
        filename=document.filename,
        status=document.status,
        page_count=document.page_count,
        pages_processed=document.pages_processed,
        total_chunks=total_chunks,
        error_message=document.error_message,
        ingested_at=document.ingested_at,
    )


@router.post(
    "/documents/{document_id}/reingest",
    response_model=DocumentResponse,
    status_code=202,
)
async def reingest_document(
    document_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Re-run ingestion for a document. Owner (or admin) only.

    Allowed only when the document is in a terminal state (``completed`` or
    ``failed``); returns **409** if ingestion is currently ``pending`` or
    ``processing``. Deletes existing chunks, resets status/progress to
    ``pending``, and re-enqueues. The caller's Gemini key is used.
    """
    # Owner-or-admin. require_document_owner raises 403 for non-owners; allow
    # admins through defensively (the User.is_admin flag arrives with Session 1).
    document = await _require_document_owner_or_admin(session, document_id, user)
    user_api_key = require_user_gemini_key(user)

    if document.status in IngestionStatus.ACTIVE:
        raise HTTPException(
            status_code=409,
            detail=(
                "Document is currently being ingested; wait for it to finish "
                "before re-ingesting"
            ),
        )

    # Reset: drop existing chunks and clear progress back to pending.
    await delete_document_chunks(session, document_id)
    document.status = IngestionStatus.PENDING
    document.pages_processed = 0
    document.error_message = None
    document.ingested_at = None
    await session.commit()
    await session.refresh(document)

    try:
        await get_ingestion_queue().enqueue(document.id, api_key=user_api_key)
    except Exception:  # noqa: BLE001 - queue down: surface as unavailable
        logger.exception("Failed to enqueue document %s for re-ingest", document.id)
        document.status = IngestionStatus.FAILED
        document.error_message = "Ingestion service unavailable"
        await session.commit()
        raise HTTPException(
            status_code=503,
            detail="Ingestion service unavailable; please retry",
        )

    return await _document_response_with_owner(session, document)


async def _require_document_owner_or_admin(
    session: AsyncSession, document_id: int, user: CurrentUser
) -> Document:
    """Load a document requiring the caller be its owner OR an admin (else 403/404)."""
    from app.services.access import get_document_or_404

    document = await get_document_or_404(session, document_id)
    is_admin = bool(getattr(user, "is_admin", False))
    if document.owner_id != user.id and not is_admin:
        raise HTTPException(
            status_code=403,
            detail="Only the document owner or an administrator can re-ingest it",
        )
    return document


def _media_type_for(document: Document) -> str:
    """Response ``media_type`` for serving a document's raw file, by file_type.

    Text/markdown carry an explicit UTF-8 charset so the viewer decodes them
    correctly; images use their real mime (png/jpeg/webp); PDFs and any unknown
    type fall back to ``application/pdf``.
    """
    ft = document.file_type
    if ft == FileType.MARKDOWN:
        return "text/markdown; charset=utf-8"
    if ft == FileType.TEXT:
        return "text/plain; charset=utf-8"
    if ft == FileType.IMAGE:
        return image_mime_for_path(document.file_path)
    return "application/pdf"


@router.get("/documents/{document_id}/file")
async def serve_document_file(
    document_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Serve a document's raw file for the frontend viewer (access required).

    ``media_type`` is derived from the document's ``file_type`` (pdf / markdown /
    text / image). Served **inline** (not an attachment) so the viewer can render
    it in place; the frontend fetches it as an authenticated blob regardless.

    Uses ``require_document_fetch_access`` (not plain ``require_document_access``)
    so a non-owner/non-member browsing a public space cannot pull an "Only me"
    document's raw bytes by id — it 404s (CONTRACTS C5 direct-fetch IDOR fix).
    """
    document = await require_document_fetch_access(session, document_id, user)

    file_path = Path(document.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")

    return FileResponse(
        path=str(file_path),
        media_type=_media_type_for(document),
        filename=document.filename,
        content_disposition_type="inline",
    )


@router.get("/documents/{document_id}/pages/{page_number}/image")
async def serve_page_image(
    document_id: int,
    page_number: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Serve a single PDF page rendered as PNG (PDF only; access required).

    Page images exist only for PDFs; a non-PDF document returns 400 (the viewer
    renders those formats directly and never calls this endpoint).

    Uses ``require_document_fetch_access`` so an "Only me" document in a public
    space is not reachable by a non-owner/non-member via its page-image URL
    either (404 before any rendering — CONTRACTS C5 direct-fetch IDOR fix).
    """
    document = await require_document_fetch_access(session, document_id, user)

    if document.file_type != FileType.PDF:
        raise HTTPException(
            status_code=400,
            detail="Page images are only available for PDF documents",
        )

    if page_number < 0 or page_number >= document.total_pages:
        raise HTTPException(status_code=400, detail="Invalid page number")

    renderer = PdfRenderer()
    img_bytes = renderer.render_page_to_bytes(document.file_path, page_number)

    return Response(content=img_bytes, media_type="image/png")


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Delete a document and all its chunks. Owner only."""
    document = await require_document_owner(session, document_id, user)

    # Capture the fields the activity event needs BEFORE the row is deleted.
    filename = document.filename
    subject_id = document.subject_id

    # Delete file from disk
    file_path = Path(document.file_path)
    if file_path.exists():
        file_path.unlink()

    await session.delete(document)
    # Record before commit so the event joins the same transaction as the delete
    # (best-effort; never fails the mutation — C5).
    await record_activity(
        session,
        subject_id=subject_id,
        actor_user_id=user.id,
        event_type="document_deleted",
        payload={"filename": filename},
    )
    await session.commit()
