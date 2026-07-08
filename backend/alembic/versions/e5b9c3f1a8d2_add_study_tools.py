"""add study tools (guides, quizzes, flashcards + SM-2)

Adds every table for the Session 4 study-tools feature in a single migration:

- ``study_guides``     — generated markdown study guides (private per user).
- ``quizzes`` / ``quiz_questions`` / ``quiz_attempts`` / ``quiz_answers`` —
  quiz generation + taking + grading.
- ``flashcard_decks`` / ``flashcards`` — flashcards carrying per-card SM-2
  scheduling state (ease_factor / interval_days / repetitions / due_at).

All top-level artifacts are private to the creating user (``user_id``) even in
shared subjects, and carry a scope (subject + optional document/folder). The
``user_id`` / ``subject_id`` / parent FKs are ``ON DELETE CASCADE``; the scope
and ``source_document_id`` FKs are ``ON DELETE SET NULL`` (the already-generated
artifact survives loss of its scope target). Statuses (``pending`` /
``generating`` / ``completed`` / ``failed``) mirror the async-ingestion pattern.

Chains off the document-ingestion-status migration (the single head).

Revision ID: e5b9c3f1a8d2
Revises: d4a1b7c2e9f0
Create Date: 2026-07-08 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e5b9c3f1a8d2"
down_revision = "d4a1b7c2e9f0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- A. study_guides -----------------------------------------------------
    op.create_table(
        "study_guides",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=True),
        sa.Column("folder_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("content_md", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["folder_id"], ["folders.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_study_guides_id"), "study_guides", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_study_guides_user_id"),
        "study_guides",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_study_guides_subject_id"),
        "study_guides",
        ["subject_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_study_guides_document_id"),
        "study_guides",
        ["document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_study_guides_folder_id"),
        "study_guides",
        ["folder_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_study_guides_status"),
        "study_guides",
        ["status"],
        unique=False,
    )

    # --- B. quizzes ----------------------------------------------------------
    op.create_table(
        "quizzes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=True),
        sa.Column("folder_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["folder_id"], ["folders.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_quizzes_id"), "quizzes", ["id"], unique=False)
    op.create_index(
        op.f("ix_quizzes_user_id"), "quizzes", ["user_id"], unique=False
    )
    op.create_index(
        op.f("ix_quizzes_subject_id"), "quizzes", ["subject_id"], unique=False
    )
    op.create_index(
        op.f("ix_quizzes_document_id"),
        "quizzes",
        ["document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_quizzes_folder_id"), "quizzes", ["folder_id"], unique=False
    )
    op.create_index(
        op.f("ix_quizzes_status"), "quizzes", ["status"], unique=False
    )

    # --- quiz_questions ------------------------------------------------------
    op.create_table(
        "quiz_questions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("quiz_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("correct_answer", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("source_document_id", sa.Integer(), nullable=True),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["quiz_id"], ["quizzes.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["source_document_id"], ["documents.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_quiz_questions_id"), "quiz_questions", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_quiz_questions_quiz_id"),
        "quiz_questions",
        ["quiz_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_quiz_questions_source_document_id"),
        "quiz_questions",
        ["source_document_id"],
        unique=False,
    )

    # --- quiz_attempts -------------------------------------------------------
    op.create_table(
        "quiz_attempts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("quiz_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(
            ["quiz_id"], ["quizzes.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_quiz_attempts_id"), "quiz_attempts", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_quiz_attempts_quiz_id"),
        "quiz_attempts",
        ["quiz_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_quiz_attempts_user_id"),
        "quiz_attempts",
        ["user_id"],
        unique=False,
    )

    # --- quiz_answers --------------------------------------------------------
    op.create_table(
        "quiz_answers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("attempt_id", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("given_answer", sa.Text(), nullable=True),
        sa.Column(
            "is_correct",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["quiz_attempts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["question_id"], ["quiz_questions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_quiz_answers_id"), "quiz_answers", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_quiz_answers_attempt_id"),
        "quiz_answers",
        ["attempt_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_quiz_answers_question_id"),
        "quiz_answers",
        ["question_id"],
        unique=False,
    )

    # --- C. flashcard_decks --------------------------------------------------
    op.create_table(
        "flashcard_decks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=True),
        sa.Column("folder_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["folder_id"], ["folders.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_flashcard_decks_id"),
        "flashcard_decks",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_flashcard_decks_user_id"),
        "flashcard_decks",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_flashcard_decks_subject_id"),
        "flashcard_decks",
        ["subject_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_flashcard_decks_document_id"),
        "flashcard_decks",
        ["document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_flashcard_decks_folder_id"),
        "flashcard_decks",
        ["folder_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_flashcard_decks_status"),
        "flashcard_decks",
        ["status"],
        unique=False,
    )

    # --- flashcards (with SM-2 state) ----------------------------------------
    op.create_table(
        "flashcards",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("deck_id", sa.Integer(), nullable=False),
        sa.Column("front", sa.Text(), nullable=False),
        sa.Column("back", sa.Text(), nullable=False),
        sa.Column("source_document_id", sa.Integer(), nullable=True),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column(
            "ease_factor", sa.Float(), nullable=False, server_default="2.5"
        ),
        sa.Column(
            "interval_days", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "repetitions", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_reviewed_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["deck_id"], ["flashcard_decks.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["source_document_id"], ["documents.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_flashcards_id"), "flashcards", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_flashcards_deck_id"), "flashcards", ["deck_id"], unique=False
    )
    op.create_index(
        op.f("ix_flashcards_source_document_id"),
        "flashcards",
        ["source_document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_flashcards_due_at"), "flashcards", ["due_at"], unique=False
    )


def downgrade() -> None:
    op.drop_table("flashcards")
    op.drop_table("flashcard_decks")
    op.drop_table("quiz_answers")
    op.drop_table("quiz_attempts")
    op.drop_table("quiz_questions")
    op.drop_table("quizzes")
    op.drop_table("study_guides")
