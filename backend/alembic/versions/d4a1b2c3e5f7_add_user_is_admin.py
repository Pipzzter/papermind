"""add users.is_admin + password-reset columns

Adds an ``is_admin`` boolean flag to ``users`` (server default false) so admins
can be bootstrapped from the ``ADMIN_EMAILS`` setting and gate global-content
publishing / user listing. Also adds the password-reset columns
``reset_token_hash`` (SHA-256 hex of the emailed token) and
``reset_token_expires_at`` used by the forgot/reset-password flow.
``downgrade()`` drops all three columns.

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
    # Password-reset flow: store only the SHA-256 hex digest of the emailed token
    # (64 chars) and its expiry. Both nullable; cleared once a reset succeeds.
    op.add_column(
        "users",
        sa.Column("reset_token_hash", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "reset_token_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "reset_token_expires_at")
    op.drop_column("users", "reset_token_hash")
    op.drop_column("users", "is_admin")
