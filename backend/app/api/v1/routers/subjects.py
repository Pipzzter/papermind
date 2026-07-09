"""Subjects API router — subject CRUD + sharing/membership (all auth-protected)."""

import logging
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.db.session import get_session
from app.models.document import Document
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.user import User
from app.schemas.subject import (
    MemberAddRequest,
    SubjectCreate,
    SubjectListResponse,
    SubjectResponse,
    SubjectUpdate,
)
from app.schemas.user import UserSummary
from app.services.access import (
    ensure_can_set_global,
    get_subject_or_404,
    is_subject_member,
    require_subject_access,
    require_subject_owner,
)

logger = logging.getLogger(__name__)
router = APIRouter()

# Root of on-disk uploads (…/app/static/uploads); a subject's files live under
# ``UPLOAD_DIR / str(subject_id)``. Kept in sync with routers/documents.py.
UPLOAD_DIR = Path(__file__).resolve().parents[3] / "static" / "uploads"


async def _document_count(session: AsyncSession, subject_id: int) -> int:
    result = await session.execute(
        select(func.count(Document.id)).where(Document.subject_id == subject_id)
    )
    return result.scalar() or 0


async def _member_count(session: AsyncSession, subject_id: int) -> int:
    result = await session.execute(
        select(func.count(SubjectMember.user_id)).where(
            SubjectMember.subject_id == subject_id
        )
    )
    return result.scalar() or 0


def _to_response(
    subject: Subject,
    *,
    document_count: int,
    member_count: int,
    user: User,
    is_subscribed: bool = False,
    owner_username: str | None = None,
) -> SubjectResponse:
    is_owner = subject.owner_id == user.id
    return SubjectResponse(
        id=subject.id,
        name=subject.name,
        slug=subject.slug,
        description=subject.description,
        created_at=subject.created_at,
        document_count=document_count,
        is_global=subject.is_global,
        is_owner=is_owner,
        member_count=member_count,
        # Subscribed = an explicit (non-owner) member of the subject.
        is_subscribed=is_subscribed and not is_owner,
        # The owner's handle, used to build owner-scoped space URLs. List
        # endpoints pass it via a join; single-subject endpoints resolve it from
        # the current user (owner) or a small lookup (foreign owner).
        owner_username=owner_username,
    )


async def _owner_username(
    session: AsyncSession, owner_id: int | None
) -> str | None:
    """Fetch a subject owner's handle by id (None when unowned/handle unset)."""
    if owner_id is None:
        return None
    result = await session.execute(
        select(User.username).where(User.id == owner_id)
    )
    return result.scalar_one_or_none()


def _document_count_subquery():
    """Grouped subquery: subject_id -> number of documents."""
    return (
        select(
            Document.subject_id.label("subject_id"),
            func.count(Document.id).label("document_count"),
        )
        .group_by(Document.subject_id)
        .subquery()
    )


def _member_count_subquery():
    """Grouped subquery: subject_id -> number of subject members."""
    return (
        select(
            SubjectMember.subject_id.label("subject_id"),
            func.count(SubjectMember.user_id).label("member_count"),
        )
        .group_by(SubjectMember.subject_id)
        .subquery()
    )


@router.get("/", response_model=SubjectListResponse)
async def list_subjects(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """List the caller's personal subjects: those they OWN or SUBSCRIBED to.

    Global subjects are no longer auto-included here; they are discovered via
    ``GET /subjects/public`` and added on demand via the subscribe endpoint.

    Filtering (owned OR subscribed) and the document / member counts are all
    computed in a single SQL query via grouped subqueries — no full-table scan
    and no per-row count round-trips.
    """
    doc_counts = _document_count_subquery()
    member_counts = _member_count_subquery()
    # LEFT JOIN membership for THIS user so we can both filter on it and expose
    # ``is_subscribed`` without a second query.
    my_membership = (
        select(SubjectMember.subject_id)
        .where(SubjectMember.user_id == user.id)
        .subquery()
    )

    result = await session.execute(
        select(
            Subject,
            func.coalesce(doc_counts.c.document_count, 0),
            func.coalesce(member_counts.c.member_count, 0),
            my_membership.c.subject_id.isnot(None),
            User.username,
        )
        .outerjoin(doc_counts, doc_counts.c.subject_id == Subject.id)
        .outerjoin(member_counts, member_counts.c.subject_id == Subject.id)
        .outerjoin(my_membership, my_membership.c.subject_id == Subject.id)
        # Join the owner so each row carries its handle (owner-scoped URLs)
        # without a per-row lookup. Outer join: an unowned space still lists.
        .outerjoin(User, User.id == Subject.owner_id)
        .where(
            (Subject.owner_id == user.id)
            | (my_membership.c.subject_id.isnot(None))
        )
        .order_by(Subject.name)
    )

    subjects = [
        _to_response(
            subject,
            document_count=doc_count,
            member_count=member_count,
            user=user,
            is_subscribed=is_member,
            owner_username=owner_username,
        )
        for subject, doc_count, member_count, is_member, owner_username in result.all()
    ]

    return SubjectListResponse(subjects=subjects)


@router.get("/public", response_model=SubjectListResponse)
async def list_public_subjects(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """List ALL global subjects for discovery on the community page.

    Includes subjects the caller owns or has subscribed to; the ``is_owner`` and
    ``is_subscribed`` flags let the frontend label them appropriately.

    Document / member counts and the caller's membership are all computed in a
    SINGLE query via grouped subqueries — the same pattern as ``list_subjects``.
    (Previously ``member_count`` was fetched per row, an N+1; see CONTRACTS C4.)
    """
    doc_counts = _document_count_subquery()
    member_counts = _member_count_subquery()
    # LEFT JOIN this user's membership so ``is_subscribed`` comes back in the
    # same query instead of a separate per-request lookup.
    my_membership = (
        select(SubjectMember.subject_id)
        .where(SubjectMember.user_id == user.id)
        .subquery()
    )

    result = await session.execute(
        select(
            Subject,
            func.coalesce(doc_counts.c.document_count, 0),
            func.coalesce(member_counts.c.member_count, 0),
            my_membership.c.subject_id.isnot(None),
            User.username,
        )
        .outerjoin(doc_counts, doc_counts.c.subject_id == Subject.id)
        .outerjoin(member_counts, member_counts.c.subject_id == Subject.id)
        .outerjoin(my_membership, my_membership.c.subject_id == Subject.id)
        # Owner handle for owner-scoped URLs (single query, no per-row lookup).
        .outerjoin(User, User.id == Subject.owner_id)
        .where(Subject.is_global.is_(True))
        .order_by(Subject.name)
    )

    subjects = [
        _to_response(
            subject,
            document_count=doc_count,
            member_count=member_count,
            user=user,
            is_subscribed=is_member,
            owner_username=owner_username,
        )
        for subject, doc_count, member_count, is_member, owner_username in result.all()
    ]

    return SubjectListResponse(subjects=subjects)


@router.post("/", response_model=SubjectResponse, status_code=201)
async def create_subject(
    data: SubjectCreate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Create a new subject owned by the current user.

    Since the v2 pivot (DECISIONS D2) any owner may publish their own space, so
    ``is_global=True`` is accepted from any user (``ensure_can_set_global`` is a
    no-op guard kept for a future moderation hook).
    """
    ensure_can_set_global(user, data.is_global)

    # Slugs are unique PER OWNER (uq_subjects_owner_slug): a different user may
    # own a space with the same slug, so scope the collision check to this user.
    existing = await session.execute(
        select(Subject).where(
            Subject.owner_id == user.id, Subject.slug == data.slug
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have a space with this URL slug",
        )

    subject = Subject(
        name=data.name,
        slug=data.slug,
        description=data.description,
        is_global=data.is_global,
        owner_id=user.id,
    )
    session.add(subject)
    try:
        await session.commit()
    except IntegrityError as exc:
        # Two concurrent creates by this user can pass the check above and race to
        # insert the same (owner_id, slug); the composite unique turns that into
        # a 409.
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have a space with this URL slug",
        ) from exc
    await session.refresh(subject)

    return _to_response(
        subject,
        document_count=0,
        member_count=0,
        user=user,
        # Owner is the creating user, so its handle needs no extra lookup.
        owner_username=user.username,
    )


@router.patch("/{subject_id}", response_model=SubjectResponse)
async def update_subject(
    subject_id: int,
    data: SubjectUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Update a subject. Owner only (403 non-owner, 404 missing).

    Only the fields explicitly provided in the request body are applied
    (``exclude_unset``); omitted fields are left untouched. Notably, flipping
    ``is_global`` true->false does NOT remove existing subscribers — they keep
    their shared access; only the visibility flag changes.
    """
    subject = await require_subject_owner(session, subject_id, user)

    updates = data.model_dump(exclude_unset=True)

    if "name" in updates:
        name = updates["name"]
        if name is None or not name.strip():
            raise HTTPException(
                status_code=422, detail="Space name cannot be empty"
            )
        subject.name = name

    if "description" in updates:
        # An explicitly provided null clears the description.
        subject.description = updates["description"]

    if "is_global" in updates:
        new_is_global = bool(updates["is_global"])
        # Publishing is open to owners since the v2 pivot (DECISIONS D2); the
        # owner check already ran above via ``require_subject_owner``.
        # ``ensure_can_set_global`` is a retained no-op guard. Re-applying the
        # current value is a no-op and always allowed.
        if new_is_global != subject.is_global:
            ensure_can_set_global(user, new_is_global)
        subject.is_global = new_is_global

    await session.commit()
    await session.refresh(subject)

    return _to_response(
        subject,
        document_count=await _document_count(session, subject.id),
        member_count=await _member_count(session, subject.id),
        user=user,
        # Owner is never a subscriber; _to_response also forces this off for owners.
        is_subscribed=False,
        # require_subject_owner guarantees the caller is the owner.
        owner_username=user.username,
    )


@router.delete("/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_subject(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Delete a subject and everything under it. Owner or admin only.

    Cascades (via ORM ``delete-orphan`` relationships + DB ``ON DELETE CASCADE``)
    to the subject's folders, documents, chunks, conversations and messages, then
    removes the subject's on-disk upload directory. Returns 204. 404 if missing,
    403 if the caller is neither the owner nor an admin.
    """
    subject = await get_subject_or_404(session, subject_id=subject_id)

    if subject.owner_id != user.id and not getattr(user, "is_admin", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the space owner or an administrator can delete it",
        )

    # Remove DB rows first (cascades to documents/chunks/conversations/members).
    await session.delete(subject)
    await session.commit()

    # Then remove the subject's files from disk (best-effort; a missing dir is
    # fine, and a filesystem error must not fail an already-committed delete).
    subject_dir = UPLOAD_DIR / str(subject_id)
    if subject_dir.exists():
        try:
            shutil.rmtree(subject_dir)
        except OSError:
            logger.warning(
                "Failed to remove upload dir %s after deleting subject %s",
                subject_dir,
                subject_id,
            )


@router.get("/{slug}", response_model=SubjectResponse)
async def get_subject(
    slug: str,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Get a single accessible subject by slug (404 if missing, 403 if no access).

    NOTE: with per-owner slugs a bare slug is no longer globally unique;
    ``require_subject_access`` returns the first match. This endpoint is not used
    by the frontend (resolution is client-side by owner + slug); it is retained
    for API completeness and simply returns any accessible space with that slug.
    """
    subject = await require_subject_access(session, slug=slug, user=user)
    return _to_response(
        subject,
        document_count=await _document_count(session, subject.id),
        member_count=await _member_count(session, subject.id),
        user=user,
        is_subscribed=await is_subject_member(session, subject.id, user.id),
        owner_username=await _owner_username(session, subject.owner_id),
    )


@router.post(
    "/{subject_id}/subscribe",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def subscribe_to_subject(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Add the caller to their personal knowledge by subscribing to a GLOBAL subject.

    404 if missing; 400 if not global; 400 if the caller is the owner. Idempotent:
    returns 204 whether or not the caller was already a member.
    """
    subject = await get_subject_or_404(session, subject_id=subject_id)

    if not subject.is_global:
        raise HTTPException(
            status_code=400,
            detail="Only public spaces can be added to your library",
        )
    if subject.owner_id == user.id:
        raise HTTPException(
            status_code=400, detail="You already own this space"
        )

    if not await is_subject_member(session, subject_id, user.id):
        session.add(SubjectMember(subject_id=subject_id, user_id=user.id))
        await session.commit()


@router.delete(
    "/{subject_id}/subscribe",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def unsubscribe_from_subject(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Remove the caller's own subscription (membership) to a subject.

    400 if the caller is the owner. Idempotent: returns 204 whether or not the
    caller was a member.
    """
    subject = await get_subject_or_404(session, subject_id=subject_id)

    if subject.owner_id == user.id:
        raise HTTPException(
            status_code=400,
            detail="Owners cannot remove their own space from their library",
        )

    result = await session.execute(
        select(SubjectMember).where(
            SubjectMember.subject_id == subject_id,
            SubjectMember.user_id == user.id,
        )
    )
    member = result.scalar_one_or_none()
    if member is not None:
        await session.delete(member)
        await session.commit()


@router.get(
    "/{subject_id}/members",
    response_model=list[UserSummary],
)
async def list_members(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """List members of a subject. Owner only."""
    await require_subject_owner(session, subject_id, user)
    result = await session.execute(
        select(User)
        .join(SubjectMember, SubjectMember.user_id == User.id)
        .where(SubjectMember.subject_id == subject_id)
        .order_by(User.email)
    )
    return [UserSummary.model_validate(u) for u in result.scalars().all()]


@router.post(
    "/{subject_id}/members",
    response_model=UserSummary,
    status_code=201,
)
async def add_member(
    subject_id: int,
    payload: MemberAddRequest,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Add a member to a subject by email. Owner only."""
    subject = await require_subject_owner(session, subject_id, user)

    target_result = await session.execute(
        select(User).where(User.email == str(payload.email))
    )
    target = target_result.scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="No user with that email")

    if target.id == subject.owner_id:
        raise HTTPException(
            status_code=409, detail="The owner already has access to this space"
        )

    existing = await session.execute(
        select(SubjectMember).where(
            SubjectMember.subject_id == subject_id,
            SubjectMember.user_id == target.id,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="User is already a member")

    session.add(SubjectMember(subject_id=subject_id, user_id=target.id))
    await session.commit()

    return UserSummary.model_validate(target)


@router.delete(
    "/{subject_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_member(
    subject_id: int,
    user_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Remove a member from a subject. Owner only."""
    await require_subject_owner(session, subject_id, user)

    result = await session.execute(
        select(SubjectMember).where(
            SubjectMember.subject_id == subject_id,
            SubjectMember.user_id == user_id,
        )
    )
    member = result.scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found")

    await session.delete(member)
    await session.commit()
