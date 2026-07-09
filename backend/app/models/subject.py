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
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func


class Subject(Base):
    __tablename__ = "subjects"
    # Slugs are unique PER OWNER, not globally: two different users may each
    # create a space with slug "biology". The composite constraint enforces this
    # (paired with the app-level per-owner collision check in create_subject);
    # ``slug`` keeps a plain (non-unique) index for lookup. See the
    # ``add_user_username_per_owner_subject_slug`` migration.
    __table_args__ = (
        UniqueConstraint("owner_id", "slug", name="uq_subjects_owner_slug"),
    )

    id: int = Column(Integer, primary_key=True, index=True)
    name: str = Column(String(255), nullable=False)
    slug: str = Column(String(255), nullable=False, index=True)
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

