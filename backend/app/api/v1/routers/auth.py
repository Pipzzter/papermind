import asyncio
import logging

from app.core.config import get_settings
from app.core.ratelimit import (
    LOGIN_RATE_LIMIT,
    PASSWORD_RESET_RATE_LIMIT,
    REGISTER_RATE_LIMIT,
    limiter,
)
from app.db.session import get_session
from app.schemas.auth import GoogleAuthRequest, Token
from app.schemas.user import (
    ForgotPasswordRequest,
    MessageResponse,
    ResetPasswordRequest,
    UserCreate,
)
from app.services.auth import AuthService
from app.services.email import send_password_reset_email
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

# Generic response for the password-reset request endpoint. Deliberately does not
# reveal whether the email is registered (anti-enumeration).
_FORGOT_PASSWORD_MESSAGE = (
    "If an account exists for that email, a password reset link has been sent."
)

# Tolerance for `iat`/`exp` when verifying a Google ID token. Google's library
# defaults to 0, which is unusable in practice — see the note at the call site.
GOOGLE_CLOCK_SKEW_SECONDS = 10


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


@router.post("/google", response_model=Token)
@limiter.limit(LOGIN_RATE_LIMIT)
async def login_with_google(
    request: Request,
    payload: GoogleAuthRequest,
    session: AsyncSession = Depends(get_session),
) -> Token:
    """Sign in (or sign up) with a Google Identity Services ID token.

    The frontend obtains a Google ID token via the "Sign in with Google" button
    and POSTs it here as ``credential``. We verify it against ``GOOGLE_CLIENT_ID``
    (signature + audience), require a verified email, then resolve/link/create
    the app user (DECISIONS D3) and return our own app JWT — identical in shape
    to password login, so the frontend reuses the same post-login path.

    - ``503`` when ``GOOGLE_CLIENT_ID`` is not configured (Google sign-in off).
    - ``401`` for an invalid/unverifiable credential or an unverified email.
    """
    # ``request`` is required by slowapi for the per-IP (shared login) limit.
    settings = get_settings()
    if not settings.google_client_id:
        logger.warning("POST /auth/google called but GOOGLE_CLIENT_ID is unset")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured",
        )

    try:
        # verify_oauth2_token does blocking network I/O (fetches Google's certs),
        # so run it off the event loop. It raises ValueError on any verification
        # failure (bad signature, wrong audience, expired token).
        #
        # clock_skew_in_seconds defaults to 0, which rejects a token whose `iat`
        # is even one second ahead of us ("Token used too early") — routine when
        # the host clock drifts, and near-guaranteed inside a VM/WSL container
        # whose clock lags after a suspend. The signature and audience checks are
        # what actually secure this; a few seconds of leeway on the timestamps
        # costs nothing against a ~1h token.
        idinfo = await asyncio.to_thread(
            id_token.verify_oauth2_token,
            payload.credential,
            google_requests.Request(),
            settings.google_client_id,
            clock_skew_in_seconds=GOOGLE_CLOCK_SKEW_SECONDS,
        )
    except (ValueError, GoogleAuthError) as exc:
        logger.warning("Rejected Google credential: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google credential",
        ) from exc

    # Trust an email only if Google asserts it is verified (linking-by-email
    # safety, per D3). Also require the identifying claims to be present.
    if not idinfo.get("email_verified") or not idinfo.get("email") or not idinfo.get(
        "sub"
    ):
        logger.warning("Google credential missing verified email/sub")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google credential",
        )

    auth_service = AuthService(session)
    user = await auth_service.authenticate_google_user(idinfo)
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
