"""ORM models for the study-tools feature (Session 4).

All three study artifacts — **study guides**, **quizzes**, and **flashcard
decks** — share the same shape:

- They are **private to the creating user** (``user_id`` on every top-level
  table) even when the underlying subject is shared or global.
- They carry a **scope**: a subject (always) plus an optional single document
  *or* an optional folder (recursive). Exactly zero or one of
  ``document_id`` / ``folder_id`` is set; both null means "whole subject".
- They are generated asynchronously, so each top-level artifact tracks a
  :class:`StudyStatus` (``pending`` while queued, ``generating`` while the LLM
  runs, ``completed`` / ``failed`` at the end). A row exists before its child
  rows (questions / cards) do, exactly like ``Document`` vs ``DocumentChunk``.

Deleting a user, subject, document, or folder cascades/nulls appropriately:
- ``user_id``/``subject_id`` FKs are ``ON DELETE CASCADE`` (a deleted user or
  subject takes its private artifacts with it).
- ``document_id``/``folder_id`` **scope** FKs are ``ON DELETE SET NULL`` (the
  artifact survives; it just loses its narrow scope — the content is already
  generated). ``source_document_id`` on questions/cards is likewise SET NULL so
  a card/question keeps its text if the source document is later removed.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.base import Base


class StudyStatus:
    """Canonical generation-status values shared by all study artifacts.

    Plain string constants (not a DB enum) so new states can be added without an
    ``ALTER TYPE`` migration — the columns are ``VARCHAR`` with a ``pending``
    server default, mirroring ``document.IngestionStatus``.
    """

    PENDING = "pending"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"

    #: Generation finished (successfully or not).
    TERMINAL = frozenset({COMPLETED, FAILED})
    #: Generation is queued or actively running.
    ACTIVE = frozenset({PENDING, GENERATING})


class QuestionType:
    """Quiz-question kinds."""

    MCQ = "mcq"
    SHORT_ANSWER = "short_answer"

    ALL = frozenset({MCQ, SHORT_ANSWER})


# --------------------------------------------------------------------------- #
# A. Study guides
# --------------------------------------------------------------------------- #
class StudyGuide(Base):
    """A generated markdown study guide, private to its creator."""

    __tablename__ = "study_guides"
    # Mirrors migration a3f1c7d9e204. Declared here so the ORM metadata matches
    # the database and `alembic revision --autogenerate` does not propose
    # dropping an index the list endpoint depends on.
    __table_args__ = (
        Index(
            "ix_study_guides_subject_user_created",
            "subject_id",
            "user_id",
            text("created_at DESC"),
        ),
    )

    id: int = Column(Integer, primary_key=True, index=True)
    user_id: int = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_id: int = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Scope: at most one of document_id / folder_id is set. Both null = whole
    # subject. SET NULL so the guide survives deletion of its scope target.
    document_id: int | None = Column(
        Integer,
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    folder_id: int | None = Column(
        Integer,
        ForeignKey("folders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: str = Column(String(512), nullable=False)
    content_md: str | None = Column(Text, nullable=True)
    status: str = Column(
        String(20),
        nullable=False,
        server_default=StudyStatus.PENDING,
        default=StudyStatus.PENDING,
        index=True,
    )
    error_message: str | None = Column(Text, nullable=True)
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: datetime | None = Column(
        DateTime(timezone=True), nullable=True
    )


# --------------------------------------------------------------------------- #
# B. Quizzes
# --------------------------------------------------------------------------- #
class Quiz(Base):
    """A generated quiz (a set of questions), private to its creator."""

    __tablename__ = "quizzes"
    # Mirrors migration a3f1c7d9e204 — see StudyGuide.__table_args__.
    __table_args__ = (
        Index(
            "ix_quizzes_subject_user_created",
            "subject_id",
            "user_id",
            text("created_at DESC"),
        ),
    )

    id: int = Column(Integer, primary_key=True, index=True)
    user_id: int = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_id: int = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id: int | None = Column(
        Integer,
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    folder_id: int | None = Column(
        Integer,
        ForeignKey("folders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: str = Column(String(512), nullable=False)
    status: str = Column(
        String(20),
        nullable=False,
        server_default=StudyStatus.PENDING,
        default=StudyStatus.PENDING,
        index=True,
    )
    error_message: str | None = Column(Text, nullable=True)
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: datetime | None = Column(
        DateTime(timezone=True), nullable=True
    )

    questions = relationship(
        "QuizQuestion",
        back_populates="quiz",
        cascade="all, delete-orphan",
        order_by="QuizQuestion.position",
    )
    attempts = relationship(
        "QuizAttempt",
        back_populates="quiz",
        cascade="all, delete-orphan",
    )


class QuizQuestion(Base):
    """One question belonging to a quiz.

    ``options`` is a JSONB list of strings for ``mcq`` questions (null for
    ``short_answer``). ``correct_answer`` holds the exact correct option text
    (MCQ) or a reference answer (short answer, used as the grading rubric).
    """

    __tablename__ = "quiz_questions"

    id: int = Column(Integer, primary_key=True, index=True)
    quiz_id: int = Column(
        Integer,
        ForeignKey("quizzes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Stable ordering within the quiz (0-based).
    position: int = Column(Integer, nullable=False, default=0)
    type: str = Column(String(20), nullable=False, default=QuestionType.MCQ)
    question: str = Column(Text, nullable=False)
    options = Column(JSONB, nullable=True)
    correct_answer: str = Column(Text, nullable=False)
    explanation: str | None = Column(Text, nullable=True)
    source_document_id: int | None = Column(
        Integer,
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_page: int | None = Column(Integer, nullable=True)

    quiz = relationship("Quiz", back_populates="questions")
    answers = relationship(
        "QuizAnswer",
        back_populates="question",
        cascade="all, delete-orphan",
    )


class QuizAttempt(Base):
    """One taking of a quiz by a user (its owner).

    ``score`` is a fraction in ``[0, 1]`` (correct / total), set on submission.
    ``finished_at`` is null until the attempt is submitted.
    """

    __tablename__ = "quiz_attempts"

    id: int = Column(Integer, primary_key=True, index=True)
    quiz_id: int = Column(
        Integer,
        ForeignKey("quizzes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: int = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    started_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: datetime | None = Column(
        DateTime(timezone=True), nullable=True
    )
    score: float | None = Column(Float, nullable=True)

    quiz = relationship("Quiz", back_populates="attempts")
    answers = relationship(
        "QuizAnswer",
        back_populates="attempt",
        cascade="all, delete-orphan",
    )


class QuizAnswer(Base):
    """A user's answer to one question within one attempt.

    ``is_correct`` is a tri-state: ``True`` (correct), ``False`` (incorrect),
    or (for partially-correct short answers) still ``False`` with ``feedback``
    explaining the partial credit. ``feedback`` is a one-line note (LLM rubric
    for short answers; the stored explanation for MCQs).
    """

    __tablename__ = "quiz_answers"

    id: int = Column(Integer, primary_key=True, index=True)
    attempt_id: int = Column(
        Integer,
        ForeignKey("quiz_attempts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id: int = Column(
        Integer,
        ForeignKey("quiz_questions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    given_answer: str | None = Column(Text, nullable=True)
    is_correct: bool = Column(
        Boolean, nullable=False, server_default="false", default=False
    )
    feedback: str | None = Column(Text, nullable=True)

    attempt = relationship("QuizAttempt", back_populates="answers")
    question = relationship("QuizQuestion", back_populates="answers")


# --------------------------------------------------------------------------- #
# C. Flashcards + spaced repetition (SM-2)
# --------------------------------------------------------------------------- #
class FlashcardDeck(Base):
    """A generated flashcard deck, private to its creator."""

    __tablename__ = "flashcard_decks"
    # Mirrors migration a3f1c7d9e204 — see StudyGuide.__table_args__.
    __table_args__ = (
        Index(
            "ix_flashcard_decks_subject_user_created",
            "subject_id",
            "user_id",
            text("created_at DESC"),
        ),
    )

    id: int = Column(Integer, primary_key=True, index=True)
    user_id: int = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_id: int = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id: int | None = Column(
        Integer,
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    folder_id: int | None = Column(
        Integer,
        ForeignKey("folders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: str = Column(String(512), nullable=False)
    status: str = Column(
        String(20),
        nullable=False,
        server_default=StudyStatus.PENDING,
        default=StudyStatus.PENDING,
        index=True,
    )
    error_message: str | None = Column(Text, nullable=True)
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: datetime | None = Column(
        DateTime(timezone=True), nullable=True
    )

    cards = relationship(
        "Flashcard",
        back_populates="deck",
        cascade="all, delete-orphan",
    )


class Flashcard(Base):
    """A single Q -> A card carrying its own SM-2 scheduling state.

    SM-2 fields (per-card, per-user — a deck is already single-user):
    - ``ease_factor``   float, default 2.5, floor 1.3.
    - ``interval_days`` int, current inter-review interval in days.
    - ``repetitions``   int, count of consecutive successful (>= Good) reviews.
    - ``due_at``        when the card next becomes due (null = brand new / due
      immediately). Reviews set ``due_at = now + interval_days``.
    - ``last_reviewed_at`` timestamp of the most recent review.
    """

    __tablename__ = "flashcards"
    # Mirrors migration a3f1c7d9e204: serves the due-count aggregate on the
    # decks list, whose predicate is
    # ``deck_id = ? AND (due_at IS NULL OR due_at <= now())``.
    __table_args__ = (Index("ix_flashcards_deck_due", "deck_id", "due_at"),)

    id: int = Column(Integer, primary_key=True, index=True)
    deck_id: int = Column(
        Integer,
        ForeignKey("flashcard_decks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    front: str = Column(Text, nullable=False)
    back: str = Column(Text, nullable=False)
    source_document_id: int | None = Column(
        Integer,
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_page: int | None = Column(Integer, nullable=True)

    # --- SM-2 scheduling state ---------------------------------------------
    ease_factor: float = Column(
        Float, nullable=False, server_default="2.5", default=2.5
    )
    interval_days: int = Column(
        Integer, nullable=False, server_default="0", default=0
    )
    repetitions: int = Column(
        Integer, nullable=False, server_default="0", default=0
    )
    due_at: datetime | None = Column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_reviewed_at: datetime | None = Column(
        DateTime(timezone=True), nullable=True
    )
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    deck = relationship("FlashcardDeck", back_populates="cards")
