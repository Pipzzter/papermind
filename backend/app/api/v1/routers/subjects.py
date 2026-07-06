"""Subjects API router — subject CRUD + sharing/membership (all auth-protected)."""

import logging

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
    get_subject_or_404,
    is_subject_member,
    require_subject_access,
    require_subject_owner,
)

logger = logging.getLogger(__name__)
router = APIRouter()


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
    )


@router.get("/", response_model=SubjectListResponse)
async def list_subjects(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """List the caller's personal subjects: those they OWN or SUBSCRIBED to.

    Global subjects are no longer auto-included here; they are discovered via
    ``GET /subjects/public`` and added on demand via the subscribe endpoint.
    """
    # Subject ids the user is an explicit member of (i.e. subscribed/shared).
    member_rows = await session.execute(
        select(SubjectMember.subject_id).where(SubjectMember.user_id == user.id)
    )
    member_subject_ids = {row[0] for row in member_rows.all()}

    result = await session.execute(
        select(
            Subject,
            func.count(Document.id).label("document_count"),
        )
        .outerjoin(Document, Document.subject_id == Subject.id)
        .group_by(Subject.id)
        .order_by(Subject.name)
    )
    rows = result.all()

    subjects = []
    for subject, doc_count in rows:
        is_owner = subject.owner_id == user.id
        is_member = subject.id in member_subject_ids
        # Personal list = owned OR subscribed. Global no longer auto-included.
        if not (is_owner or is_member):
            continue
        subjects.append(
            _to_response(
                subject,
                document_count=doc_count,
                member_count=await _member_count(session, subject.id),
                user=user,
                is_subscribed=is_member,
            )
        )

    return SubjectListResponse(subjects=subjects)


@router.get("/public", response_model=SubjectListResponse)
async def list_public_subjects(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """List ALL global subjects for discovery on the public knowledge page.

    Includes subjects the caller owns or has subscribed to; the ``is_owner`` and
    ``is_subscribed`` flags let the frontend label them appropriately.
    """
    member_rows = await session.execute(
        select(SubjectMember.subject_id).where(SubjectMember.user_id == user.id)
    )
    member_subject_ids = {row[0] for row in member_rows.all()}

    result = await session.execute(
        select(
            Subject,
            func.count(Document.id).label("document_count"),
        )
        .outerjoin(Document, Document.subject_id == Subject.id)
        .where(Subject.is_global.is_(True))
        .group_by(Subject.id)
        .order_by(Subject.name)
    )
    rows = result.all()

    subjects = [
        _to_response(
            subject,
            document_count=doc_count,
            member_count=await _member_count(session, subject.id),
            user=user,
            is_subscribed=subject.id in member_subject_ids,
        )
        for subject, doc_count in rows
    ]

    return SubjectListResponse(subjects=subjects)


@router.post("/", response_model=SubjectResponse, status_code=201)
async def create_subject(
    data: SubjectCreate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Create a new subject owned by the current user."""
    existing = await session.execute(
        select(Subject).where(Subject.slug == data.slug)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Subject with this slug already exists",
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
        # Two concurrent creates can pass the existence check above and race to
        # insert the same slug; the unique constraint turns that into a 409.
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Subject with this slug already exists",
        ) from exc
    await session.refresh(subject)

    return _to_response(
        subject, document_count=0, member_count=0, user=user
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
                status_code=422, detail="Subject name cannot be empty"
            )
        subject.name = name

    if "description" in updates:
        # An explicitly provided null clears the description.
        subject.description = updates["description"]

    if "is_global" in updates:
        subject.is_global = bool(updates["is_global"])

    await session.commit()
    await session.refresh(subject)

    return _to_response(
        subject,
        document_count=await _document_count(session, subject.id),
        member_count=await _member_count(session, subject.id),
        user=user,
        # Owner is never a subscriber; _to_response also forces this off for owners.
        is_subscribed=False,
    )


@router.get("/{slug}", response_model=SubjectResponse)
async def get_subject(
    slug: str,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Get a single accessible subject by slug (404 if missing, 403 if no access)."""
    subject = await require_subject_access(session, slug=slug, user=user)
    return _to_response(
        subject,
        document_count=await _document_count(session, subject.id),
        member_count=await _member_count(session, subject.id),
        user=user,
        is_subscribed=await is_subject_member(session, subject.id, user.id),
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
            detail="Only public subjects can be added to your knowledge",
        )
    if subject.owner_id == user.id:
        raise HTTPException(
            status_code=400, detail="You already own this subject"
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
            detail="Owners cannot unsubscribe from their own subject",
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
            status_code=409, detail="The owner already has access to this subject"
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
