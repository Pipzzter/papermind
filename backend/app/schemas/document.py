from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class DocumentResponse(BaseModel):
    id: int
    subject_id: int
    filename: str
    total_pages: int
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]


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

