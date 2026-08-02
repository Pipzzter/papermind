"""
In-process ingestion queue
===========================
A deliberately simple background execution model for PDF ingestion: a bounded
``asyncio.Queue`` fed by the upload endpoint and drained by a small pool of
worker tasks started on app startup (lifespan) and stopped gracefully on
shutdown. **No Celery/Redis** — ingestion is I/O-bound (LLM calls) and the
throughput target is modest, so an in-process pool keeps the deployment a single
process while freeing the HTTP request from doing the work inline.

Design notes:
- Jobs are ``IngestionJob(document_id, api_key, provider)``. Both the key and the
  provider choice belong to the uploading user, so they travel with the job
  rather than being read from config — a job must be processed by the same model
  the uploader was authorized for, even if they later change their default.
- Each worker opens its **own** ``AsyncSession`` per job (never a request
  session) so ingestion outlives the request that enqueued it.
- The queue does **not** survive a process restart. On startup, any document
  left in ``pending``/``processing`` (i.e. interrupted mid-flight) is marked
  ``failed`` with ``error_message="interrupted by restart"``; re-ingest recovers
  it. This is called from the app lifespan before workers start.
- ``enqueue`` is safe to call from a request handler; if the worker pool is not
  running it raises so the caller can clean up the saved file.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.db.session import async_session_factory
from app.models.document import Document, IngestionStatus
from app.services.ingestion.strategies import build_pipeline_for

logger = logging.getLogger(__name__)

RESTART_INTERRUPT_MESSAGE = "interrupted by restart"


@dataclass
class IngestionJob:
    """A unit of background work: ingest one document with a given provider+key.

    ``provider`` is the plain provider name (``"gemini"`` / ``"openai"``); an
    unset or unrecognised value falls back to the default client so a queued job
    never dies on a stale string.
    """

    document_id: int
    api_key: Optional[str] = None
    provider: Optional[str] = None


class IngestionQueue:
    """A bounded in-process queue with a small pool of ingestion workers."""

    def __init__(
        self,
        *,
        num_workers: int = 2,
        max_queue_size: int = 100,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ):
        self.num_workers = max(1, num_workers)
        self._queue: asyncio.Queue[IngestionJob] = asyncio.Queue(
            maxsize=max_queue_size
        )
        self._workers: list[asyncio.Task] = []
        self._session_factory = session_factory or async_session_factory
        self._running = False

    @property
    def running(self) -> bool:
        return self._running

    def qsize(self) -> int:
        return self._queue.qsize()

    async def start(self) -> None:
        """Recover interrupted docs, then spin up the worker pool."""
        if self._running:
            return
        await self._recover_interrupted()
        self._running = True
        self._workers = [
            asyncio.create_task(self._worker_loop(i))
            for i in range(self.num_workers)
        ]
        logger.info("Ingestion queue started with %d workers", self.num_workers)

    async def stop(self, drain: bool = True) -> None:
        """Stop workers. If ``drain`` wait for in-flight + queued jobs first."""
        if not self._running:
            return
        self._running = False
        if drain:
            # Let queued jobs finish before cancelling the idle workers.
            await self._queue.join()
        for task in self._workers:
            task.cancel()
        # Swallow the CancelledErrors so shutdown stays quiet.
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers = []
        logger.info("Ingestion queue stopped")

    async def enqueue(
        self,
        document_id: int,
        api_key: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> None:
        """Add a document to the queue. Raises ``RuntimeError`` if not running."""
        if not self._running:
            raise RuntimeError("Ingestion queue is not running")
        await self._queue.put(
            IngestionJob(
                document_id=document_id, api_key=api_key, provider=provider
            )
        )
        logger.info(
            "Enqueued document %d for ingestion (provider=%s)",
            document_id,
            provider or "default",
        )

    async def _worker_loop(self, worker_id: int) -> None:
        """Pull jobs forever, running each in its own DB session."""
        logger.debug("Ingestion worker %d online", worker_id)
        while True:
            job = await self._queue.get()
            try:
                await self._run_job(job)
            except Exception:  # noqa: BLE001 - a job must never kill the worker
                logger.exception(
                    "Worker %d: ingestion of document %d crashed",
                    worker_id,
                    job.document_id,
                )
            finally:
                self._queue.task_done()

    async def _run_job(self, job: IngestionJob) -> None:
        """Run one ingestion job in a fresh session; mark failed on hard error.

        The document's ``file_type`` selects the ingestion strategy (PDF vision,
        image vision, or text/markdown chunking) via ``build_pipeline_for``.
        """
        settings = get_settings()
        async with self._session_factory() as session:
            try:
                document = await session.get(Document, job.document_id)
                if document is None:
                    logger.warning(
                        "Document %d not found; skipping ingestion", job.document_id
                    )
                    return
                pipeline = build_pipeline_for(
                    document.file_type,
                    api_key=job.api_key,
                    provider=job.provider,
                    concurrency=settings.ingestion_concurrency,
                    file_path=document.file_path,
                )
                await pipeline.ingest_document(session, job.document_id)
            except Exception as exc:  # noqa: BLE001 - persist failure, don't crash
                logger.exception(
                    "Ingestion pipeline failed for document %d", job.document_id
                )
                await _mark_failed(
                    session,
                    job.document_id,
                    f"Ingestion crashed: {str(exc)[:500]}",
                )

    async def _recover_interrupted(self) -> None:
        """Mark any doc stuck in pending/processing as failed (restart recovery).

        Best-effort: if the database is unreachable or not yet migrated (e.g. a
        fresh volume before ``alembic upgrade head`` has run), log a warning and
        continue so the app still starts. The container must never crash-loop
        just because the schema isn't up — you can migrate from inside it.
        """
        try:
            async with self._session_factory() as session:
                result = await session.execute(
                    update(Document)
                    .where(Document.status.in_(list(IngestionStatus.ACTIVE)))
                    .values(
                        status=IngestionStatus.FAILED,
                        error_message=RESTART_INTERRUPT_MESSAGE,
                    )
                    .returning(Document.id)
                )
                recovered = [row[0] for row in result.all()]
                await session.commit()
                if recovered:
                    logger.warning(
                        "Recovered %d interrupted document(s) -> failed: %s",
                        len(recovered),
                        recovered,
                    )
        except Exception:  # noqa: BLE001 - startup must survive an unmigrated/unreachable DB
            logger.warning(
                "Ingestion startup recovery skipped: the database is unreachable "
                "or not migrated yet. Run 'alembic upgrade head'. Continuing startup.",
                exc_info=True,
            )


async def _mark_failed(
    session: AsyncSession, document_id: int, message: str
) -> None:
    """Best-effort: flip a document to failed with a message."""
    from datetime import datetime, timezone

    try:
        await session.rollback()
        await session.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(
                status=IngestionStatus.FAILED,
                error_message=message,
                ingested_at=datetime.now(timezone.utc),
            )
        )
        await session.commit()
    except Exception:  # noqa: BLE001 - nothing more we can do
        logger.exception("Failed to mark document %d as failed", document_id)


# --- Module-level singleton wired into the app lifespan ---------------------

_queue: IngestionQueue | None = None


def get_ingestion_queue() -> IngestionQueue:
    """Return the process-wide ingestion queue, creating it on first use."""
    global _queue
    if _queue is None:
        settings = get_settings()
        # 1-2 workers per the plan; each worker still runs pages concurrently.
        num_workers = min(2, max(1, settings.ingestion_concurrency))
        _queue = IngestionQueue(num_workers=num_workers)
    return _queue


async def start_ingestion_queue() -> None:
    """Lifespan startup hook: recover interrupted docs and start workers."""
    await get_ingestion_queue().start()


async def stop_ingestion_queue() -> None:
    """Lifespan shutdown hook: drain and stop workers."""
    if _queue is not None:
        await _queue.stop(drain=True)
