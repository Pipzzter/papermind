"""add composite indexes for the study list endpoints

Opening the Learn tab lists a user's guides, quizzes and decks for one space.
Every one of those queries filters ``(subject_id, user_id)`` and sorts by
``created_at DESC``, but every index shipped in ``e5b9c3f1a8d2_add_study_tools``
is **single-column**. Postgres can therefore use only one of them, filters the
other predicate as a heap recheck, and then sorts the survivors — so the cost
grows with how much study material *everyone* has in the space rather than with
how much the caller has.

The three ``(subject_id, user_id, created_at DESC)`` indexes match those queries
exactly: both equality columns first, the sort column last and in the sort's own
direction, so the plan becomes a bounded index scan with no sort node. All three
list endpoints really do filter on ``user_id`` (study artifacts are private even
inside a shared space), so no column here is dead weight.

``ix_flashcards_deck_due`` serves the due-count aggregate on the decks list.
That predicate is ``deck_id = ? AND (due_at IS NULL OR due_at <= now())``; the
standalone ``due_at`` index from ``e5b9c3f1a8d2`` cannot help it, because
``deck_id`` is the selective half and is not in that index. ``due_at`` is
nullable and NULLs are stored in the index, so the ``IS NULL`` arm is covered
too.

Indexes only — no table, column or constraint changes, so this is reversible
with no data implications.

Revision ID: a3f1c7d9e204
Revises: b6f4a9c30e17
Create Date: 2026-08-01 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "a3f1c7d9e204"
down_revision = "b6f4a9c30e17"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_study_guides_subject_user_created",
        "study_guides",
        ["subject_id", "user_id", sa.text("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_quizzes_subject_user_created",
        "quizzes",
        ["subject_id", "user_id", sa.text("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_flashcard_decks_subject_user_created",
        "flashcard_decks",
        ["subject_id", "user_id", sa.text("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_flashcards_deck_due",
        "flashcards",
        ["deck_id", "due_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_flashcards_deck_due", table_name="flashcards")
    op.drop_index(
        "ix_flashcard_decks_subject_user_created", table_name="flashcard_decks"
    )
    op.drop_index("ix_quizzes_subject_user_created", table_name="quizzes")
    op.drop_index(
        "ix_study_guides_subject_user_created", table_name="study_guides"
    )
