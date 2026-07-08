import logging

from app.db.session import get_session
from app.schemas.health import HealthResponse
from app.services.health import HealthService
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/", response_model=HealthResponse, summary="Health check with DB probe")
async def health_check(
    session: AsyncSession = Depends(get_session),
) -> HealthResponse:
    status = await HealthService().get_status(session)
    logger.debug("Health check status: %s", status)
    return HealthResponse(**status)
