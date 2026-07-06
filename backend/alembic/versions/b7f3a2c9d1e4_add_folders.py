"""add folders + documents.folder_id

Adds the nested folder structure for organizing a subject's materials:

- a new ``folders`` table (self-referential tree via ``parent_id``, scoped to a
  subject via ``subject_id``); and
- a nullable ``documents.folder_id`` column (NULL = document at the subject
  root) with an index and a SET NULL foreign key to ``folders``.

Chains off the consolidated init schema (down_revision = "0e8f9682ceca").

Revision ID: b7f3a2c9d1e4
Revises: 0e8f9682ceca
Create Date: 2026-06-23 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "b7f3a2c9d1e4"
down_revision = "0e8f9682ceca"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- Folders -------------------------------------------------------------
    op.create_table(
        "folders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["folders.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_folders_id"), "folders", ["id"], unique=False)
    op.create_index(
        op.f("ix_folders_subject_id"), "folders", ["subject_id"], unique=False
    )
    op.create_index(
        op.f("ix_folders_parent_id"), "folders", ["parent_id"], unique=False
    )
    op.create_index(
        op.f("ix_folders_owner_id"), "folders", ["owner_id"], unique=False
    )

    # --- documents.folder_id -------------------------------------------------
    op.add_column(
        "documents",
        sa.Column("folder_id", sa.Integer(), nullable=True),
    )
    op.create_index(
        op.f("ix_documents_folder_id"), "documents", ["folder_id"], unique=False
    )
    op.create_foreign_key(
        "fk_documents_folder_id_folders",
        "documents",
        "folders",
        ["folder_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_documents_folder_id_folders", "documents", type_="foreignkey"
    )
    op.drop_index(op.f("ix_documents_folder_id"), table_name="documents")
    op.drop_column("documents", "folder_id")

    op.drop_index(op.f("ix_folders_owner_id"), table_name="folders")
    op.drop_index(op.f("ix_folders_parent_id"), table_name="folders")
    op.drop_index(op.f("ix_folders_subject_id"), table_name="folders")
    op.drop_index(op.f("ix_folders_id"), table_name="folders")
    op.drop_table("folders")
