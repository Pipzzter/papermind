import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Optional

from app.core.config import get_settings
from app.core.security import create_access_token, get_password_hash, verify_password
from app.models import user as user_models
from app.schemas.auth import Token
from app.schemas.user import UserCreate, UserRead
from app.services.user import UserService
from fastapi import HTTPException, status
from pydantic.v1 import EmailStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


def _is_admin_email(email: str) -> bool:
    """Return True if ``email`` is in the configured ADMIN_EMAILS allow-list."""
    return email.lower() in get_settings().admin_emails


def hash_reset_token(token: str) -> str:
    """SHA-256 hex digest of a password-reset token.

    We persist only this digest (never the raw token), and look users up by it on
    reset. A digest is fine here (not a slow password hash) because the token is
    high-entropy (``secrets.token_urlsafe(32)``) and short-lived.
    """
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.user_service = UserService(session)

    async def authenticate_user(self, email: str, password: str) -> user_models.User:
        user = await self.user_service.get_by_email(email)
        logger.info("Authenticating user %s", email)
        if not user or not verify_password(password, user.hashed_password):
            logger.warning("Failed authentication for %s", email)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
            )
        # Promote pre-existing accounts whose email is (now) in ADMIN_EMAILS, so
        # bootstrapping an admin does not require re-registration.
        if _is_admin_email(user.email) and not user.is_admin:
            user.is_admin = True
            self.session.add(user)
            await self.session.commit()
            await self.session.refresh(user)
            logger.info("Promoted user %s to admin via ADMIN_EMAILS", user.email)
        return user

    async def register_user(self, payload: UserCreate) -> UserRead:
        user = await self.user_service.get_by_email(EmailStr(payload.email))
        logger.debug("Registering user %s", payload.email)
        if user:
            logger.warning("Registration attempt for existing email %s", payload.email)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already registered",
            )
        hashed_password = get_password_hash(payload.password)
        try:
            return await self.user_service.create_user(
                payload,
                hashed_password=hashed_password,
                is_admin=_is_admin_email(str(payload.email)),
            )
        except IntegrityError as exc:
            # A concurrent request may have inserted the same email between the
            # existence check above and this commit; the unique constraint on
            # ``users.email`` turns that race into a clean 409 instead of a 500.
            logger.warning(
                "Race on registration for email %s (unique violation)", payload.email
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already registered",
            ) from exc

    async def create_password_reset_token(self, email: str) -> Optional[str]:
        """Generate + store a password-reset token for ``email``.

        Returns the raw token (to be emailed) when the user exists, or ``None``
        when it does not — the caller ALWAYS returns a generic 200 either way so
        this method never reveals account existence. Only the SHA-256 hash of the
        token and its expiry are persisted; the raw token is not stored.
        """
        user = await self.user_service.get_by_email(email)
        if user is None:
            logger.info("Password-reset requested for unknown email %s", email)
            return None

        settings = get_settings()
        token = secrets.token_urlsafe(32)
        user.reset_token_hash = hash_reset_token(token)
        user.reset_token_expires_at = datetime.now(UTC) + timedelta(
            minutes=settings.password_reset_token_ttl_minutes
        )
        self.session.add(user)
        await self.session.commit()
        logger.info("Issued password-reset token for user %s", user.email)
        return token

    async def reset_password(self, token: str, new_password: str) -> None:
        """Consume a reset token and set a new password.

        Finds the user whose stored hash matches ``token`` AND whose token has not
        expired; raises 400 otherwise (invalid or expired — same message, no
        enumeration). On success the new password hash is stored and the reset
        fields are cleared so the token cannot be reused.
        """
        token_hash = hash_reset_token(token)
        result = await self.session.execute(
            select(user_models.User).where(
                user_models.User.reset_token_hash == token_hash
            )
        )
        user = result.scalar_one_or_none()

        now = datetime.now(UTC)
        expires_at = user.reset_token_expires_at if user else None
        # Normalise to aware UTC before comparing (Postgres may hand back a naive
        # datetime depending on the driver/session configuration).
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)

        if user is None or expires_at is None or expires_at <= now:
            logger.warning("Invalid or expired password-reset token presented")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired token",
            )

        user.hashed_password = get_password_hash(new_password)
        # Clear the reset fields so the token cannot be reused.
        user.reset_token_hash = None
        user.reset_token_expires_at = None
        self.session.add(user)
        await self.session.commit()
        logger.info("Password reset completed for user %s", user.email)

    @staticmethod
    def generate_token(
        user_id: int, expires_delta: Optional[timedelta] = None
    ) -> Token:
        logger.debug("Generating token for user_id=%s", user_id)
        token = create_access_token(user_id, expires_delta)
        return Token(access_token=token, token_type="bearer")
