from datetime import datetime

from app.db.base import Base
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func


class Folder(Base):
    """A nested folder used to organize a subject's documents.

    Folders form a tree *within a single subject*: ``subject_id`` is fixed at
    creation, and ``parent_id`` (when set) must point at another folder in the
    same subject. A NULL ``parent_id`` means a top-level folder; a document with
    a NULL ``folder_id`` sits at the subject root.
    """

    __tablename__ = "folders"

    id: int = Column(Integer, primary_key=True, index=True)
    subject_id: int = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parent_id: int = Column(
        Integer,
        ForeignKey("folders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: str = Column(String(255), nullable=False)
    owner_id: int = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    subject = relationship("Subject")
    owner = relationship("User", foreign_keys=[owner_id])
    parent = relationship("Folder", remote_side=[id], back_populates="children")
    children = relationship(
        "Folder",
        back_populates="parent",
        cascade="all",
    )
    documents = relationship("Document", back_populates="folder")
