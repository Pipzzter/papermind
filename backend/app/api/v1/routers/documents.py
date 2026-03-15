"""Documents API router — upload, list, serve PDFs, serve page images."""

import logging
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.models.document import Document
from app.models.subject import Subject
from app.schemas.document import DocumentListResponse, DocumentResponse, IngestionStatusResponse
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.ingestion.pdf_renderer import PdfRenderer

logger = logging.getLogger(__name__)
router = APIRouter()

UPLOAD_DIR = Path(__file__).resolve().parents[3] / "static" / "uploads"


@router.get("/subjects/{subject_id}/documents", response_model=DocumentListResponse)
async def list_documents(
    subject_id: int,
    session: AsyncSession = Depends(get_session),
):
    """List all documents for a subject."""
    result = await session.execute(
        select(Document)
        .where(Document.subject_id == subject_id)
        .order_by(Document.uploaded_at.desc())
    )
    docs = result.scalars().all()
    return DocumentListResponse(
        documents=[DocumentResponse.model_validate(d) for d in docs]
    )


@router.post("/subjects/{subject_id}/documents", response_model=IngestionStatusResponse, status_code=201)
async def upload_document(
    subject_id: int,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
):
    """
    Upload a PDF document for a subject.
    Triggers the full ingestion pipeline: render → vision chunk → embed → store.
    """
    # Validate subject exists
    subject = await session.execute(
        select(Subject).where(Subject.id == subject_id)
    )
    if not subject.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Subject not found")

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted")

    # Save file to disk
    subject_dir = UPLOAD_DIR / str(subject_id)
    subject_dir.mkdir(parents=True, exist_ok=True)
    file_path = subject_dir / file.filename

    with open(file_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    logger.info("Saved PDF to %s", file_path)

    # Run ingestion pipeline
    pipeline = IngestionPipeline()
    document = await pipeline.ingest_pdf(
        session=session,
        subject_id=subject_id,
        file_path=str(file_path),
        filename=file.filename,
    )

    # Count chunks
    from app.models.document_chunk import DocumentChunk
    from sqlalchemy import func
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


@router.get("/documents/{document_id}/file")
async def serve_document_file(
    document_id: int,
    session: AsyncSession = Depends(get_session),
):
    """Serve the raw PDF file for the frontend PDF viewer."""
    result = await session.execute(
        select(Document).where(Document.id == document_id)
    )
    document = result.scalar_one_or_none()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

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
    session: AsyncSession = Depends(get_session),
):
    """Serve a single PDF page rendered as PNG image."""
    result = await session.execute(
        select(Document).where(Document.id == document_id)
    )
    document = result.scalar_one_or_none()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    if page_number < 0 or page_number >= document.total_pages:
        raise HTTPException(status_code=400, detail="Invalid page number")

    renderer = PdfRenderer()
    img_bytes = renderer.render_page_to_bytes(document.file_path, page_number)

    from fastapi.responses import Response
    return Response(content=img_bytes, media_type="image/png")


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: int,
    session: AsyncSession = Depends(get_session),
):
    """Delete a document and all its chunks."""
    result = await session.execute(
        select(Document).where(Document.id == document_id)
    )
    document = result.scalar_one_or_none()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    # Delete file from disk
    file_path = Path(document.file_path)
    if file_path.exists():
        file_path.unlink()

    await session.delete(document)
    await session.commit()

