"""add users.is_admin

Adds an ``is_admin`` boolean flag to ``users`` (server default false) so admins
can be bootstrapped from the ``ADMIN_EMAILS`` setting and gate global-content
publishing / user listing. ``downgrade()`` drops the column.

Chains off the drop-semester migration (down_revision = "c3d8e1f29a47"). At merge
time the chain is re-ordered across parallel sessions by the plan, not here.

Revision ID: d4a1b2c3e5f7
Revises: c3d8e1f29a47
Create Date: 2026-07-06 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "d4a1b2c3e5f7"
down_revision = "c3d8e1f29a47"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_admin",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "is_admin")
