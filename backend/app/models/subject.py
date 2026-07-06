from datetime import datetime

from app.db.base import Base
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func


class Subject(Base):
    __tablename__ = "subjects"

    id: int = Column(Integer, primary_key=True, index=True)
    name: str = Column(String(255), nullable=False)
    slug: str = Column(String(255), unique=True, nullable=False, index=True)
    description: str = Column(Text, nullable=True)
    owner_id: int = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_global: bool = Column(
        Boolean, nullable=False, server_default="false", default=False
    )
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    owner = relationship("User", foreign_keys=[owner_id])
    documents = relationship("Document", back_populates="subject", cascade="all, delete-orphan")
    conversations = relationship("Conversation", back_populates="subject", cascade="all, delete-orphan")
    members = relationship(
        "SubjectMember",
        back_populates="subject",
        cascade="all, delete-orphan",
    )

