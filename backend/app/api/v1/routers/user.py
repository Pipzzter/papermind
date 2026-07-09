"""Users / profile API router — current-user profile and Gemini key management.

All routes here require authentication.
"""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentAdmin, CurrentUser
from app.core.security import decrypt_secret, encrypt_secret
from app.db.session import get_session
from app.models.document import Document
from app.models.subject import Subject
from app.models.user import User
from app.schemas.profile import ProfileStats, PublicProfile
from app.schemas.user import (
    GeminiKeyReveal,
    GeminiKeyStatus,
    GeminiKeyUpdate,
    UsernameAvailability,
    UsernameUpdate,
    UserProfile,
    UserProfileUpdate,
    UserSummary,
)
from app.services.profile import GITHUB_ERROR_DETAIL, GithubUrlError, normalize_github_url
from app.services.username import (
    RESERVED_USERNAMES,
    UsernameError,
    is_username_taken,
    normalize_username,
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
        bio=user.bio,
        github_url=user.github_url,
        has_gemini_key=bool(user.gemini_api_key_encrypted),
        is_admin=bool(user.is_admin),
    )


@router.get("/me", response_model=UserProfile)
async def get_me(user: CurrentUser) -> UserProfile:
    """Return the authenticated user's profile + whether a Gemini key is set."""
    return _profile(user)


@router.patch("/me", response_model=UserProfile)
async def update_me(
    payload: UserProfileUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> UserProfile:
    """Update the caller's profile fields (CONTRACTS C3, DECISIONS D4).

    Accepts any subset of ``full_name`` / ``bio`` / ``github_url``; only fields
    present in the body are applied, and an explicit ``null``/``""`` clears the
    stored value. ``github_url`` is normalized to ``https://github.com/<handle>``
    (bare handle or full github.com URL); any other host / invalid handle is a
    **422** with a friendly message. Returns the updated profile.
    """
    updates = payload.model_dump(exclude_unset=True)

    if "full_name" in updates:
        # "" (after strip) or null -> None (clears).
        user.full_name = updates["full_name"] or None
    if "bio" in updates:
        user.bio = updates["bio"] or None
    if "github_url" in updates:
        try:
            user.github_url = normalize_github_url(updates["github_url"])
        except GithubUrlError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=GITHUB_ERROR_DETAIL,
            ) from exc

    session.add(user)
    await session.commit()
    await session.refresh(user)
    logger.info("Updated profile for user_id=%s", user.id)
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


@router.get("/{username}", response_model=PublicProfile)
async def get_public_profile(
    username: str,
    caller: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> PublicProfile:
    """Public profile at ``/u/:username`` (CONTRACTS C3, PRODUCT §4.11).

    Auth required (v3's only logged-out surfaces are auth + landing). Resolves the
    handle case-insensitively; a reserved handle or an unknown user is a **404**.
    Returns the user's public identity (never email/private data), their owned
    **public** spaces (same shape as ``/subjects/public``, computed for the
    caller), and two honest stats. Declared LAST so the static ``/users/...``
    routes win the match.
    """
    # Import here (not at module load) to avoid a router import cycle: subjects.py
    # imports schemas only, so this is safe, but keeping it local documents that
    # user.py consumes the subjects row-builder rather than owning it.
    from app.api.v1.routers.subjects import build_subject_responses

    normalized = normalize_username(username)
    # Reserved handles are URL namespaces (/u, /space, /join, /me): never a user.
    if normalized in RESERVED_USERNAMES:
        raise HTTPException(status_code=404, detail="User not found")

    profile_user = (
        await session.execute(
            select(User).where(func.lower(User.username) == normalized)
        )
    ).scalar_one_or_none()
    if profile_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    # The user's OWNED public spaces, computed per-caller via the shared builder
    # (owner UserRef, is_subscribed, counts — no duplicated count subqueries).
    spaces = await build_subject_responses(
        session,
        where=(Subject.owner_id == profile_user.id) & Subject.is_global.is_(True),
        caller=caller,
        order_by=Subject.name,
    )

    # Shared documents: their is_global docs living in is_global spaces.
    shared_documents = (
        await session.execute(
            select(func.count(Document.id))
            .join(Subject, Subject.id == Document.subject_id)
            .where(
                Document.owner_id == profile_user.id,
                Document.is_global.is_(True),
                Subject.is_global.is_(True),
            )
        )
    ).scalar() or 0

    return PublicProfile(
        username=profile_user.username,
        full_name=profile_user.full_name,
        avatar_url=profile_user.avatar_url,
        bio=profile_user.bio,
        github_url=profile_user.github_url,
        created_at=profile_user.created_at,
        stats=ProfileStats(
            public_spaces=len(spaces), shared_documents=shared_documents
        ),
        spaces=spaces,
    )
