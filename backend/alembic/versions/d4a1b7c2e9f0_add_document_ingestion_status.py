"""add document ingestion status

Adds asynchronous-ingestion status tracking to ``documents``. Ingestion now runs
in a background worker (see ``app/services/ingestion/queue.py``) rather than
inline in the upload request, so a document row exists before its chunks do and
the frontend needs to poll for progress.

New columns on ``documents``:
- ``status``          VARCHAR(20)  NOT NULL  default ``pending``
                      (pending | processing | completed | failed), indexed.
- ``page_count``      INTEGER      NULL (set once the PDF is opened).
- ``pages_processed`` INTEGER      NOT NULL  default 0.
- ``error_message``   TEXT         NULL (failure reason / partial-failure warning).
- ``ingested_at``     TIMESTAMPTZ  NULL (when a terminal state was reached).

Existing rows predate async ingestion and already have their chunks, so they are
backfilled to ``completed`` with ``pages_processed = total_pages``,
``page_count = total_pages`` and ``ingested_at = uploaded_at``.

Chains off the drop-subjects.semester migration (down_revision = "c3d8e1f29a47").

Revision ID: d4a1b7c2e9f0
Revises: c3d8e1f29a47
Create Date: 2026-07-06 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "d4a1b7c2e9f0"
down_revision = "c3d8e1f29a47"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add status with a temporary 'pending' server default so the NOT NULL
    # column can be created on a table that already has rows...
    op.add_column(
        "documents",
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "documents",
        sa.Column("page_count", sa.Integer(), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column(
            "pages_processed",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "documents",
        sa.Column("error_message", sa.Text(), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index(
        op.f("ix_documents_status"), "documents", ["status"], unique=False
    )

    # Backfill: every pre-existing document was ingested synchronously and
    # already has its chunks, so treat it as fully completed.
    op.execute(
        """
        UPDATE documents
        SET status = 'completed',
            page_count = total_pages,
            pages_processed = total_pages,
            ingested_at = uploaded_at
        """
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_documents_status"), table_name="documents")
    op.drop_column("documents", "ingested_at")
    op.drop_column("documents", "error_message")
    op.drop_column("documents", "pages_processed")
    op.drop_column("documents", "page_count")
    op.drop_column("documents", "status")
