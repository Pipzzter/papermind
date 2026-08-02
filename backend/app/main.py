import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from app.api.v1.routers import api_router
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.ratelimit import limiter
from app.middleware import register_middlewares
from app.services.ingestion.queue import (
    start_ingestion_queue,
    stop_ingestion_queue,
)
from app.services.ingestion.reembed import run_startup_backfill
from fastapi import FastAPI
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

settings = get_settings()
setup_logging(getattr(logging, settings.log_level.upper(), logging.INFO))
logger = logging.getLogger(__name__)

# Ensure upload directory exists (documents are written here and served through
# the authenticated endpoints in routers/documents.py — NOT via a static mount).
UPLOAD_DIR = Path(__file__).parent / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Startup: recover any documents left mid-ingestion by a prior crash, then
    # start the in-process ingestion worker pool. Guarded so a database that is
    # unreachable or not yet migrated can never crash-loop the whole app — it
    # boots (degraded) and you can run 'alembic upgrade head' from inside the
    # running container, then restart to enable background ingestion.
    try:
        await start_ingestion_queue()
    except Exception:  # noqa: BLE001 - never let startup take down the app
        logger.warning(
            "Ingestion queue failed to start (database unreachable or not "
            "migrated?). The app is starting without background ingestion; run "
            "migrations and restart to enable it.",
            exc_info=True,
        )
    # Backfill embeddings for chunks left without a vector — notably every
    # document ingested before the switch to OpenAI embeddings, whose Gemini-era
    # vectors the a1c4e7b2f905 migration cleared (vectors from different models
    # are not comparable). Fire-and-forget: a large corpus takes a while and this
    # must never delay readiness. ``run_startup_backfill`` swallows its own
    # errors, so nothing here can crash the app.
    backfill_task = asyncio.create_task(run_startup_backfill())

    try:
        yield
    finally:
        # Shutdown: stop the backfill if it is still running. It is resumable —
        # only rows with a NULL embedding are ever selected — so cancelling
        # mid-run just means the next boot picks up the remainder.
        backfill_task.cancel()
        with suppress(asyncio.CancelledError):
            await backfill_task

        # Drain in-flight/queued ingestion jobs and stop workers.
        try:
            await stop_ingestion_queue()
        except Exception:  # noqa: BLE001 - shutdown must stay quiet
            logger.warning("Ingestion queue shutdown error (ignored).", exc_info=True)


def create_app() -> FastAPI:
    app_instance = FastAPI(
        title=settings.app_name,
        version="1.2.0",
        docs_url=f"{settings.api_v1_prefix}/docs" if settings.api_v1_prefix else None,
        lifespan=lifespan,
    )

    # Rate limiting (slowapi): register the shared limiter, the 429 handler, and
    # the middleware that enforces the app-wide default limits everywhere.
    app_instance.state.limiter = limiter
    app_instance.add_exception_handler(
        RateLimitExceeded, _rate_limit_exceeded_handler
    )
    app_instance.add_middleware(SlowAPIMiddleware)

    register_middlewares(app_instance)
    app_instance.include_router(api_router, prefix=settings.api_v1_prefix)

    # NOTE: uploaded PDFs are intentionally NOT mounted as static files. They are
    # served only through the access-controlled endpoints in
    # ``routers/documents.py`` (``require_document_access``). Mounting the upload
    # directory as StaticFiles would expose every PDF with zero authentication.

    return app_instance


app = create_app()
