from app.db.base import Base
from sqlalchemy import Column, ForeignKey, Integer
from sqlalchemy.orm import relationship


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

    subject = relationship("Subject", back_populates="members")
    user = relationship("User")
