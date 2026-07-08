import logging
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class HealthService:
    @staticmethod
    async def get_status(session: AsyncSession | None = None) -> dict:
        """Return liveness + DB connectivity.

        Runs a cheap ``SELECT 1`` when a session is supplied. If it fails the
        payload is marked ``status="degraded"`` / ``database="error"`` (the route
        still returns 200 so liveness probes stay green while signaling trouble).
        When no session is given (pure unit context) the DB check is skipped and
        the service reports healthy.
        """
        database = "ok"
        overall = "ok"

        if session is not None:
            try:
                await session.execute(text("SELECT 1"))
            except SQLAlchemyError as exc:
                logger.warning("Health DB check failed: %s", exc)
                database = "error"
                overall = "degraded"

        status = {
            "status": overall,
            "timestamp": datetime.now(timezone.utc),
            "database": database,
        }
        logger.debug("Generated health status %s", status)
        return status
