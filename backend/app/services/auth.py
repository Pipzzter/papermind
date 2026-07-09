import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Optional

from app.core.config import get_settings
from app.core.security import create_access_token, get_password_hash, verify_password
from app.models import user as user_models
from app.schemas.auth import Token
from app.schemas.user import UserCreate, UserRead
from app.services.user import UserService
from app.services.username import is_username_taken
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
        # A Google-only account has ``hashed_password IS NULL`` — reject password
        # login for it cleanly (as invalid credentials) instead of passing None to
        # ``verify_password`` (which would crash). Same generic message so this
        # cannot be used to probe which accounts are Google-only.
        if (
            not user
            or user.hashed_password is None
            or not verify_password(password, user.hashed_password)
        ):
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

    async def authenticate_google_user(
        self, idinfo: dict[str, Any]
    ) -> user_models.User:
        """Resolve (or create) the app user for a *verified* Google ID token.

        ``idinfo`` is the already-verified claim dict from
        ``google.oauth2.id_token.verify_oauth2_token`` — the caller MUST have
        verified the signature/audience and checked ``email_verified`` before
        calling this. Resolution follows DECISIONS D3:

        1. A user with this ``google_id`` (Google ``sub``) exists -> log in.
        2. Else a user with this verified ``email`` exists -> link (set
           ``google_id``; fill ``avatar_url``/``full_name`` only if empty) and
           log in. Safe because Google asserted ``email_verified``.
        3. Else create a new Google-only user (``hashed_password = NULL``).

        Admin bootstrap (ADMIN_EMAILS) is applied the same way as password
        login/registration so a Google sign-in for an admin email is an admin.
        """
        google_id = str(idinfo["sub"])
        email = str(idinfo["email"])
        full_name = idinfo.get("name")
        avatar_url = idinfo.get("picture")

        # 1) Existing Google account (by sub).
        result = await self.session.execute(
            select(user_models.User).where(
                user_models.User.google_id == google_id
            )
        )
        user = result.scalar_one_or_none()
        if user is not None:
            logger.info("Google login for existing google_id user %s", user.email)
            return await self._maybe_promote_admin(user)

        # 2) Existing account with the same (verified) email -> link it.
        existing = await self.user_service.get_by_email(email)
        if existing is not None:
            existing.google_id = google_id
            if not existing.avatar_url and avatar_url:
                existing.avatar_url = avatar_url
            if not existing.full_name and full_name:
                existing.full_name = full_name
            self.session.add(existing)
            try:
                await self.session.commit()
            except IntegrityError as exc:
                # A concurrent Google sign-in linked the same google_id first.
                await self.session.rollback()
                logger.warning("Race linking google_id for %s; retrying", email)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Account link conflict, please retry",
                ) from exc
            await self.session.refresh(existing)
            logger.info("Linked Google identity to existing user %s", existing.email)
            return await self._maybe_promote_admin(existing)

        # 3) New Google-only user (no password).
        new_user = user_models.User(
            email=email,
            hashed_password=None,
            full_name=full_name,
            google_id=google_id,
            avatar_url=avatar_url,
            is_admin=_is_admin_email(email),
        )
        self.session.add(new_user)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            # Race: another request created a user with this email/google_id
            # between our lookups and this insert. Fall back to loading it.
            await self.session.rollback()
            logger.warning("Race creating Google user %s; reloading", email)
            reloaded = await self.user_service.get_by_email(email)
            if reloaded is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Account creation conflict, please retry",
                ) from exc
            return await self._maybe_promote_admin(reloaded)
        await self.session.refresh(new_user)
        logger.info("Created new Google user %s", new_user.email)
        return new_user

    async def _maybe_promote_admin(
        self, user: user_models.User
    ) -> user_models.User:
        """Promote ``user`` to admin if their email is in ADMIN_EMAILS."""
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
        # ``payload.username`` is already normalized + format-validated (or None)
        # by the UserCreate schema. Reject a duplicate handle up front; the unique
        # index on ``users.username`` is the backstop for the concurrent race.
        if payload.username is not None and await is_username_taken(
            self.session, payload.username
        ):
            logger.warning("Registration attempt with taken username")
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That username is taken",
            )
        hashed_password = get_password_hash(payload.password)
        try:
            return await self.user_service.create_user(
                payload,
                hashed_password=hashed_password,
                is_admin=_is_admin_email(str(payload.email)),
            )
        except IntegrityError as exc:
            # A concurrent request raced us on a UNIQUE column (email or username)
            # between the checks above and this commit; ``create_user`` already
            # rolled back. Disambiguate via the email so the 409 message is
            # accurate instead of a 500.
            logger.warning(
                "Race on registration for %s (unique violation)", payload.email
            )
            if (
                await self.user_service.get_by_email(str(payload.email))
                is not None
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email already registered",
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That username is taken",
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
