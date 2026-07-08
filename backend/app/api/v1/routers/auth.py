import logging

from app.core.config import get_settings
from app.core.ratelimit import (
    LOGIN_RATE_LIMIT,
    PASSWORD_RESET_RATE_LIMIT,
    REGISTER_RATE_LIMIT,
    limiter,
)
from app.db.session import get_session
from app.schemas.auth import Token
from app.schemas.user import (
    ForgotPasswordRequest,
    MessageResponse,
    ResetPasswordRequest,
    UserCreate,
)
from app.services.auth import AuthService
from app.services.email import send_password_reset_email
from fastapi import APIRouter, Depends, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

# Generic response for the password-reset request endpoint. Deliberately does not
# reveal whether the email is registered (anti-enumeration).
_FORGOT_PASSWORD_MESSAGE = (
    "If an account exists for that email, a password reset link has been sent."
)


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


@router.post("/forgot-password", response_model=MessageResponse)
@limiter.limit(PASSWORD_RESET_RATE_LIMIT)
async def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    """Begin a password reset. ALWAYS returns a generic 200 (anti-enumeration).

    If the email belongs to a real account we generate a high-entropy token,
    store only its SHA-256 hash + expiry, and email a reset link. Whether or not
    the account exists, the response is identical so this cannot be used to probe
    for registered emails.
    """
    # ``request`` is required by slowapi for the per-IP reset-request limit.
    auth_service = AuthService(session)
    logger.info("Password-reset requested for %s", payload.email)
    token = await auth_service.create_password_reset_token(str(payload.email))
    if token is not None:
        settings = get_settings()
        reset_url = f"{settings.frontend_base_url}/reset-password?token={token}"
        await send_password_reset_email(str(payload.email), reset_url)
    return MessageResponse(message=_FORGOT_PASSWORD_MESSAGE)


@router.post("/reset-password", response_model=MessageResponse)
@limiter.limit(PASSWORD_RESET_RATE_LIMIT)
async def reset_password(
    request: Request,
    payload: ResetPasswordRequest,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    """Complete a password reset.

    Validates the token (must match a stored hash and be unexpired) and sets the
    new password (which is checked against the registration password policy by
    the request schema). A used or expired token yields 400 and cannot be
    reused, since the reset fields are cleared on success.
    """
    # ``request`` is required by slowapi for the per-IP reset-confirm limit.
    auth_service = AuthService(session)
    logger.info("Password-reset confirmation attempt")
    await auth_service.reset_password(payload.token, payload.new_password)
    return MessageResponse(message="Your password has been reset successfully.")
