"""drop subjects.semester

De-couples subjects from a university framing: a subject no longer has a
``semester``. Drops the ``semester`` column from ``subjects``. ``downgrade()``
re-adds it with a server default so any existing rows remain valid.

Chains off the folders migration (down_revision = "b7f3a2c9d1e4").

Revision ID: c3d8e1f29a47
Revises: b7f3a2c9d1e4
Create Date: 2026-06-24 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "c3d8e1f29a47"
down_revision = "b7f3a2c9d1e4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("subjects", "semester")


def downgrade() -> None:
    op.add_column(
        "subjects",
        sa.Column(
            "semester",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
    )
