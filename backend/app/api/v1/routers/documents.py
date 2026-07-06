"""Documents API router — upload, list, serve PDFs/page images (auth-protected)."""

import logging
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.db.session import get_session
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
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
from app.services.ingestion.pipeline import IngestionPipeline

logger = logging.getLogger(__name__)
router = APIRouter()

UPLOAD_DIR = Path(__file__).resolve().parents[3] / "static" / "uploads"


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
    response_model=IngestionStatusResponse,
    status_code=201,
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
    Upload a PDF document to an accessible subject.

    Requires the subject to be accessible AND the caller to have a Gemini key.
    Triggers the full ingestion pipeline: render -> vision chunk -> embed -> store.
    Optionally drops the file directly into ``folder_id`` (must be same-subject).
    """
    # Enforce subject access and per-user Gemini key before doing any work.
    await require_subject_access(session, subject_id=subject_id, user=user)
    user_api_key = require_user_gemini_key(user)

    if folder_id is not None:
        await _require_folder_in_subject(
            session, folder_id=folder_id, subject_id=subject_id
        )

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted")

    # Save file to disk
    subject_dir = UPLOAD_DIR / str(subject_id)
    subject_dir.mkdir(parents=True, exist_ok=True)
    file_path = subject_dir / file.filename

    with open(file_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    logger.info("Saved PDF to %s", file_path)

    # Run ingestion pipeline using the caller's Gemini key.
    pipeline = IngestionPipeline(api_key=user_api_key)
    document = await pipeline.ingest_pdf(
        session=session,
        subject_id=subject_id,
        file_path=str(file_path),
        filename=file.filename,
        owner_id=user.id,
        is_global=is_global,
        folder_id=folder_id,
    )

    # Count chunks
    chunk_count_result = await session.execute(
        select(func.count(DocumentChunk.id)).where(
            DocumentChunk.document_id == document.id
        )
    )
    chunk_count = chunk_count_result.scalar() or 0

    return IngestionStatusResponse(
        document_id=document.id,
        filename=document.filename,
        total_pages=document.total_pages,
        total_chunks=chunk_count,
    )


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
