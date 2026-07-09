"""add profiles, subject invites, activity events

The single schema migration of v3 (CONTRACTS C1). Three coupled additions that
back the collaborative-platform features:

- **Profiles** (DECISIONS D4): ``users.github_url`` (``VARCHAR(255)`` null) and
  ``users.bio`` (``VARCHAR(500)`` null) — surfaced on the public profile at
  ``/u/:username``.
- **Invite links** (DECISIONS D3): a new ``subject_invites`` table of shareable
  links that grant plain space membership. Tokens are stored raw under a unique
  index so an owner can re-copy an existing link.
- **Activity feed** (DECISIONS D5): a new ``activity_events`` append-only table
  of space-scoped events, with a ``(subject_id, created_at DESC)`` composite
  index for the newest-first feed query.

Chains off the current head ``c9e2a7f4b1d8``
(``add_user_username_per_owner_subject_slug``). ``downgrade()`` reverses all
three additions.

Revision ID: a7d2f3e9c1b4
Revises: c9e2a7f4b1d8
Create Date: 2026-07-09 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a7d2f3e9c1b4"
down_revision = "c9e2a7f4b1d8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- users: profile fields --------------------------------------------- #
    op.add_column(
        "users",
        sa.Column("github_url", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("bio", sa.String(length=500), nullable=True),
    )

    # --- subject_invites ---------------------------------------------------- #
    op.create_table(
        "subject_invites",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("max_uses", sa.Integer(), nullable=True),
        sa.Column(
            "use_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_subject_invites_id"), "subject_invites", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_subject_invites_subject_id"),
        "subject_invites",
        ["subject_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_subject_invites_token"),
        "subject_invites",
        ["token"],
        unique=True,
    )

    # --- activity_events ---------------------------------------------------- #
    op.create_table(
        "activity_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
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
            ["actor_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_activity_events_id"), "activity_events", ["id"], unique=False
    )
    # Composite index for the feed query: newest-first within a space.
    op.create_index(
        "ix_activity_events_subject_created",
        "activity_events",
        ["subject_id", sa.text("created_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_activity_events_subject_created", table_name="activity_events"
    )
    op.drop_index(
        op.f("ix_activity_events_id"), table_name="activity_events"
    )
    op.drop_table("activity_events")

    op.drop_index(
        op.f("ix_subject_invites_token"), table_name="subject_invites"
    )
    op.drop_index(
        op.f("ix_subject_invites_subject_id"), table_name="subject_invites"
    )
    op.drop_index(
        op.f("ix_subject_invites_id"), table_name="subject_invites"
    )
    op.drop_table("subject_invites")

    op.drop_column("users", "bio")
    op.drop_column("users", "github_url")
