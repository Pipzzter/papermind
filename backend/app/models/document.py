from datetime import datetime

from app.db.base import Base
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func


class IngestionStatus:
    """Canonical ingestion status values for ``Document.status``.

    Kept as plain string constants (not a DB enum) so new states can be added
    without an ``ALTER TYPE`` migration; the column is a ``VARCHAR`` with a
    ``pending`` server default.
    """

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"

    #: States that mean ingestion is done (successfully or not) and a re-ingest
    #: may be triggered.
    TERMINAL = frozenset({COMPLETED, FAILED})
    #: States that mean ingestion is queued or actively running.
    ACTIVE = frozenset({PENDING, PROCESSING})


class Document(Base):
    __tablename__ = "documents"

    id: int = Column(Integer, primary_key=True, index=True)
    subject_id: int = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True)
    folder_id: int = Column(
        Integer,
        ForeignKey("folders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    filename: str = Column(String(512), nullable=False)
    file_path: str = Column(String(1024), nullable=False)
    total_pages: int = Column(Integer, nullable=False, default=0)
    owner_id: int = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_global: bool = Column(
        Boolean, nullable=False, server_default="false", default=False
    )
    uploaded_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # --- Ingestion status tracking ------------------------------------------
    # Background ingestion is asynchronous (see services/ingestion/queue.py), so
    # a document exists in the DB before its chunks do. These columns let the
    # frontend poll GET /documents/{id}/status and render progress.
    status: str = Column(
        String(20),
        nullable=False,
        server_default=IngestionStatus.PENDING,
        default=IngestionStatus.PENDING,
        index=True,
    )
    # Number of pages the PDF has (set once known, at ingestion start). Nullable
    # until the worker opens the PDF.
    page_count: int | None = Column(Integer, nullable=True)
    # Number of pages fully processed so far; drives the progress bar.
    pages_processed: int = Column(
        Integer, nullable=False, server_default="0", default=0
    )
    # Human-readable failure reason (or partial-failure warning) when relevant.
    error_message: str | None = Column(Text, nullable=True)
    # When ingestion reached a terminal state (completed/failed).
    ingested_at: datetime | None = Column(
        DateTime(timezone=True), nullable=True
    )

    owner = relationship("User", foreign_keys=[owner_id])
    subject = relationship("Subject", back_populates="documents")
    folder = relationship("Folder", back_populates="documents")
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")
