"""
Ingestion Pipeline
===================
Processes an already-created ``Document`` (status ``pending``) through the full
ingestion flow, in the background (see ``services/ingestion/queue.py``):

1. Mark the document ``processing`` and record its ``page_count``.
2. Render each page to an image (PyMuPDF, offloaded to a thread).
3. Send each page image to the uploader's vision model for structured chunking —
   pages run **concurrently**, bounded by an ``asyncio.Semaphore``
   (``INGESTION_CONCURRENCY``). Each page's vision call is retried by
   ``VisionChunker``. Which provider runs it comes from the job (``provider`` +
   ``api_key``); the pipeline itself is vendor-agnostic.
4. Embed the page's chunks in one batch (offloaded to a thread). Embeddings
   ALWAYS run on the server's OpenAI key regardless of the vision provider —
   vectors from different models are not comparable, so one model must own the
   whole index (see ``services/ingestion/embedder.py``).
5. Insert ``DocumentChunk`` rows with the ``search_vector`` computed in the
   INSERT itself (``to_tsvector('simple', ...)``), committing progress as pages
   complete so pollers see movement.

Failure handling:
- A page that still fails after retries is recorded and skipped.
- If more than 20% of pages fail, the whole document is marked ``failed`` and any
  inserted chunks are deleted (the PDF stays on disk so re-ingest can retry).
- Otherwise the document is ``completed``; partial failures are noted as a
  warning in ``error_message``.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, IngestionStatus
from app.models.document_chunk import DocumentChunk
from app.services.ingestion.embedder import get_embedder
from app.services.ingestion.pdf_renderer import PdfRenderer
from app.services.ingestion.vision_chunker import (
    ChunkExtractionError,
    PageChunks,
    VisionChunker,
)

logger = logging.getLogger(__name__)

#: A document is marked ``failed`` when the fraction of pages that fail after
#: retries exceeds this threshold.
MAX_PAGE_FAILURE_RATIO = 0.20


@dataclass
class _PageResult:
    """Outcome of processing a single page."""

    page_number: int
    chunks: Optional[PageChunks] = None
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass
class IngestionResult:
    """Summary of an ingestion run (returned for logging/tests)."""

    document_id: int
    status: str
    total_pages: int
    pages_processed: int
    chunks_inserted: int
    failed_pages: list[int] = field(default_factory=list)
    error_message: Optional[str] = None


class IngestionPipeline:
    """Full pipeline: existing Document → vision chunks → embeddings → database.

    ``api_key``/``provider`` describe the *uploader's* LLM credentials and are
    only used to build a default ``VisionChunker``; they never reach the
    embedder, which is server-keyed by design. ``api_key`` stays first-positional
    for the existing call sites.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        provider: Optional[str] = None,
        concurrency: int = 4,
        renderer: Optional[PdfRenderer] = None,
        chunker: Optional[VisionChunker] = None,
        embedder=None,
    ):
        self.api_key = api_key
        self.provider = provider
        self.renderer = renderer or PdfRenderer()
        self.chunker = chunker or VisionChunker(provider=provider, api_key=api_key)
        self.embedder = embedder or get_embedder()
        self.concurrency = max(1, concurrency)

    async def ingest_document(
        self,
        session: AsyncSession,
        document_id: int,
    ) -> IngestionResult:
        """Ingest an existing ``pending`` document by id.

        The document row (with ``file_path``) must already exist; the upload
        endpoint creates it before enqueuing. Progress and terminal status are
        persisted on the document as the run proceeds.
        """
        document = await session.get(Document, document_id)
        if document is None:
            raise ValueError(f"Document {document_id} not found")

        file_path = document.file_path
        filename = document.filename
        logger.info(
            "Starting ingestion for document %d (%s)", document_id, filename
        )

        # 1. Page count + mark processing (offload the PyMuPDF open).
        total_pages = await asyncio.to_thread(
            self.renderer.get_page_count, file_path
        )
        document.status = IngestionStatus.PROCESSING
        document.total_pages = total_pages
        document.page_count = total_pages
        document.pages_processed = 0
        document.error_message = None
        await session.commit()
        logger.info("Document %d has %d pages", document_id, total_pages)

        if total_pages == 0:
            return await self._finalize(
                session,
                document,
                failed_pages=[],
                chunks_inserted=0,
                total_pages=0,
            )

        # 2-5. Process pages concurrently (bounded by the semaphore).
        semaphore = asyncio.Semaphore(self.concurrency)
        processed_lock = asyncio.Lock()
        progress = {"done": 0, "chunks": 0}

        async def _process(page_num: int) -> _PageResult:
            async with semaphore:
                return await self._process_page(
                    session, document_id, file_path, page_num, progress, processed_lock
                )

        tasks = [asyncio.create_task(_process(p)) for p in range(total_pages)]
        results = await asyncio.gather(*tasks)

        failed_pages = sorted(r.page_number for r in results if not r.ok)

        return await self._finalize(
            session,
            document,
            failed_pages=failed_pages,
            chunks_inserted=progress["chunks"],
            total_pages=total_pages,
        )

    async def _process_page(
        self,
        session: AsyncSession,
        document_id: int,
        file_path: str,
        page_num: int,
        progress: dict,
        processed_lock: asyncio.Lock,
    ) -> _PageResult:
        """Render → vision-chunk → embed → insert one page, committing progress.

        All DB access for a page is serialized under ``processed_lock`` because a
        single ``AsyncSession`` is not safe for concurrent use; the expensive
        work (render, vision call, embedding) happens outside the lock.
        """
        try:
            # Render (sync CPU) offloaded to a thread so the loop stays free.
            page_image = await asyncio.to_thread(
                self.renderer.render_page_to_bytes, file_path, page_num
            )
            # Vision extraction (retried inside the chunker).
            page_chunks = await self.chunker.extract_chunks(page_image, page_num)

            chunk_texts = [
                c.content for c in page_chunks.chunks if c.content.strip()
            ]
            # Embedding (blocking HTTP) offloaded to a thread; batch, not
            # one-by-one. No key is passed: the embedder is server-keyed.
            embeddings = (
                await asyncio.to_thread(self.embedder.embed_batch, chunk_texts)
                if chunk_texts
                else []
            )

            async with processed_lock:
                inserted = await self._insert_page_chunks(
                    session, document_id, page_num, page_chunks, embeddings
                )
                progress["chunks"] += inserted
                progress["done"] += 1
                # Commit progress each page so polling sees movement.
                await session.execute(
                    update(Document)
                    .where(Document.id == document_id)
                    .values(pages_processed=progress["done"])
                )
                await session.commit()

            return _PageResult(page_number=page_num, chunks=page_chunks)

        except ChunkExtractionError as exc:
            logger.warning("Page %d permanently failed: %s", page_num, exc)
            # Still count it as "processed" for progress purposes.
            async with processed_lock:
                progress["done"] += 1
                await session.execute(
                    update(Document)
                    .where(Document.id == document_id)
                    .values(pages_processed=progress["done"])
                )
                await session.commit()
            return _PageResult(page_number=page_num, error=str(exc))
        except Exception as exc:  # noqa: BLE001 - isolate a bad page
            logger.exception("Unexpected error processing page %d", page_num)
            async with processed_lock:
                progress["done"] += 1
                await session.execute(
                    update(Document)
                    .where(Document.id == document_id)
                    .values(pages_processed=progress["done"])
                )
                await session.commit()
            return _PageResult(page_number=page_num, error=str(exc))

    async def _insert_page_chunks(
        self,
        session: AsyncSession,
        document_id: int,
        page_num: int,
        page_chunks: PageChunks,
        embeddings: list,
    ) -> int:
        """Insert a page's chunks, computing ``search_vector`` in the INSERT.

        Returns the number of chunks inserted. Building the tsvector via a
        ``to_tsvector('simple', ...)`` SQL expression in the INSERT avoids the
        old per-chunk UPDATE loop entirely. The ``'simple'`` config MUST match
        the retriever side (``websearch_to_tsquery('simple', ...)``).
        """
        inserted = 0
        embed_idx = 0
        for chunk_idx, chunk in enumerate(page_chunks.chunks):
            if not chunk.content.strip():
                continue

            keywords = chunk.keywords or []
            search_text = chunk.content + " " + " ".join(keywords)
            embedding = embeddings[embed_idx] if embed_idx < len(embeddings) else None
            embed_idx += 1

            session.add(
                DocumentChunk(
                    document_id=document_id,
                    page_number=page_num,
                    chunk_index=chunk_idx,
                    content=chunk.content,
                    chunk_type=chunk.chunk_type,
                    section_title=chunk.section_title,
                    keywords=keywords,
                    embedding=embedding,
                    search_vector=func.to_tsvector("simple", search_text),
                )
            )
            inserted += 1

        await session.flush()
        return inserted

    async def _finalize(
        self,
        session: AsyncSession,
        document: Document,
        *,
        failed_pages: list[int],
        chunks_inserted: int,
        total_pages: int,
    ) -> IngestionResult:
        """Compute terminal status, persist it, and (on failure) clean up chunks."""
        failure_ratio = (len(failed_pages) / total_pages) if total_pages else 0.0
        now = datetime.now(timezone.utc)

        if total_pages and failure_ratio > MAX_PAGE_FAILURE_RATIO:
            # Terminal failure: delete partially-inserted chunks, keep the PDF.
            await session.execute(
                delete(DocumentChunk).where(
                    DocumentChunk.document_id == document.id
                )
            )
            error_message = (
                f"Ingestion failed: {len(failed_pages)}/{total_pages} pages could "
                f"not be processed (failed pages: "
                f"{_summarize_pages(failed_pages)})."
            )
            document.status = IngestionStatus.FAILED
            document.error_message = error_message
            document.ingested_at = now
            await session.commit()
            logger.error("Document %d FAILED: %s", document.id, error_message)
            return IngestionResult(
                document_id=document.id,
                status=IngestionStatus.FAILED,
                total_pages=total_pages,
                pages_processed=document.pages_processed,
                chunks_inserted=0,
                failed_pages=failed_pages,
                error_message=error_message,
            )

        # Completed (possibly with a partial-failure warning).
        warning = None
        if failed_pages:
            warning = (
                f"Completed with warnings: {len(failed_pages)}/{total_pages} pages "
                f"skipped after retries (pages: {_summarize_pages(failed_pages)})."
            )
        document.status = IngestionStatus.COMPLETED
        document.error_message = warning
        document.ingested_at = now
        await session.commit()
        logger.info(
            "Document %d COMPLETED: %d pages, %d chunks%s",
            document.id,
            total_pages,
            chunks_inserted,
            f" ({warning})" if warning else "",
        )
        return IngestionResult(
            document_id=document.id,
            status=IngestionStatus.COMPLETED,
            total_pages=total_pages,
            pages_processed=document.pages_processed,
            chunks_inserted=chunks_inserted,
            failed_pages=failed_pages,
            error_message=warning,
        )


def _summarize_pages(pages: list[int], limit: int = 10) -> str:
    """Render a page-number list for messages, truncating long lists."""
    shown = ", ".join(str(p) for p in pages[:limit])
    if len(pages) > limit:
        shown += f", … (+{len(pages) - limit} more)"
    return shown


async def delete_document_chunks(session: AsyncSession, document_id: int) -> None:
    """Delete all chunks for a document (used by re-ingest before re-processing)."""
    await session.execute(
        delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
    )


async def count_document_chunks(session: AsyncSession, document_id: int) -> int:
    """Count chunks currently stored for a document."""
    result = await session.execute(
        select(func.count(DocumentChunk.id)).where(
            DocumentChunk.document_id == document_id
        )
    )
    return int(result.scalar() or 0)
