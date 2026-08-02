"""Users / profile API router — current-user profile and AI key management.

All routes here require authentication.

AI keys (Session: OpenAI support)
=================================
A user may store a key for **each** provider and pick which one runs their
requests. The generic routes are the real implementation::

    PUT    /users/me/ai-keys/{provider}   validate live, then store encrypted
    GET    /users/me/ai-keys/{provider}   owner-only plaintext reveal (D5)
    DELETE /users/me/ai-keys/{provider}   remove (and re-point the preference)
    PUT    /users/me/ai-provider          set the default provider

The older ``/users/me/gemini-key`` trio is kept verbatim as a thin delegate:
shipped frontends call it, and a URL is a contract. Nothing here re-implements
provider resolution — that lives in ``services/agents/providers/orchestrator.py``.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentAdmin, CurrentUser
from app.core.security import encrypt_secret
from app.db.session import get_session
from app.models.document import Document
from app.models.subject import Subject
from app.models.user import User
from app.schemas.profile import ProfileStats, PublicProfile
from app.schemas.user import (
    AIKeyReveal,
    AIKeyStatus,
    AIKeyUpdate,
    AIProviderUpdate,
    UsernameAvailability,
    UsernameUpdate,
    UserProfile,
    UserProfileUpdate,
    UserSummary,
)
from app.services.agents.providers import (
    PROVIDER_LABELS,
    AIProvider,
    available_providers,
    default_provider,
    get_user_key,
    validate_key,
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

#: Which ``User`` column stores each provider's encrypted key. Mirrors the
#: orchestrator's read-side map; this router is the only *writer*, so it keeps
#: its own copy rather than reaching into another module's private name.
_KEY_COLUMNS: dict[AIProvider, str] = {
    AIProvider.GEMINI: "gemini_api_key_encrypted",
    AIProvider.OPENAI: "openai_api_key_encrypted",
}


def _require_known_provider(provider: str) -> AIProvider:
    """Parse a ``{provider}`` path segment, or raise 422.

    422 (not 404) because the failure is a bad *value* in an otherwise valid
    request — the same status the body-level ``Literal`` would produce — and a
    404 here would read as "no such user route", which is misleading.
    """
    parsed = AIProvider.parse(provider)
    if parsed is None:
        known = ", ".join(p.value for p in AIProvider)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown AI provider '{provider}'. Choose one of: {known}.",
        )
    return parsed


def _key_status(user: User, provider: AIProvider) -> AIKeyStatus:
    """Build the post-write/delete key-state response for ``user``."""
    return AIKeyStatus(
        provider=provider.value,
        has_key=bool(getattr(user, _KEY_COLUMNS[provider], None)),
        has_gemini_key=bool(user.gemini_api_key_encrypted),
        has_openai_key=bool(user.openai_api_key_encrypted),
    )


def _profile(user: User) -> UserProfile:
    """Build the profile response for ``user`` (single source of shape)."""
    effective = default_provider(user)
    return UserProfile(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        username=user.username,
        avatar_url=user.avatar_url,
        bio=user.bio,
        github_url=user.github_url,
        has_gemini_key=bool(user.gemini_api_key_encrypted),
        has_openai_key=bool(user.openai_api_key_encrypted),
        # The EFFECTIVE default, not the raw column: a preference whose key was
        # deleted must never be echoed back as if it still applied.
        ai_provider=effective.value if effective else None,
        available_providers=[p.value for p in available_providers(user)],
        is_admin=bool(user.is_admin),
    )


@router.get("/me", response_model=UserProfile)
async def get_me(user: CurrentUser) -> UserProfile:
    """Return the authenticated user's profile + their AI key/provider state."""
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


@router.put("/me/ai-keys/{provider}", response_model=AIKeyStatus)
async def set_ai_key(
    provider: str,
    payload: AIKeyUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> AIKeyStatus:
    """Validate then store (encrypted) the caller's key for ``provider``.

    The key is checked **live** against that provider before being saved (one
    cheap ``models.list`` call), so a typo is caught here rather than surfacing
    as a mystery failure on the user's first chat. An invalid or unreachable key
    is a 422 naming the provider, and nothing is persisted. An unknown
    ``provider`` is also a 422 (see ``_require_known_provider``).

    Storing a key does NOT change the user's default provider: that is an
    explicit choice via ``PUT /users/me/ai-provider``. The orchestrator already
    falls back to whatever single key exists, so the first key a user adds
    becomes their effective default without any preference being written.
    """
    resolved = _require_known_provider(provider)
    label = PROVIDER_LABELS[resolved]

    try:
        await validate_key(resolved, payload.api_key)
    except Exception as exc:  # noqa: BLE001 - any client/network error => reject
        # NEVER log the submitted key itself — only the provider + the error.
        logger.info(
            "Rejected invalid %s key for user_id=%s: %s", resolved.value, user.id, exc
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Could not validate the provided {label} API key. Check the key "
                "and try again."
            ),
        ) from exc

    setattr(user, _KEY_COLUMNS[resolved], encrypt_secret(payload.api_key))
    session.add(user)
    await session.commit()
    logger.info("Stored %s key for user_id=%s", resolved.value, user.id)
    return _key_status(user, resolved)


@router.get("/me/ai-keys/{provider}", response_model=AIKeyReveal)
async def reveal_ai_key(provider: str, user: CurrentUser) -> AIKeyReveal:
    """Return the caller's own key for ``provider`` in plaintext (owner-only).

    Keys are stored under a reversible Fernet cipher, so their owner can reveal
    them on demand over this authenticated channel (DECISIONS D5) — the settings
    page uses this for the show/hide eye toggle. Returns ``null`` when no key is
    set, or when a rotated ENCRYPTION_KEY made the stored value undecryptable
    (``get_user_key`` returns None rather than raising). The plaintext is
    NEVER logged.
    """
    resolved = _require_known_provider(provider)
    return AIKeyReveal(api_key=get_user_key(user, resolved))


@router.delete("/me/ai-keys/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_ai_key(
    provider: str,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Remove the caller's stored key for ``provider`` (204, idempotent).

    If the removed provider was also the stored default, the preference is
    re-pointed at a remaining key (or cleared when none is left) **in the same
    transaction**. The orchestrator already ignores a dangling preference, but
    leaving one behind would make ``GET /users/me`` and the database disagree,
    and would silently resurrect the old default if that key were re-added.
    """
    resolved = _require_known_provider(provider)
    setattr(user, _KEY_COLUMNS[resolved], None)

    if AIProvider.parse(user.ai_provider) is resolved:
        # Recomputed AFTER clearing the column, so it can't pick the dead one.
        remaining = available_providers(user)
        user.ai_provider = remaining[0].value if remaining else None

    session.add(user)
    await session.commit()
    logger.info("Removed %s key for user_id=%s", resolved.value, user.id)


@router.put("/me/ai-provider", response_model=UserProfile)
async def set_ai_provider(
    payload: AIProviderUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> UserProfile:
    """Set which provider runs the caller's requests by default.

    422 when the caller holds no key for that provider: a preference we cannot
    honor is worse than none, because the orchestrator would silently fall back
    to the other model and the user would never learn their pick did nothing.
    Returns the full profile so the client refreshes ``ai_provider`` /
    ``available_providers`` from one response.
    """
    # The Literal on AIProviderUpdate already rejected anything unparseable.
    resolved = AIProvider.parse(payload.provider)
    if resolved not in available_providers(user):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"No {PROVIDER_LABELS[resolved]} API key is set on your profile. "
                "Add one before making it your default."
            ),
        )

    user.ai_provider = resolved.value
    session.add(user)
    await session.commit()
    logger.info("Set default AI provider=%s for user_id=%s", resolved.value, user.id)
    return _profile(user)


# --------------------------------------------------------------------------- #
# Back-compat: the Gemini-only routes that predate multi-provider support.
# Shipped frontends still call these, so they delegate to the generic handlers
# above rather than duplicating validation/storage logic. Their responses are
# unchanged (``AIKeyStatus`` still carries ``has_gemini_key``; ``AIKeyReveal`` is
# still ``{"api_key": ...}``).
# --------------------------------------------------------------------------- #
@router.put("/me/gemini-key", response_model=AIKeyStatus)
async def set_gemini_key(
    payload: AIKeyUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> AIKeyStatus:
    """Validate then store (encrypted) the caller's Gemini API key."""
    return await set_ai_key(AIProvider.GEMINI.value, payload, user, session)


@router.get("/me/gemini-key", response_model=AIKeyReveal)
async def reveal_gemini_key(user: CurrentUser) -> AIKeyReveal:
    """Return the caller's own Gemini API key in plaintext (owner-only reveal)."""
    return await reveal_ai_key(AIProvider.GEMINI.value, user)


@router.delete("/me/gemini-key", status_code=status.HTTP_204_NO_CONTENT)
async def delete_gemini_key(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Remove the caller's stored Gemini API key."""
    await delete_ai_key(AIProvider.GEMINI.value, user, session)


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
