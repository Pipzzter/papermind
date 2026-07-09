"""add user username + per-owner subject slug

Two coupled schema changes for the "per-user handles + owner-scoped space URLs"
feature:

- ``users.username`` — the user's URL handle, ``VARCHAR(30)`` nullable, with a
  **unique** index ``ix_users_username``. Nullable + unique is intentional:
  Postgres treats NULLs as distinct, so every user who hasn't picked a handle
  yet (Google/legacy users, gated app-side to a "choose your username" page)
  keeps a NULL username without colliding.
- ``subjects.slug`` becomes unique **per owner** instead of globally. The old
  global unique index ``ix_subjects_slug`` is dropped and recreated as a plain
  (non-unique) lookup index, and a composite ``UniqueConstraint`` on
  ``(owner_id, slug)`` (``uq_subjects_owner_slug``) is added — so two different
  users can each own a space with slug "biology". This is safe on existing data
  because the previous global-unique guarantees every current slug is already
  distinct, hence trivially distinct per owner.

Downgrade reverses both (restoring the global unique on ``subjects.slug`` — any
duplicate slugs introduced under the per-owner regime must be resolved first or
the unique-index recreation will fail; dev-only downgrade path).

Revision ID: c9e2a7f4b1d8
Revises: f7c2e9a1b4d3
Create Date: 2026-07-09 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "c9e2a7f4b1d8"
down_revision = "f7c2e9a1b4d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- users: URL handle -------------------------------------------------- #
    op.add_column(
        "users",
        sa.Column("username", sa.String(length=30), nullable=True),
    )
    op.create_index(
        op.f("ix_users_username"), "users", ["username"], unique=True
    )

    # --- subjects: per-owner slug uniqueness -------------------------------- #
    # Drop the global unique index and recreate it non-unique (kept for lookup),
    # then enforce uniqueness on the (owner_id, slug) pair instead.
    op.drop_index(op.f("ix_subjects_slug"), table_name="subjects")
    op.create_index(
        op.f("ix_subjects_slug"), "subjects", ["slug"], unique=False
    )
    op.create_unique_constraint(
        "uq_subjects_owner_slug", "subjects", ["owner_id", "slug"]
    )


def downgrade() -> None:
    # --- subjects: restore global slug uniqueness --------------------------- #
    op.drop_constraint(
        "uq_subjects_owner_slug", "subjects", type_="unique"
    )
    op.drop_index(op.f("ix_subjects_slug"), table_name="subjects")
    op.create_index(
        op.f("ix_subjects_slug"), "subjects", ["slug"], unique=True
    )

    # --- users: drop the handle -------------------------------------------- #
    op.drop_index(op.f("ix_users_username"), table_name="users")
    op.drop_column("users", "username")
