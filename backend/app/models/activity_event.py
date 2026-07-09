from datetime import datetime

from app.db.base import Base
from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text


class ActivityEvent(Base):
    """A space-scoped activity record ("who did what") — DECISIONS D5, CONTRACTS C5.

    Rows are appended best-effort by the ``record_activity`` service at mutation
    sites (space create/rename/publish, document upload/delete, member join/
    leave/remove). Recording must never fail the underlying mutation, so the
    service swallows its own errors and never commits (it joins the caller's
    transaction).

    ``payload`` is a small JSONB blob whose keys depend on ``event_type`` (see
    ``TYPES`` and CONTRACTS C5). The feed is visible to the space owner and its
    members only; a community browser of a public space never sees it.
    """

    __tablename__ = "activity_events"
    __table_args__ = (
        # Composite index for the feed query: newest-first within a space.
        Index(
            "ix_activity_events_subject_created",
            "subject_id",
            text("created_at DESC"),
        ),
    )

    #: The exact event-type registry (CONTRACTS C5). Recording sites and the
    #: feed renderer key off these strings; unknown types render generically so
    #: the set is forward-compatible.
    TYPES = frozenset(
        {
            "space_created",
            "space_renamed",
            "space_published",
            "space_unpublished",
            "document_uploaded",
            "document_deleted",
            "member_joined",
            "member_removed",
            "member_left",
        }
    )

    id: int = Column(Integer, primary_key=True, index=True)
    subject_id: int = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
    )
    # The user who performed the action. SET NULL so deleting the actor keeps the
    # event (rendered as "Unknown"); nullable for system-originated events.
    actor_user_id: int | None = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: str = Column(String(40), nullable=False)
    payload = Column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    subject = relationship("Subject")
    actor = relationship("User", foreign_keys=[actor_user_id])
