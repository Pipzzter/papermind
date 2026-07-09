"""Invite-link service: mint, list, revoke, preview, and accept (CONTRACTS C2).

Encapsulates the token lifecycle for :class:`SubjectInvite` so the router stays
thin. An invite grants a plain ``subject_members`` row and nothing more
(DECISIONS D3). The critical bit is :func:`accept_invite`, whose **atomic
max-uses guard** (a conditional ``UPDATE ... WHERE use_count < max_uses``) makes
concurrent accepts of a capped link race-safe: the DB, not the app, decides who
gets the last seat.
"""

import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.subject import Subject
from app.models.subject_invite import SubjectInvite
from app.models.subject_member import SubjectMember
from app.models.user import User
from app.services.activity import record_activity

logger = logging.getLogger(__name__)

# Bytes of entropy for the raw URL-safe token (24 → 32 chars, well within the
# VARCHAR(64) column). Stored raw because an invite only confers membership.
_TOKEN_NBYTES = 24


def _new_token() -> str:
    return secrets.token_urlsafe(_TOKEN_NBYTES)


async def create_invite(
    session: AsyncSession,
    *,
    subject: Subject,
    user: User,
    expires_in_days: int | None,
    max_uses: int | None,
) -> SubjectInvite:
    """Mint a new invite for ``subject`` (caller must have verified ownership).

    ``expires_in_days`` is turned into a concrete ``expires_at`` (``None`` =
    never). The raw token is high-entropy, but on the astronomically unlikely
    event of a unique collision we regenerate once before giving up. Commits and
    returns the refreshed invite.
    """
    expires_at: datetime | None = None
    if expires_in_days is not None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=expires_in_days)

    for attempt in range(2):
        invite = SubjectInvite(
            subject_id=subject.id,
            token=_new_token(),
            created_by_user_id=user.id,
            expires_at=expires_at,
            max_uses=max_uses,
        )
        session.add(invite)
        try:
            await session.commit()
        except IntegrityError:
            # Almost certainly a token collision; rollback and retry once with a
            # fresh token. A second failure re-raises (something else is wrong).
            await session.rollback()
            if attempt == 1:
                raise
            continue
        await session.refresh(invite)
        return invite

    # Unreachable: the loop either returns or re-raises.
    raise RuntimeError("create_invite exhausted its retries")  # pragma: no cover


async def active_invites(
    session: AsyncSession, subject_id: int
) -> list[SubjectInvite]:
    """Return the subject's still-active invites, newest first.

    Revoked/expired/exhausted links are omitted. Revoked + expired are filtered
    in SQL; the uses-remaining check reuses the model's ``is_active`` property so
    the "active" definition lives in exactly one place.
    """
    now = datetime.now(timezone.utc)
    rows = await session.execute(
        select(SubjectInvite)
        .where(
            SubjectInvite.subject_id == subject_id,
            SubjectInvite.revoked_at.is_(None),
            or_(
                SubjectInvite.expires_at.is_(None),
                SubjectInvite.expires_at > now,
            ),
        )
        .order_by(SubjectInvite.created_at.desc(), SubjectInvite.id.desc())
    )
    return [inv for inv in rows.scalars().all() if inv.is_active]


async def get_invite_by_token(
    session: AsyncSession, token: str
) -> SubjectInvite | None:
    """Load an invite by its raw token (the preview/accept lookup)."""
    result = await session.execute(
        select(SubjectInvite).where(SubjectInvite.token == token)
    )
    return result.scalar_one_or_none()


async def revoke_invite(
    session: AsyncSession, *, subject_id: int, invite_id: int
) -> SubjectInvite | None:
    """Revoke ``invite_id`` if it belongs to ``subject_id``.

    Returns the invite (revoked, or already-revoked — idempotent) or ``None``
    when no such invite exists for this subject (router → 404). This scoping is
    what stops an owner revoking another space's invite by id.
    """
    result = await session.execute(
        select(SubjectInvite).where(
            SubjectInvite.id == invite_id,
            SubjectInvite.subject_id == subject_id,
        )
    )
    invite = result.scalar_one_or_none()
    if invite is None:
        return None
    if invite.revoked_at is None:
        invite.revoked_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(invite)
    return invite


def invalid_reason(invite: SubjectInvite) -> str | None:
    """Why an invite is dead: ``'revoked'`` | ``'expired'`` | ``'exhausted'``.

    Returns ``None`` when the invite is active. The order matches the accept
    validation order (revoked, then expired, then exhausted).
    """
    if invite.revoked_at is not None:
        return "revoked"
    expires_at = invite.expires_at
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            return "expired"
    if invite.max_uses is not None and (invite.use_count or 0) >= invite.max_uses:
        return "exhausted"
    return None


async def member_count(session: AsyncSession, subject_id: int) -> int:
    """Count explicit members of a subject (owner is NOT a member row)."""
    result = await session.execute(
        select(func.count(SubjectMember.user_id)).where(
            SubjectMember.subject_id == subject_id
        )
    )
    return result.scalar() or 0


async def is_member(session: AsyncSession, subject_id: int, user_id: int) -> bool:
    result = await session.execute(
        select(SubjectMember.user_id).where(
            SubjectMember.subject_id == subject_id,
            SubjectMember.user_id == user_id,
        )
    )
    return result.scalar_one_or_none() is not None


async def load_owner(session: AsyncSession, owner_id: int | None) -> User | None:
    """Load the subject owner (for the preview's ``owner`` UserRef)."""
    if owner_id is None:
        return None
    result = await session.execute(select(User).where(User.id == owner_id))
    return result.scalar_one_or_none()


async def claim_invite_use(
    session: AsyncSession, *, invite: SubjectInvite, user: User
) -> bool:
    """Atomically claim one use of ``invite`` and add ``user`` as a member.

    THE race-safe core (CONTRACTS C2): the conditional ``UPDATE`` increments
    ``use_count`` only while a seat remains, so two concurrent accepts of a
    ``max_uses``-capped link can never both succeed — the database arbitrates.

    Returns ``True`` when a seat was claimed (a ``subject_members`` row is added
    and a ``member_joined`` activity recorded); ``False`` when the guard found no
    remaining uses (the caller should return 410). Does NOT commit — it joins the
    caller's transaction, so the membership row, the count bump, and the activity
    event all persist (or roll back) together.

    Assumes the caller has already ruled out an unknown token, an inactive link,
    the owner, and an existing member.
    """
    result = await session.execute(
        update(SubjectInvite)
        .where(
            SubjectInvite.id == invite.id,
            SubjectInvite.revoked_at.is_(None),
            or_(
                SubjectInvite.max_uses.is_(None),
                SubjectInvite.use_count < SubjectInvite.max_uses,
            ),
        )
        .values(use_count=SubjectInvite.use_count + 1)
    )
    if result.rowcount == 0:
        # Lost the race (or revoked between checks): no seat claimed.
        return False

    session.add(SubjectMember(subject_id=invite.subject_id, user_id=user.id))
    try:
        # Surface a duplicate-membership race as an IntegrityError now so we can
        # treat the user as already-joined rather than 500 on commit.
        await session.flush()
    except IntegrityError:
        await session.rollback()
        return False

    # Best-effort feed entry (never fails the join); the caller commits.
    await record_activity(
        session,
        subject_id=invite.subject_id,
        actor_user_id=user.id,
        event_type="member_joined",
        payload={"via": "invite"},
    )
    return True
