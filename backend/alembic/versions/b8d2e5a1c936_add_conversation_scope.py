"""add conversation scope (chat with a folder, a document, or a page)

Chat could already be narrowed to a folder, and ``POST /chat/page`` could already
answer about one page — but the choice lived only in a frontend ref and was
re-sent per turn. Reload the page, or reopen a conversation from the sidebar, and
the scope was gone: "chat with this document" silently widened back to the whole
space, which is what made the feature feel broken (report #10).

These four columns persist the scope of the LAST turn on the conversation itself,
so the sidebar can render a scope chip and reopening restores what you were
asking about. See CONTRACTS C4.

All four are NULLABLE with no server default. That is the point: an existing
conversation gets ``scope_kind IS NULL``, which the API reads as 'subject' (the
whole space) — exactly the behaviour it had before this migration, with no
backfill and no lie about history we never recorded.

Both FKs are ``ON DELETE SET NULL``, deliberately **not** CASCADE: deleting a
document must not delete the conversation *about* that document. The row
survives, the FK nulls out, and the API degrades the scope to
``kind='subject'`` / ``label='Whole space'`` rather than serving a dangling chip.

``scope_page_number`` is 0-based, matching ``PageChatRequest.page_number`` on the
wire so a client can re-send the scope object verbatim.

Revision ID: b8d2e5a1c936
Revises: a3f1c7d9e204
Create Date: 2026-08-01 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "b8d2e5a1c936"
down_revision = "a3f1c7d9e204"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("scope_kind", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "conversations",
        sa.Column("scope_folder_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "conversations",
        sa.Column("scope_document_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "conversations",
        sa.Column("scope_page_number", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_conversations_scope_folder_id_folders",
        "conversations",
        "folders",
        ["scope_folder_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_conversations_scope_document_id_documents",
        "conversations",
        "documents",
        ["scope_document_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_conversations_scope_document_id_documents",
        "conversations",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_conversations_scope_folder_id_folders",
        "conversations",
        type_="foreignkey",
    )
    op.drop_column("conversations", "scope_page_number")
    op.drop_column("conversations", "scope_document_id")
    op.drop_column("conversations", "scope_folder_id")
    op.drop_column("conversations", "scope_kind")
