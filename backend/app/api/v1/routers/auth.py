import logging

from app.core.ratelimit import LOGIN_RATE_LIMIT, REGISTER_RATE_LIMIT, limiter
from app.db.session import get_session
from app.schemas.auth import Token
from app.schemas.user import UserCreate
from app.services.auth import AuthService
from fastapi import APIRouter, Depends, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=Token, status_code=status.HTTP_201_CREATED)
@limiter.limit(REGISTER_RATE_LIMIT)
async def register_user(
    request: Request,
    payload: UserCreate,
    session: AsyncSession = Depends(get_session),
) -> Token:
    # ``request`` is required by slowapi to identify the client (IP) for the
    # per-IP registration limit; it is otherwise unused here.
    auth_service = AuthService(session)
    logger.debug("Registering new user %s", payload.email)
    user = await auth_service.register_user(payload)
    return auth_service.generate_token(user.id)


@router.post("/token", response_model=Token)
@limiter.limit(LOGIN_RATE_LIMIT)
async def login_for_access_token(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    session: AsyncSession = Depends(get_session),
) -> Token:
    # ``request`` is required by slowapi for the per-IP login (brute-force) limit.
    auth_service = AuthService(session)
    logger.debug("Authenticating user %s", form_data.username)
    user = await auth_service.authenticate_user(form_data.username, form_data.password)
    return auth_service.generate_token(user.id)
