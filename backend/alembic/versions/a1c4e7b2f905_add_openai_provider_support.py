"""add per-user OpenAI key + provider preference; clear Gemini-era embeddings

Two changes, both required by the multi-provider (Gemini + OpenAI) switch:

1. ``users`` gains ``openai_api_key_encrypted`` (Fernet ciphertext, same
   treatment as the existing Gemini column) and ``ai_provider`` — the user's
   preferred provider when they hold both keys. Both nullable: a user may have
   either, both, or neither key, and with only one there is nothing to prefer.

2. ``document_chunks.embedding`` is set to NULL for every row. Embeddings now
   come from OpenAI's ``text-embedding-3-large`` (truncated to 1024 dims);
   the existing vectors came from Gemini's ``gemini-embedding-001``. Vectors from
   different models occupy different spaces, so leaving them would make vector
   search rank a query embedded by OpenAI against documents embedded by Gemini —
   confidently wrong results, with no error to notice. Clearing them degrades
   affected documents to BM25-only until re-embedded, which is honest.

   The chunk *text* is untouched, so nothing needs re-uploading:
   ``app/services/ingestion/reembed.py`` re-embeds cleared rows in the background
   at startup (or run ``scripts/reembed.py`` manually).

``downgrade()`` drops the two columns. It does NOT restore the old vectors —
they cannot be recovered, and a downgraded deploy must re-embed with whatever
model it is configured for.

Chains off the profiles/invites/activity migration (head at the time of writing).

Revision ID: a1c4e7b2f905
Revises: a7d2f3e9c1b4
Create Date: 2026-07-30 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "a1c4e7b2f905"
down_revision = "a7d2f3e9c1b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("openai_api_key_encrypted", sa.Text(), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("ai_provider", sa.String(length=16), nullable=True),
    )

    # Backfill the preference for users who already had a Gemini key, so their
    # existing setup keeps behaving exactly as before the switch.
    op.execute(
        "UPDATE users SET ai_provider = 'gemini' "
        "WHERE gemini_api_key_encrypted IS NOT NULL"
    )

    # Drop Gemini-era vectors (see module docstring). Chunk text is preserved;
    # the re-embed backfill refills these.
    op.execute(
        "UPDATE document_chunks SET embedding = NULL WHERE embedding IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("users", "ai_provider")
    op.drop_column("users", "openai_api_key_encrypted")
