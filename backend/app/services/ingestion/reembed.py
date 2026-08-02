"""
Embedding backfill
==================

Re-embeds ``document_chunks`` rows that have no vector, using the server's
OpenAI key (see ``embedder.py`` for why embeddings are never per-user).

Why this exists: the switch from Gemini embeddings to OpenAI's
``text-embedding-3-large`` made every previously stored vector meaningless.
Vectors from different models occupy different spaces, so a query embedded by the
new model ranked against documents embedded by the old one returns confident
nonsense — with nothing in the logs to notice. The ``a1c4e7b2f905`` migration
therefore NULLs the old vectors, and this module refills them.

Nothing needs re-uploading: chunk *text* was never touched, so a backfill is
purely an embedding call. Affected documents degrade to BM25-only retrieval in
the meantime, which is a visible quality dip rather than a silent correctness bug.

Runs automatically in the background at startup (``REEMBED_ON_STARTUP=true``,
the default) and is also exposed as ``scripts/reembed.py`` for a manual run. It
is idempotent and resumable: it only ever selects rows where ``embedding IS
NULL``, so an interrupted run simply picks up where it stopped.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.db.session import async_session_factory
from app.models.document_chunk import DocumentChunk
from app.services.ingestion.embedder import get_embedder

logger = logging.getLogger(__name__)

#: Chunks per embedding request. Matches the embedder's own batch cap so each
#: pass is exactly one API call, and keeps a failed batch small enough to redo.
_BATCH_SIZE = 100


async def count_missing_embeddings(session: AsyncSession) -> int:
    """How many chunks still need a vector."""
    result = await session.execute(
        select(func.count(DocumentChunk.id)).where(
            DocumentChunk.embedding.is_(None)
        )
    )
    return int(result.scalar() or 0)


async def backfill_missing_embeddings(
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    batch_size: int = _BATCH_SIZE,
    max_batches: int | None = None,
) -> int:
    """Embed every chunk missing a vector. Returns the number embedded.

    Each batch is committed on its own, so progress survives an interruption.
    A batch that fails is logged and skipped rather than aborting the run — one
    bad chunk (e.g. content the API rejects) must not block the rest of the
    corpus. Because the query only matches ``embedding IS NULL``, a skipped batch
    is retried on the next run.

    ``max_batches`` bounds a single invocation (used by tests); ``None`` means
    "keep going until nothing is missing".
    """
    factory = session_factory or async_session_factory
    embedder = get_embedder()
    embedded = 0
    batches = 0

    while max_batches is None or batches < max_batches:
        async with factory() as session:
            rows = (
                (
                    await session.execute(
                        select(DocumentChunk)
                        .where(DocumentChunk.embedding.is_(None))
                        .order_by(DocumentChunk.id)
                        .limit(batch_size)
                    )
                )
                .scalars()
                .all()
            )
            if not rows:
                break

            batches += 1
            texts = [row.content for row in rows]
            try:
                # Blocking HTTP call — keep it off the event loop.
                vectors = await asyncio.to_thread(embedder.embed_batch, texts)
            except Exception:  # noqa: BLE001 - log and move on; retried next run
                logger.exception(
                    "Re-embed batch failed for chunk ids %s..%s; skipping",
                    rows[0].id,
                    rows[-1].id,
                )
                # Nothing was written, and the rows still match the NULL filter,
                # so continuing here would loop on the same batch forever. Stop
                # and let the next invocation retry.
                break

            for row, vector in zip(rows, vectors):
                row.embedding = vector
            await session.commit()
            embedded += len(rows)
            logger.info("Re-embedded %d chunks (%d total this run)", len(rows), embedded)

    return embedded


async def run_startup_backfill() -> None:
    """Background entry point called from the app lifespan.

    Never raises: a missing ``OPENAI_API_KEY``, an unreachable database, or an
    un-migrated schema must not take the app down. It logs loudly and gives up —
    retrieval still works via BM25, and the operator can run
    ``scripts/reembed.py`` once the cause is fixed.
    """
    settings = get_settings()
    if not settings.reembed_on_startup:
        logger.info("Embedding backfill disabled (REEMBED_ON_STARTUP=false)")
        return
    if not settings.openai_api_key:
        logger.warning(
            "Skipping embedding backfill: OPENAI_API_KEY is not set. Vector "
            "search will return nothing for documents without embeddings until "
            "a key is configured and the backfill runs."
        )
        return

    try:
        async with async_session_factory() as session:
            missing = await count_missing_embeddings(session)
        if not missing:
            logger.info("Embedding backfill: nothing to do")
            return

        logger.info(
            "Embedding backfill: %d chunk(s) need vectors; starting in the "
            "background. These documents fall back to keyword search until done.",
            missing,
        )
        embedded = await backfill_missing_embeddings()
        remaining = 0
        async with async_session_factory() as session:
            remaining = await count_missing_embeddings(session)
        logger.info(
            "Embedding backfill finished: %d embedded, %d still missing",
            embedded,
            remaining,
        )
    except Exception:  # noqa: BLE001 - startup work must never crash the app
        logger.exception(
            "Embedding backfill failed. Run scripts/reembed.py once the cause "
            "is resolved."
        )
