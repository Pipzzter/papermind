"""add subject_members.created_at (when a member joined a space)

The v4 Home page sorts a user's spaces by "when did I join", and every
``SubjectResponse`` now carries ``joined_at`` (CONTRACTS C3). Neither is
expressible today: ``subject_members`` is a bare (subject_id, user_id) join
table with no timestamp.

``created_at`` is NOT NULL with a ``now()`` server default, so existing rows are
backfilled to the moment of the upgrade. There is no truer value available —
memberships were never timestamped — and a NULL-able column would push the same
"unknown" into every sort and every response instead of into one migration.

No column is added to ``subjects``: ``last_activity_at`` is *derived* per query
as ``GREATEST(subjects.created_at, MAX(activity_events.created_at),
MAX(documents.uploaded_at))``, so there is no write path that could drift.

Revision ID: b6f4a9c30e17
Revises: a1c4e7b2f905
Create Date: 2026-07-31 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "b6f4a9c30e17"
down_revision = "a1c4e7b2f905"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "subject_members",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("subject_members", "created_at")
