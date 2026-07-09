from datetime import datetime
from typing import Optional

from pydantic import BaseModel

from app.schemas.user import UserRef


class DocumentResponse(BaseModel):
    id: int
    subject_id: int
    folder_id: Optional[int] = None
    filename: str
    total_pages: int
    uploaded_at: datetime
    is_global: bool = False
    owner_id: Optional[int] = None
    # The uploader as a shared UserRef (CONTRACTS C4 / DECISIONS D5): joined from
    # ``documents.owner_id`` (which IS the uploader). Null when the owner row was
    # deleted (ON DELETE SET NULL) -> the UI renders "Unknown". Populated by the
    # list endpoint via a single joined query (no N+1) and by single-doc responses.
    uploaded_by: Optional[UserRef] = None
    # Source format: one of pdf | markdown | text | image (see models FileType,
    # DECISIONS D7). Drives the frontend viewer's rendering + the ingestion
    # strategy. Defaults to 'pdf' to match the column's server default.
    file_type: str = "pdf"

    # Ingestion status fields — included so a tree UI can render status chips
    # for every document in a subject list without N extra status calls.
    status: str = "pending"
    page_count: Optional[int] = None
    pages_processed: int = 0
    error_message: Optional[str] = None
    ingested_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]


class DocumentMoveRequest(BaseModel):
    """Request body for PATCH /documents/{document_id} — move into a folder.

    ``folder_id`` is required but may be ``null`` to move the document back to
    the subject root. A non-null target folder must belong to the document's
    subject.
    """

    folder_id: Optional[int] = None


class DocumentChunkResponse(BaseModel):
    id: int
    page_number: int
    chunk_index: int
    content: str
    chunk_type: str
    section_title: Optional[str] = None
    keywords: list[str] = []

    model_config = {"from_attributes": True}


class IngestionStatusResponse(BaseModel):
    """Real-time ingestion status for a document (GET /documents/{id}/status).

    ``status`` is one of ``pending | processing | completed | failed``. While
    ``pending``/``processing`` the client should poll (recommended every ~2s).
    ``pages_processed`` / ``page_count`` drive a progress bar; ``page_count`` is
    null until the worker has opened the PDF. ``error_message`` carries a
    failure reason when ``failed`` (and a partial-failure warning otherwise).
    """

    document_id: int
    filename: str
    status: str
    page_count: Optional[int] = None
    pages_processed: int = 0
    total_chunks: int = 0
    error_message: Optional[str] = None
    ingested_at: Optional[datetime] = None
