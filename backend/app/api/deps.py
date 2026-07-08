"""Shared FastAPI dependencies — current-user authentication.

Reads the ``Authorization: Bearer <jwt>`` header, decodes the JWT, and loads the
matching ``User`` from the database. Raises 401 for any missing/invalid token or
unknown user. Use ``CurrentUser`` (an ``Annotated`` alias) in route signatures.
"""

import logging
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import get_session
from app.models.user import User

logger = logging.getLogger(__name__)

settings = get_settings()

# tokenUrl is relative to the server root; it must include the API v1 prefix so
# that interactive docs and OAuth2 clients hit the real login endpoint.
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.api_v1_prefix}/auth/token"
)

_CREDENTIALS_EXCEPTION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> User:
    """Resolve the authenticated ``User`` from a Bearer JWT, or raise 401."""
    try:
        payload = decode_access_token(token)
    except ValueError:
        logger.warning("Rejected request with invalid JWT")
        raise _CREDENTIALS_EXCEPTION

    subject = payload.get("sub")
    if subject is None:
        raise _CREDENTIALS_EXCEPTION

    try:
        user_id = int(subject)
    except (TypeError, ValueError):
        raise _CREDENTIALS_EXCEPTION

    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        logger.warning("JWT referenced unknown user_id=%s", user_id)
        raise _CREDENTIALS_EXCEPTION

    return user


# Convenience alias for route signatures: `user: CurrentUser`.
CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_current_admin(user: CurrentUser) -> User:
    """Require the authenticated user to be an admin, else raise 403."""
    if not getattr(user, "is_admin", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required",
        )
    return user


# Convenience alias for admin-only route signatures: `user: CurrentAdmin`.
CurrentAdmin = Annotated[User, Depends(get_current_admin)]
