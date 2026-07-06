import logging
from contextlib import asynccontextmanager
from pathlib import Path

from app.api.v1.routers import api_router
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.middleware import register_middlewares
from app.services.ingestion.queue import (
    start_ingestion_queue,
    stop_ingestion_queue,
)
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

settings = get_settings()
setup_logging(getattr(logging, settings.log_level.upper(), logging.INFO))

# Ensure upload directory exists
UPLOAD_DIR = Path(__file__).parent / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Startup: recover any documents left mid-ingestion by a prior crash, then
    # start the in-process ingestion worker pool.
    await start_ingestion_queue()
    try:
        yield
    finally:
        # Shutdown: drain in-flight/queued ingestion jobs and stop workers.
        await stop_ingestion_queue()


def create_app() -> FastAPI:
    app_instance = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url=f"{settings.api_v1_prefix}/docs" if settings.api_v1_prefix else None,
        lifespan=lifespan,
    )
    register_middlewares(app_instance)
    app_instance.include_router(api_router, prefix=settings.api_v1_prefix)

    # Serve uploaded PDFs
    app_instance.mount(
        "/static/uploads",
        StaticFiles(directory=str(UPLOAD_DIR)),
        name="uploads",
    )

    return app_instance


app = create_app()
