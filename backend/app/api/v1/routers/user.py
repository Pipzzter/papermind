"""Users / profile API router — current-user profile and Gemini key management.

All routes here require authentication.
"""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentAdmin, CurrentUser
from app.core.security import decrypt_secret, encrypt_secret
from app.db.session import get_session
from app.models.user import User
from app.schemas.user import (
    GeminiKeyReveal,
    GeminiKeyStatus,
    GeminiKeyUpdate,
    UsernameAvailability,
    UsernameUpdate,
    UserProfile,
    UserSummary,
)
from app.services.username import (
    UsernameError,
    is_username_taken,
    validate_username,
)

logger = logging.getLogger(__name__)
router = APIRouter()

# How long to wait when validating a submitted Gemini key (milliseconds).
_GEMINI_VALIDATE_TIMEOUT_MS = 5000


def _validate_gemini_key_sync(api_key: str) -> None:
    """Make one cheap Gemini call to verify the key works; raise on failure.

    Uses the official ``google-genai`` client directly (a lightweight
    ``models.list`` call) with a short HTTP timeout. Any error (bad key, network,
    timeout) is surfaced to the caller, which maps it to a 422. Runs synchronously
    — call it via ``asyncio.to_thread`` so the event loop is not blocked.
    """
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=_GEMINI_VALIDATE_TIMEOUT_MS),
    )
    # ``list`` returns a lazy pager; force at least one page so an invalid key
    # actually raises here rather than on first real use.
    next(iter(client.models.list()), None)


def _profile(user: User) -> UserProfile:
    """Build the profile response for ``user`` (single source of shape)."""
    return UserProfile(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        username=user.username,
        avatar_url=user.avatar_url,
        has_gemini_key=bool(user.gemini_api_key_encrypted),
        is_admin=bool(user.is_admin),
    )


@router.get("/me", response_model=UserProfile)
async def get_me(user: CurrentUser) -> UserProfile:
    """Return the authenticated user's profile + whether a Gemini key is set."""
    return _profile(user)


@router.get("/username-available", response_model=UsernameAvailability)
async def username_available(
    u: str,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> UsernameAvailability:
    """Live availability/validity check for a candidate handle (picker UI).

    ``valid`` reflects the format/reserved rules; ``available`` is whether it is
    free (the caller's own current handle reads as available to them). This is a
    convenience for inline feedback — the authoritative checks still run on
    ``PUT /users/me/username`` (422 bad, 409 taken).
    """
    try:
        normalized = validate_username(u)
    except UsernameError:
        return UsernameAvailability(available=False, valid=False)
    taken = await is_username_taken(session, normalized, exclude_user_id=user.id)
    return UsernameAvailability(available=not taken, valid=True)


@router.put("/me/username", response_model=UserProfile)
async def set_username(
    payload: UsernameUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> UserProfile:
    """Set (or change) the caller's URL handle.

    The body is format/reserved-validated by the ``UsernameUpdate`` schema (422 on
    a bad or reserved value); here we enforce uniqueness (409 if another user
    already holds it) and persist. Returns the updated profile.
    """
    # payload.username is already normalized + validated by UsernameUpdate.
    if await is_username_taken(session, payload.username, exclude_user_id=user.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That username is taken",
        )
    user.username = payload.username
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        # A concurrent set of the same handle between the check and commit trips
        # the unique index; map it to a clean 409 instead of a 500.
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That username is taken",
        ) from exc
    await session.refresh(user)
    logger.info("Set username for user_id=%s", user.id)
    return _profile(user)


@router.put("/me/gemini-key", response_model=GeminiKeyStatus)
async def set_gemini_key(
    payload: GeminiKeyUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> GeminiKeyStatus:
    """Validate then store (encrypted) the caller's Gemini API key.

    The key is checked against the Gemini API before being saved; an invalid or
    unreachable key is rejected with 422 so a broken key is never persisted.
    """
    try:
        await asyncio.to_thread(_validate_gemini_key_sync, payload.api_key)
    except Exception as exc:  # noqa: BLE001 - any client/network error => reject
        logger.info("Rejected invalid Gemini key for user_id=%s: %s", user.id, exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Could not validate the provided Gemini API key. Check the key "
                "and try again."
            ),
        ) from exc

    user.gemini_api_key_encrypted = encrypt_secret(payload.api_key)
    session.add(user)
    await session.commit()
    logger.info("Stored Gemini key for user_id=%s", user.id)
    return GeminiKeyStatus(has_gemini_key=True)


@router.get("/me/gemini-key", response_model=GeminiKeyReveal)
async def reveal_gemini_key(user: CurrentUser) -> GeminiKeyReveal:
    """Return the caller's own Gemini API key in plaintext (owner-only reveal).

    The key is stored under a reversible Fernet cipher, so its owner can reveal
    it on demand over this authenticated channel (DECISIONS D5) — the settings
    page uses this for the show/hide eye toggle. Returns ``null`` when no key is
    set, or when a rotated ENCRYPTION_KEY made the stored value undecryptable
    (``decrypt_secret`` returns None rather than raising). The plaintext is
    NEVER logged.
    """
    encrypted = user.gemini_api_key_encrypted
    api_key = decrypt_secret(encrypted) if encrypted else None
    return GeminiKeyReveal(api_key=api_key)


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
    _admin: CurrentAdmin,
    session: AsyncSession = Depends(get_session),
) -> list[UserSummary]:
    """List all users. Admin only (returns every user's email — PII).

    Non-admins get 403. The frontend member picker adds members by exact email
    via the subjects router, so it does not depend on this listing.
    """
    result = await session.execute(select(User).order_by(User.email))
    return [UserSummary.model_validate(u) for u in result.scalars().all()]
