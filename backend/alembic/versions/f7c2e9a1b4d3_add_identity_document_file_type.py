"""add identity + document file_type

Foundation schema for the v2 pivot (see parallel-plan-v2/CONTRACTS.md C1). One
migration, chaining off the study-tools head, that adds:

- ``users.google_id``      — Google Identity "sub", ``VARCHAR(255)`` nullable,
  with a **unique** index ``ix_users_google_id`` (Session 1's Google sign-in).
  Nullable + unique is intentional: Postgres treats NULLs as distinct, so every
  password-only user keeps a NULL google_id without colliding.
- ``users.avatar_url``     — profile picture URL, ``VARCHAR(1024)`` nullable.
- ``users.hashed_password`` is **altered to nullable** — Google-only users have
  no password. (Downgrade restores NOT NULL; dev-only, so any null-hash rows
  must be cleaned up first.)
- ``documents.file_type``  — ``VARCHAR(20)`` NOT NULL, ``server_default='pdf'``
  so existing rows backfill to 'pdf'. App-level values: pdf|markdown|text|image
  (Session 3 multi-format ingestion).

Revision ID: f7c2e9a1b4d3
Revises: e5b9c3f1a8d2
Create Date: 2026-07-08 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "f7c2e9a1b4d3"
down_revision = "e5b9c3f1a8d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- users: Google identity + avatar ------------------------------------
    op.add_column(
        "users",
        sa.Column("google_id", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("avatar_url", sa.String(length=1024), nullable=True),
    )
    op.create_index(
        op.f("ix_users_google_id"), "users", ["google_id"], unique=True
    )

    # Google-only accounts have no password: relax the NOT NULL constraint.
    op.alter_column(
        "users",
        "hashed_password",
        existing_type=sa.String(length=255),
        nullable=True,
    )

    # --- documents: source format ------------------------------------------
    # NOT NULL with a 'pdf' server default backfills every existing row to 'pdf'
    # (all pre-v2 documents are PDFs).
    op.add_column(
        "documents",
        sa.Column(
            "file_type",
            sa.String(length=20),
            nullable=False,
            server_default="pdf",
        ),
    )


def downgrade() -> None:
    op.drop_column("documents", "file_type")

    # Restore the NOT NULL password constraint (dev-only downgrade path — any
    # null-hash Google users must be removed first or this will fail).
    op.alter_column(
        "users",
        "hashed_password",
        existing_type=sa.String(length=255),
        nullable=False,
    )

    op.drop_index(op.f("ix_users_google_id"), table_name="users")
    op.drop_column("users", "avatar_url")
    op.drop_column("users", "google_id")
