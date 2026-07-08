import logging
from datetime import timedelta
from typing import Optional

from app.core.config import get_settings
from app.core.security import create_access_token, get_password_hash, verify_password
from app.models import user as user_models
from app.schemas.auth import Token
from app.schemas.user import UserCreate, UserRead
from app.services.user import UserService
from fastapi import HTTPException, status
from pydantic.v1 import EmailStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


def _is_admin_email(email: str) -> bool:
    """Return True if ``email`` is in the configured ADMIN_EMAILS allow-list."""
    return email.lower() in get_settings().admin_emails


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

    @staticmethod
    def generate_token(
        user_id: int, expires_delta: Optional[timedelta] = None
    ) -> Token:
        logger.debug("Generating token for user_id=%s", user_id)
        token = create_access_token(user_id, expires_delta)
        return Token(access_token=token, token_type="bearer")
