from datetime import datetime

from app.db.base import Base
from sqlalchemy import Column, DateTime, ForeignKey, Integer
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func


class SubjectMember(Base):
    """Association of a user being granted access to a (non-owned) subject.

    Composite primary key on (subject_id, user_id). Rows are removed when either
    the subject or the user is deleted (ON DELETE CASCADE on both FKs).
    """

    __tablename__ = "subject_members"

    subject_id: int = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )
    user_id: int = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )
    # When this user joined the space. Surfaced as ``SubjectResponse.joined_at``
    # and backs the ``sort=joined`` ordering on ``GET /subjects/`` (CONTRACTS C3).
    # Pre-existing rows get the migration's ``now()`` default — an honest "we
    # don't know, treat it as of the upgrade" rather than a fabricated past date.
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    subject = relationship("Subject", back_populates="members")
    user = relationship("User")
