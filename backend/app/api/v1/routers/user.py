"""Users / profile API router — current-user profile and Gemini key management.

All routes here require authentication.
"""

import logging

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.security import encrypt_secret
from app.db.session import get_session
from app.models.user import User
from app.schemas.user import (
    GeminiKeyStatus,
    GeminiKeyUpdate,
    UserProfile,
    UserSummary,
)

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/me", response_model=UserProfile)
async def get_me(user: CurrentUser) -> UserProfile:
    """Return the authenticated user's profile + whether a Gemini key is set."""
    return UserProfile(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        has_gemini_key=bool(user.gemini_api_key_encrypted),
    )


@router.put("/me/gemini-key", response_model=GeminiKeyStatus)
async def set_gemini_key(
    payload: GeminiKeyUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> GeminiKeyStatus:
    """Store (encrypted) the caller's Gemini API key."""
    user.gemini_api_key_encrypted = encrypt_secret(payload.api_key)
    session.add(user)
    await session.commit()
    logger.info("Stored Gemini key for user_id=%s", user.id)
    return GeminiKeyStatus(has_gemini_key=True)


@router.delete("/me/gemini-key", status_code=status.HTTP_204_NO_CONTENT)
async def delete_gemini_key(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Remove the caller's stored Gemini API key."""
    user.gemini_api_key_encrypted = None
    session.add(user)
    await session.commit()
    logger.info("Removed Gemini key for user_id=%s", user.id)


@router.get("/", response_model=list[UserSummary])
async def list_users(
    _user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> list[UserSummary]:
    """List all users (used by the member picker). Auth required."""
    result = await session.execute(select(User).order_by(User.email))
    return [UserSummary.model_validate(u) for u in result.scalars().all()]
