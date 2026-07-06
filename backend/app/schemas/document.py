from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class DocumentResponse(BaseModel):
    id: int
    subject_id: int
    folder_id: Optional[int] = None
    filename: str
    total_pages: int
    uploaded_at: datetime
    is_global: bool = False
    owner_id: Optional[int] = None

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
    document_id: int
    filename: str
    total_pages: int
    total_chunks: int
    status: str = "completed"

