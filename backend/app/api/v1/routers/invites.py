"""Invite-links API router (DECISIONS D3, CONTRACTS C2).

Owner endpoints (mint / list / revoke) live under ``/subjects/{subject_id}/…``
and require space ownership; the invitee endpoints (public preview + accept)
live at the top level under ``/invites/{token}``. The router is mounted at ``""``
(like documents/folders) so it can own both prefixes.

Preview must work for logged-out visitors, so it uses a bespoke *optional*-user
dependency: a present-and-valid Bearer token is decoded (to compute
``already_member``), but a missing/invalid token yields ``None`` rather than 401.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.core.ratelimit import limiter
from app.core.security import decode_access_token
from app.db.session import get_session
from app.models.subject import Subject
from app.models.subject_invite import SubjectInvite
from app.models.user import User
from app.schemas.invite import (
    InviteAcceptResponse,
    InviteCreate,
    InvitePreview,
    InviteResponse,
    UserRef,
)
from app.services.access import require_subject_owner
from app.services.invite import (
    active_invites,
    claim_invite_use,
    create_invite,
    get_invite_by_token,
    invalid_reason,
    is_member,
    load_owner,
    member_count,
    revoke_invite,
)

logger = logging.getLogger(__name__)
router = APIRouter()
settings = get_settings()

# User-facing copy for a token that maps to no invite. We deliberately do NOT
# distinguish "never existed" from "deleted" (CONTRACTS C2).
_UNKNOWN_INVITE_DETAIL = "This invite link is not valid"
_INACTIVE_INVITE_DETAIL = "This invite link is no longer active"

# Optional-auth scheme: ``auto_error=False`` so an ABSENT token returns ``None``
# instead of raising 401 (the public preview must serve guests).
_optional_oauth2 = OAuth2PasswordBearer(
    tokenUrl=f"{settings.api_v1_prefix}/auth/token", auto_error=False
)


async def get_optional_user(
    token: Annotated[str | None, Depends(_optional_oauth2)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> User | None:
    """Resolve the caller from a Bearer JWT if present/valid, else ``None``.

    Never raises for a missing or invalid token — the preview endpoint treats
    anyone it cannot identify as a guest.
    """
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        user_id = int(payload.get("sub"))
    except (ValueError, TypeError):
        return None
    result = await session.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


OptionalCurrentUser = Annotated[User | None, Depends(get_optional_user)]


def _to_invite_response(invite: SubjectInvite) -> InviteResponse:
    """Serialize an invite for its owner, building the pre-made share URL."""
    base = settings.frontend_base_url.rstrip("/")
    return InviteResponse(
        id=invite.id,
        token=invite.token,
        url=f"{base}/join/{invite.token}",
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        max_uses=invite.max_uses,
        use_count=invite.use_count or 0,
        revoked_at=invite.revoked_at,
        is_active=invite.is_active,
    )


async def _load_subject_or_404(session: AsyncSession, subject_id: int) -> Subject:
    """Load the invite's subject; a missing one is reported as an invalid link.

    (An invite's ``subject_id`` FK is ON DELETE CASCADE, so a live invite always
    has a subject — this guard is defensive and keeps preview/accept 404-clean.)
    """
    result = await session.execute(
        select(Subject).where(Subject.id == subject_id)
    )
    subject = result.scalar_one_or_none()
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_UNKNOWN_INVITE_DETAIL
        )
    return subject


# --------------------------------------------------------------------------- #
# Owner endpoints — mint / list / revoke (require space ownership).
# --------------------------------------------------------------------------- #


@router.post(
    "/subjects/{subject_id}/invites",
    response_model=InviteResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("30/minute")
async def create_subject_invite(
    request: Request,
    subject_id: int,
    data: InviteCreate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> InviteResponse:
    """Mint a new invite link for a space. Owner only (403 non-owner, 404 missing)."""
    subject = await require_subject_owner(session, subject_id, user)
    invite = await create_invite(
        session,
        subject=subject,
        user=user,
        expires_in_days=data.expires_in_days,
        max_uses=data.max_uses,
    )
    return _to_invite_response(invite)


@router.get(
    "/subjects/{subject_id}/invites",
    response_model=list[InviteResponse],
)
async def list_subject_invites(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> list[InviteResponse]:
    """List a space's ACTIVE invites, newest first. Owner only.

    Revoked / expired / exhausted links are omitted (CONTRACTS C2).
    """
    await require_subject_owner(session, subject_id, user)
    invites = await active_invites(session, subject_id)
    return [_to_invite_response(i) for i in invites]


@router.delete(
    "/subjects/{subject_id}/invites/{invite_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def revoke_subject_invite(
    subject_id: int,
    invite_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Revoke an invite link. Owner only; idempotent.

    404 when no invite with that id belongs to this subject (which also blocks
    revoking another space's invite by id).
    """
    await require_subject_owner(session, subject_id, user)
    invite = await revoke_invite(
        session, subject_id=subject_id, invite_id=invite_id
    )
    if invite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invite link not found"
        )


# --------------------------------------------------------------------------- #
# Invitee endpoints — public preview + authed accept (top-level /invites/…).
# --------------------------------------------------------------------------- #


@router.get("/invites/{token}", response_model=InvitePreview)
@limiter.limit("30/minute")
async def preview_invite(
    request: Request,
    token: str,
    user: OptionalCurrentUser,
    session: AsyncSession = Depends(get_session),
) -> InvitePreview:
    """Public preview of an invite (guests AND authed users; no 401).

    Reveals only the space name, its owner, and a member count — never any
    documents (DECISIONS D3). ``already_member`` is false for guests and for a
    signed-in non-member; true for the owner or an existing member. Unknown
    token → 404 (we don't distinguish never-existed from deleted).
    """
    invite = await get_invite_by_token(session, token)
    if invite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_UNKNOWN_INVITE_DETAIL
        )

    subject = await _load_subject_or_404(session, invite.subject_id)
    owner = await load_owner(session, subject.owner_id)
    reason = invalid_reason(invite)

    already = False
    if user is not None:
        already = subject.owner_id == user.id or await is_member(
            session, subject.id, user.id
        )

    return InvitePreview(
        subject_name=subject.name,
        owner=UserRef.model_validate(owner) if owner is not None else None,
        member_count=await member_count(session, subject.id),
        valid=reason is None,
        reason=reason,
        already_member=already,
    )


@router.post("/invites/{token}/accept", response_model=InviteAcceptResponse)
@limiter.limit("10/minute")
async def accept_invite_endpoint(
    request: Request,
    token: str,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> InviteAcceptResponse:
    """Accept an invite (auth required). Idempotent for owner/existing members.

    Validation order (CONTRACTS C2): 404 unknown token → 410 revoked/expired/
    exhausted → owner accepting own link (200, no change) → existing member (200,
    no change) → else claim a seat via the atomic max-uses guard (0 rows left →
    410), add the ``subject_members`` row, and record a ``member_joined`` event.
    """
    invite = await get_invite_by_token(session, token)
    if invite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_UNKNOWN_INVITE_DETAIL
        )

    if invalid_reason(invite) is not None:
        raise HTTPException(
            status_code=status.HTTP_410_GONE, detail=_INACTIVE_INVITE_DETAIL
        )

    subject = await _load_subject_or_404(session, invite.subject_id)
    owner = await load_owner(session, subject.owner_id)
    owner_username = owner.username if owner is not None else None

    def _response(already_member: bool) -> InviteAcceptResponse:
        return InviteAcceptResponse(
            subject_id=subject.id,
            owner_username=owner_username,
            slug=subject.slug,
            name=subject.name,
            already_member=already_member,
        )

    # Owner or existing member: nothing to do — accept is idempotent (no seat
    # consumed, no activity recorded).
    if subject.owner_id == user.id or await is_member(session, subject.id, user.id):
        return _response(already_member=True)

    # Fresh join: the atomic guard claims a seat (or reports the link exhausted
    # if it was capped and lost the race), adds membership + records activity.
    claimed = await claim_invite_use(session, invite=invite, user=user)
    if not claimed:
        raise HTTPException(
            status_code=status.HTTP_410_GONE, detail=_INACTIVE_INVITE_DETAIL
        )
    await session.commit()
    return _response(already_member=False)
