"""Documents API router — upload, list, serve PDFs/page images (auth-protected)."""

import asyncio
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
from app.models.document import Document, IngestionStatus
from app.models.folder import Folder
from app.schemas.document import (
    DocumentListResponse,
    DocumentMoveRequest,
    DocumentResponse,
    IngestionStatusResponse,
)
from app.services.access import (
    require_document_access,
    require_document_owner,
    require_subject_access,
    require_user_gemini_key,
)
from app.services.ingestion.pdf_renderer import PdfRenderer
from app.services.ingestion.pipeline import (
    count_document_chunks,
    delete_document_chunks,
)
from app.services.ingestion.queue import get_ingestion_queue

logger = logging.getLogger(__name__)
router = APIRouter()

UPLOAD_DIR = Path(__file__).resolve().parents[3] / "static" / "uploads"

#: PDF magic bytes — first 5 bytes of a valid PDF are ``%PDF-``.
_PDF_MAGIC = b"%PDF-"
#: Size of chunks read while streaming an upload to disk.
_UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MiB


async def _stream_upload_to_disk(
    file: UploadFile, dest: Path, max_bytes: int
) -> None:
    """Stream ``file`` to ``dest`` in chunks, enforcing a size cap and PDF magic.

    Raises ``HTTPException`` (413 oversize / 422 not-a-PDF) *before* buffering
    the whole file. Runs the blocking disk writes in a worker thread so the
    event loop is never blocked. On any failure the partial file is removed.
    """

    def _validate_header(header: bytes) -> None:
        if not header.startswith(_PDF_MAGIC):
            raise HTTPException(
                status_code=422,
                detail="File content is not a valid PDF (missing %PDF- header)",
            )

    total = 0
    first_chunk = True
    handle = await asyncio.to_thread(open, dest, "wb")
    try:
        while True:
            chunk = await file.read(_UPLOAD_CHUNK_SIZE)
            if not chunk:
                break
            if first_chunk:
                _validate_header(chunk[: len(_PDF_MAGIC)])
                first_chunk = False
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
            # Empty upload never hit the header check.
            raise HTTPException(status_code=422, detail="Uploaded file is empty")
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
    """List all documents for an accessible subject."""
    await require_subject_access(session, subject_id=subject_id, user=user)

    result = await session.execute(
        select(Document)
        .where(Document.subject_id == subject_id)
        .order_by(Document.uploaded_at.desc())
    )
    docs = result.scalars().all()
    return DocumentListResponse(
        documents=[DocumentResponse.model_validate(d) for d in docs]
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
    Upload a PDF and queue it for background ingestion.

    Requires the subject to be accessible AND the caller to have a Gemini key.
    Returns **202 Accepted** with the created ``DocumentResponse`` (status
    ``pending``) immediately; the render -> vision chunk -> embed -> store
    pipeline runs in a background worker. Poll ``GET /documents/{id}/status``.
    Optionally drops the file directly into ``folder_id`` (must be same-subject).

    Hardening: the client filename is never used for storage (a ``uuid4`` name is
    used, killing path traversal and same-name overwrites); content is validated
    by extension AND ``%PDF-`` magic bytes; size is capped mid-stream
    (``MAX_UPLOAD_SIZE_MB``) and page count after opening (``MAX_PDF_PAGES``).
    """
    settings = get_settings()

    # Enforce subject access and per-user Gemini key before doing any work.
    await require_subject_access(session, subject_id=subject_id, user=user)
    user_api_key = require_user_gemini_key(user)

    # MERGE-NOTE: replace with access.ensure_can_set_global(user, is_global) once
    # Session 1 merges. Enforce the same rule inline here: only admins may set
    # a document global. `is_admin` may not exist on the User model yet on this
    # branch, so we read it defensively.
    if is_global and not bool(getattr(user, "is_admin", False)):
        raise HTTPException(
            status_code=403,
            detail="Only administrators can mark a document as global",
        )

    if folder_id is not None:
        await _require_folder_in_subject(
            session, folder_id=folder_id, subject_id=subject_id
        )

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted")

    # Store under a random uuid name — NEVER the client filename. This kills the
    # path-traversal vector AND the silent same-name overwrite/shared-file bug.
    subject_dir = UPLOAD_DIR / str(subject_id)
    subject_dir.mkdir(parents=True, exist_ok=True)
    stored_path = subject_dir / f"{uuid.uuid4().hex}.pdf"

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    # Streams to disk with size + magic-byte checks; cleans up on failure.
    await _stream_upload_to_disk(file, stored_path, max_bytes)

    # Validate page count by opening with PyMuPDF (offloaded — blocking C call).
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

    logger.info("Saved PDF to %s (%d pages)", stored_path, page_count)

    # Create the pending Document (display name = original filename), commit,
    # then enqueue. If enqueue fails, roll back and delete the file (no orphans).
    document = Document(
        subject_id=subject_id,
        folder_id=folder_id,
        filename=file.filename,
        file_path=str(stored_path),
        total_pages=page_count,
        page_count=page_count,
        owner_id=user.id,
        is_global=is_global,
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

    return DocumentResponse.model_validate(document)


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

    return DocumentResponse.model_validate(document)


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

    return DocumentResponse.model_validate(document)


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


@router.get("/documents/{document_id}/file")
async def serve_document_file(
    document_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Serve the raw PDF file for the frontend PDF viewer (document access required)."""
    document = await require_document_access(session, document_id, user)

    file_path = Path(document.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")

    return FileResponse(
        path=str(file_path),
        media_type="application/pdf",
        filename=document.filename,
    )


@router.get("/documents/{document_id}/pages/{page_number}/image")
async def serve_page_image(
    document_id: int,
    page_number: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Serve a single PDF page rendered as PNG (document access required)."""
    document = await require_document_access(session, document_id, user)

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

    # Delete file from disk
    file_path = Path(document.file_path)
    if file_path.exists():
        file_path.unlink()

    await session.delete(document)
    await session.commit()
