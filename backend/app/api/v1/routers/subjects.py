"""Subjects API router — subject CRUD + sharing/membership (all auth-protected)."""

import logging
import shutil
from datetime import datetime
from itertools import groupby
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.db.session import get_session
from app.models.activity_event import ActivityEvent
from app.models.document import Document
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.user import User
from app.schemas.activity import ActivityEventResponse, MemberSummary
from app.schemas.subject import (
    MemberAddRequest,
    PublicSubjectListResponse,
    PublicSubjectSort,
    SpaceRelation,
    SubjectCreate,
    SubjectListResponse,
    SubjectRelationFilter,
    SubjectResponse,
    SubjectSort,
    SubjectUpdate,
    SubjectVisibilityFilter,
)
from app.schemas.user import UserRef, UserSummary
from app.services.access import (
    ensure_can_set_global,
    get_subject_or_404,
    is_subject_member,
    require_subject_access,
    require_subject_owner,
    subject_accessible,
)
from app.services.activity import record_activity
from app.services.username import normalize_username

logger = logging.getLogger(__name__)
router = APIRouter()

# Root of on-disk uploads (…/app/static/uploads); a subject's files live under
# ``UPLOAD_DIR / str(subject_id)``. Kept in sync with routers/documents.py.
UPLOAD_DIR = Path(__file__).resolve().parents[3] / "static" / "uploads"

# How many NON-OWNER members ride along in ``SubjectResponse.members`` (the
# avatar stack). The owner is always prepended on top of this, so a fully
# populated preview is 1 + 5 entries; ``member_count`` still reports the total
# so the UI renders "+N" for the remainder (CONTRACTS C3).
MEMBER_PREVIEW_LIMIT = 5


def _ilike_pattern(term: str) -> str:
    """A safe ``%term%`` pattern for ILIKE with ``escape='\\\\'``.

    LIKE wildcards inside user input are literal characters, not operators: a
    search for ``100%`` must not match every space. Escape the backslash first
    (so the escape character itself cannot be smuggled in) and then ``%``/``_``.
    """
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _search_filter(q: str | None):
    """Case-insensitive ``q`` match over name + description, or None if no ``q``.

    A blank/whitespace-only ``q`` is treated as "no search" rather than as a
    pattern that matches everything-with-a-description.
    """
    if q is None or not q.strip():
        return None
    pattern = _ilike_pattern(q.strip())
    return Subject.name.ilike(pattern, escape="\\") | Subject.description.ilike(
        pattern, escape="\\"
    )


def _is_member_clause(user_id: int):
    """Correlated EXISTS: does ``user_id`` hold a membership row for this subject?"""
    return (
        select(SubjectMember.subject_id)
        .where(
            SubjectMember.subject_id == Subject.id,
            SubjectMember.user_id == user_id,
        )
        .exists()
    )


async def _member_count(session: AsyncSession, subject_id: int) -> int:
    result = await session.execute(
        select(func.count(SubjectMember.user_id)).where(
            SubjectMember.subject_id == subject_id
        )
    )
    return result.scalar() or 0


def _owner_ref(
    owner_id: int | None,
    username: str | None,
    full_name: str | None,
    avatar_url: str | None,
) -> UserRef | None:
    """Build a UserRef from owner columns (None when the space is unowned)."""
    if owner_id is None:
        return None
    return UserRef(
        id=owner_id,
        username=username,
        full_name=full_name,
        avatar_url=avatar_url,
    )


def _user_ref_payload(user: User | None) -> dict | None:
    """A JSON-serializable UserRef dict for an activity payload (or None)."""
    if user is None:
        return None
    return UserRef.model_validate(user).model_dump()


def _compose_subject_response(
    subject: Subject,
    *,
    document_count: int,
    member_count: int,
    caller: User,
    is_subscribed: bool,
    owner_ref: UserRef | None,
    last_activity_at: datetime,
    joined_at: datetime | None,
    members: list[UserRef],
) -> SubjectResponse:
    """Assemble a per-caller SubjectResponse from already-computed counts/owner.

    The single place the SubjectResponse shape is built, so ``/subjects/``,
    ``/subjects/public``, the public-profile ``spaces`` and the ``by-owner``
    resolver all stay consistent (CONTRACTS C3/C4).
    """
    is_owner = subject.owner_id == caller.id
    # An owner is not a member, so they have no join date and their relation is
    # 'owner' even if a stray membership row existed.
    relation: SpaceRelation = (
        "owner" if is_owner else ("member" if is_subscribed else "none")
    )
    return SubjectResponse(
        id=subject.id,
        name=subject.name,
        slug=subject.slug,
        description=subject.description,
        created_at=subject.created_at,
        last_activity_at=last_activity_at,
        joined_at=None if is_owner else joined_at,
        document_count=document_count,
        is_global=subject.is_global,
        is_owner=is_owner,
        member_count=member_count,
        # Subscribed = an explicit (non-owner) member of the subject.
        is_subscribed=is_subscribed and not is_owner,
        owner_username=owner_ref.username if owner_ref else None,
        owner=owner_ref,
        members=members,
        relation=relation,
    )


async def build_subject_responses(
    session: AsyncSession,
    *,
    where,
    caller: User,
    order_by=None,
    sort: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> list[SubjectResponse]:
    """Build SubjectResponse rows for every subject matching ``where`` in ONE query.

    Document / member counts, the caller's membership + join date, the derived
    ``last_activity_at`` and the owner ``UserRef`` all come back from a single
    statement built out of grouped subqueries and an owner join; the member
    avatar preview is one further batched query for the whole page. The cost is
    therefore O(1) queries for any number of subjects — never N+1 (CONTRACTS C4).

    This is the single grouped-query builder reused by ``list_subjects``,
    ``list_public_subjects``, the public-profile ``spaces``, and (via
    :func:`build_subject_response`) the single-subject endpoints.

    Ordering: pass ``sort`` (a named key from CONTRACTS C4 — see
    :func:`_order_by_for_sort`) to sort on a *derived* value such as
    ``last_activity_at``; ``order_by`` takes a raw column expression for callers
    that just want alphabetical. ``sort`` wins if both are given. Sorting happens
    in SQL, not over the built responses, so ``limit``/``offset`` paginate the
    real ordering rather than a page of it.
    """
    doc_counts = _document_count_subquery()
    member_counts = _member_count_subquery()
    last_event = _last_event_subquery()
    last_upload = _last_upload_subquery()
    # LEFT JOIN this caller's membership so ``is_subscribed`` and ``joined_at``
    # come back in the same query rather than a separate per-request lookup.
    my_membership = (
        select(
            SubjectMember.subject_id.label("subject_id"),
            SubjectMember.created_at.label("joined_at"),
        )
        .where(SubjectMember.user_id == caller.id)
        .subquery()
    )

    # GREATEST ignores NULLs in Postgres, and ``subjects.created_at`` is NOT
    # NULL, so an untouched space falls back to its own creation date.
    last_activity_at = func.greatest(
        Subject.created_at,
        last_event.c.last_event_at,
        last_upload.c.last_upload_at,
    ).label("last_activity_at")

    stmt = (
        select(
            Subject,
            func.coalesce(doc_counts.c.document_count, 0),
            func.coalesce(member_counts.c.member_count, 0),
            my_membership.c.subject_id.isnot(None),
            my_membership.c.joined_at,
            last_activity_at,
            User.id,
            User.username,
            User.full_name,
            User.avatar_url,
        )
        .outerjoin(doc_counts, doc_counts.c.subject_id == Subject.id)
        .outerjoin(member_counts, member_counts.c.subject_id == Subject.id)
        .outerjoin(last_event, last_event.c.subject_id == Subject.id)
        .outerjoin(last_upload, last_upload.c.subject_id == Subject.id)
        .outerjoin(my_membership, my_membership.c.subject_id == Subject.id)
        # Join the owner so each row carries its handle + UserRef columns
        # (owner-scoped URLs + owner chip) without a per-row lookup. Outer join:
        # an unowned space still lists.
        .outerjoin(User, User.id == Subject.owner_id)
        .where(where)
    )

    if sort is not None:
        stmt = stmt.order_by(
            _order_by_for_sort(
                sort,
                last_activity_at=last_activity_at,
                joined_at=my_membership.c.joined_at,
                member_count=func.coalesce(member_counts.c.member_count, 0),
                document_count=func.coalesce(doc_counts.c.document_count, 0),
            ),
            # Stable tiebreaker: without it two spaces sharing a sort value can
            # swap places between pages and a row is shown twice or never.
            Subject.id.asc(),
        )
    elif order_by is not None:
        stmt = stmt.order_by(order_by, Subject.id.asc())

    if offset is not None:
        stmt = stmt.offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)

    rows = (await session.execute(stmt)).all()

    owner_refs = {
        row[0].id: _owner_ref(row[6], row[7], row[8], row[9]) for row in rows
    }
    member_previews = await _member_previews(
        session,
        subject_ids=[row[0].id for row in rows],
        owner_refs=owner_refs,
    )

    return [
        _compose_subject_response(
            subject,
            document_count=doc_count,
            member_count=member_count,
            caller=caller,
            is_subscribed=is_member,
            owner_ref=owner_refs[subject.id],
            last_activity_at=last_activity,
            joined_at=joined_at,
            members=member_previews[subject.id],
        )
        for (
            subject,
            doc_count,
            member_count,
            is_member,
            joined_at,
            last_activity,
            _owner_id,
            _owner_username,
            _owner_full_name,
            _owner_avatar,
        ) in rows
    ]


def _order_by_for_sort(
    sort: str,
    *,
    last_activity_at,
    joined_at,
    member_count,
    document_count,
):
    """Map a CONTRACTS C4 sort key to its SQL ORDER BY expression.

    One map for both endpoints: ``/subjects/`` and ``/subjects/public`` share
    ``newest``/``name`` and differ only in which extra keys they expose, and the
    ``Literal`` query types already reject a key an endpoint does not offer.
    Unknown keys cannot reach here, so this falls back to ``name`` rather than
    raising — a 422 is FastAPI's job, at the boundary.
    """
    orders = {
        # ``recent`` (my spaces) and ``active`` (discovery) are the same idea
        # under two names the two surfaces each want to show.
        "recent": last_activity_at.desc(),
        "active": last_activity_at.desc(),
        # Owned spaces have no join date; fall back to when the space itself
        # was created so they interleave sensibly instead of sinking to the end.
        "joined": func.coalesce(joined_at, Subject.created_at).desc(),
        "newest": Subject.created_at.desc(),
        "members": member_count.desc(),
        "documents": document_count.desc(),
        "name": Subject.name.asc(),
    }
    return orders.get(sort, Subject.name.asc())


async def _member_previews(
    session: AsyncSession,
    *,
    subject_ids: list[int],
    owner_refs: dict[int, UserRef | None],
) -> dict[int, list[UserRef]]:
    """Avatar-stack previews for a whole page of subjects in ONE query.

    Fetches every membership row for the page ordered by
    ``(subject_id, user_id)`` and trims to :data:`MEMBER_PREVIEW_LIMIT` per
    subject in Python — clearer than a window function, and the page is already
    bounded by the endpoint's ``limit``. The owner is prepended (and filtered out
    of the member rows, so a stray owner membership cannot appear twice).

    Returns ``UserRef`` only — the member preview is a shared/public surface and
    must never carry an email (DECISIONS D5).
    """
    previews: dict[int, list[UserRef]] = {
        subject_id: (
            [owner_refs[subject_id]] if owner_refs.get(subject_id) else []
        )
        for subject_id in subject_ids
    }
    if not subject_ids:
        return previews

    rows = (
        await session.execute(
            select(SubjectMember.subject_id, User)
            .join(User, User.id == SubjectMember.user_id)
            .where(SubjectMember.subject_id.in_(subject_ids))
            .order_by(SubjectMember.subject_id, SubjectMember.user_id)
        )
    ).all()

    for subject_id, group in groupby(rows, key=lambda row: row[0]):
        owner_ref = owner_refs.get(subject_id)
        owner_id = owner_ref.id if owner_ref else None
        members = [user for _, user in group if user.id != owner_id]
        previews[subject_id].extend(
            UserRef.model_validate(user)
            for user in members[:MEMBER_PREVIEW_LIMIT]
        )
    return previews


async def build_subject_response(
    session: AsyncSession, subject: Subject, caller: User
) -> SubjectResponse:
    """Per-caller SubjectResponse for a single subject (CONTRACTS C3).

    Thin wrapper over :func:`build_subject_responses` so single-subject endpoints
    (create/update/get/by-owner resolver) share the exact count + owner logic.
    """
    rows = await build_subject_responses(
        session, where=Subject.id == subject.id, caller=caller
    )
    return rows[0]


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


def _last_event_subquery():
    """Grouped subquery: subject_id -> newest activity-event timestamp."""
    return (
        select(
            ActivityEvent.subject_id.label("subject_id"),
            func.max(ActivityEvent.created_at).label("last_event_at"),
        )
        .group_by(ActivityEvent.subject_id)
        .subquery()
    )


def _last_upload_subquery():
    """Grouped subquery: subject_id -> newest document upload timestamp.

    Uploads are counted separately from activity events even though an upload
    also writes an event: ``record_activity`` is best-effort and may swallow a
    failure, and documents predate the activity feed entirely.
    """
    return (
        select(
            Document.subject_id.label("subject_id"),
            func.max(Document.uploaded_at).label("last_upload_at"),
        )
        .group_by(Document.subject_id)
        .subquery()
    )


@router.get("/", response_model=SubjectListResponse)
async def list_subjects(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
    q: str | None = Query(default=None, max_length=200),
    sort: SubjectSort = Query(default="recent"),
    visibility: SubjectVisibilityFilter = Query(default="all"),
    relation: SubjectRelationFilter = Query(default="all"),
):
    """List the caller's personal subjects: those they OWN or SUBSCRIBED to.

    Backs the Home page's space list (CONTRACTS C4). Global subjects are not
    auto-included; they are discovered via ``GET /subjects/public`` and added on
    demand via the subscribe endpoint.

    ``q`` searches name + description case-insensitively (LIKE wildcards in the
    term are escaped, so "100%" is a literal search). ``visibility`` and
    ``relation`` narrow the set; ``sort`` defaults to ``recent`` (most recently
    active first) because "what did I touch last" is the question the Home page
    answers. Unknown filter/sort values are a 422 from the ``Literal`` types
    rather than a silent fallback.

    No pagination: the result is naturally bounded by how many spaces one person
    is in. Filtering, sorting and the document / member counts all happen in a
    single SQL query (see ``build_subject_responses``).
    """
    # Owned OR subscribed. Reuse the caller's membership as a correlated EXISTS
    # so the WHERE stays one grouped query inside the shared builder.
    is_member = _is_member_clause(user.id)
    where = (Subject.owner_id == user.id) | is_member

    if relation == "owner":
        where = where & (Subject.owner_id == user.id)
    elif relation == "member":
        where = where & is_member

    if visibility == "public":
        where = where & Subject.is_global.is_(True)
    elif visibility == "private":
        where = where & Subject.is_global.is_(False)

    search = _search_filter(q)
    if search is not None:
        where = where & search

    subjects = await build_subject_responses(
        session, where=where, caller=user, sort=sort
    )
    return SubjectListResponse(subjects=subjects)


@router.get("/public", response_model=PublicSubjectListResponse)
async def list_public_subjects(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
    q: str | None = Query(default=None, max_length=200),
    sort: PublicSubjectSort = Query(default="newest"),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    exclude_mine: bool = Query(default=True),
):
    """Discovery feed of public spaces for the Library (CONTRACTS C4).

    Defaults to ``sort=newest`` so each newly published space lands on top, and
    to ``exclude_mine=true`` so spaces the caller already owns or has joined are
    hidden — the Library is a place to find something new, and an already-joined
    space there is noise. Pass ``exclude_mine=false`` to see the whole catalogue
    (the ``is_owner`` / ``is_subscribed`` / ``relation`` fields label them).

    Paginated: ``limit`` caps a page at 100 (this endpoint previously returned
    every global space unbounded), ``total`` counts the whole filtered set before
    the window, and ``has_more`` says whether another page exists.
    """
    where = Subject.is_global.is_(True)

    if exclude_mine:
        # ``IS DISTINCT FROM`` rather than ``!=``: an unowned space (owner
        # deleted -> owner_id NULL) must still show up, and ``NULL != :id`` is
        # NULL, which a WHERE drops.
        where = where & Subject.owner_id.is_distinct_from(user.id)
        where = where & ~_is_member_clause(user.id)

    search = _search_filter(q)
    if search is not None:
        where = where & search

    total = (
        await session.execute(
            select(func.count()).select_from(Subject).where(where)
        )
    ).scalar() or 0

    subjects = await build_subject_responses(
        session,
        where=where,
        caller=user,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return PublicSubjectListResponse(
        subjects=subjects,
        total=total,
        has_more=offset + len(subjects) < total,
    )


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

    # Record the creation (best-effort; never fails the mutation). The subject is
    # already committed above (needed for the 409 race handling), so we append the
    # event and commit it separately.
    await record_activity(
        session,
        subject_id=subject.id,
        actor_user_id=user.id,
        event_type="space_created",
    )
    await session.commit()

    return await build_subject_response(session, subject, user)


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

    # Capture the pre-update values so we can record precise activity events
    # (rename from/to; publish vs unpublish) for exactly what changed (C5).
    old_name = subject.name
    old_is_global = subject.is_global
    renamed_to: str | None = None
    published: bool | None = None

    if "name" in updates:
        name = updates["name"]
        if name is None or not name.strip():
            raise HTTPException(
                status_code=422, detail="Space name cannot be empty"
            )
        if name != old_name:
            renamed_to = name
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
        if new_is_global != old_is_global:
            ensure_can_set_global(user, new_is_global)
            published = new_is_global
        subject.is_global = new_is_global

    # Record activity BEFORE the commit so the events join the same transaction
    # as the mutation (best-effort; a recording failure never fails the update).
    if renamed_to is not None:
        await record_activity(
            session,
            subject_id=subject.id,
            actor_user_id=user.id,
            event_type="space_renamed",
            payload={"from": old_name, "to": renamed_to},
        )
    if published is not None:
        await record_activity(
            session,
            subject_id=subject.id,
            actor_user_id=user.id,
            event_type="space_published" if published else "space_unpublished",
        )

    await session.commit()
    await session.refresh(subject)

    return await build_subject_response(session, subject, user)


@router.delete("/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_subject(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Delete a subject and everything under it. Owner or admin only.

    Cascades to **everything** the space owns, by two complementary mechanisms:
    ORM ``delete-orphan`` relationships cover ``documents`` (and their chunks),
    ``conversations`` (and their messages) and ``subject_members``; DB
    ``ON DELETE CASCADE`` covers ``folders``, ``activity_events``,
    ``subject_invites``, ``study_guides``, ``quizzes`` and ``flashcard_decks``.
    Nothing orphans in the database — including other members' documents and
    other members' private study artifacts, which is the point worth being loud
    about: deleting a space destroys work that is not only yours.

    Then removes the subject's on-disk upload directory. That step is
    best-effort and runs *after* the commit, so the only way to leak is files on
    disk if ``rmtree`` raises (logged, never surfaced) — an already-committed
    delete must not fail on a filesystem hiccup.

    Returns 204. 404 if missing, 403 if the caller is neither the owner nor an
    admin. A member who wants out but not to destroy the space wants
    ``DELETE /subjects/{id}/subscribe`` instead.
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


@router.get("/by-owner/{username}/{slug}", response_model=SubjectResponse)
async def get_subject_by_owner(
    username: str,
    slug: str,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Owner-scoped Space resolver for the Space page (CONTRACTS C3, DECISIONS D8).

    Resolves the owner by normalized handle (404 unknown), then the subject by
    ``(owner_id, slug)`` (404 none). If the caller can access it (owner OR member
    OR the space is public) -> ``200`` with the same per-caller ``SubjectResponse``
    the list endpoints return. If the subject exists but the caller cannot access
    it (a private space they neither own nor belong to) -> **403** "This space is
    private" (distinct from 404 so the Space page shows the invite/lock card vs
    not-found).

    The 4-segment literal ``by-owner`` path avoids any collision with
    ``/subjects/{slug}`` and ``/subjects/{subject_id}/...``.
    """
    normalized = normalize_username(username)
    owner = (
        await session.execute(
            select(User).where(func.lower(User.username) == normalized)
        )
    ).scalar_one_or_none()
    if owner is None:
        raise HTTPException(status_code=404, detail="Space not found")

    subject = (
        await session.execute(
            select(Subject).where(
                Subject.owner_id == owner.id, Subject.slug == slug
            )
        )
    ).scalar_one_or_none()
    if subject is None:
        raise HTTPException(status_code=404, detail="Space not found")

    if not await subject_accessible(session, subject, user):
        raise HTTPException(status_code=403, detail="This space is private")

    return await build_subject_response(session, subject, user)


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
    return await build_subject_response(session, subject, user)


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
        # The subscriber IS the actor -> no payload.user (C5); record before commit.
        await record_activity(
            session,
            subject_id=subject_id,
            actor_user_id=user.id,
            event_type="member_joined",
            payload={"via": "subscribe"},
        )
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
    """Leave a space: remove the caller's own membership (CONTRACTS C3).

    404 if the space is missing; 400 if the caller is the **owner** (owners
    delete their space, they do not leave it — there would be nobody left to
    own it). Idempotent: 204 whether or not the caller was actually a member,
    and a second call records no second event.

    Deliberately has **no ``is_global`` check**, unlike ``subscribe`` (which
    400s on a private space because you cannot self-join one). Leaving must work
    in a *private* space too: members get in there by invite, and a user who was
    invited into a space must always be able to get back out. Making the exit
    conditional on the space still being public would trap invited members the
    moment an owner unpublished.

    **Leaving leaves your data behind.** Documents you uploaded, conversations
    you held and study artifacts you generated inside this space all stay in it
    and remain visible to the owner and remaining members; only your membership
    row is deleted. There is no cleanup path today, deliberately — the material
    is often the whole reason the space exists, and silently deleting a
    collaborator's uploads when they leave would destroy other people's work.
    Any UI that offers this action must say so before confirming.

    Returns 204 with no body: the caller already knows which space it asked
    about, so there is nothing to send back.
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
        # The leaver IS the actor -> no payload.user (C5); record before commit.
        await record_activity(
            session,
            subject_id=subject_id,
            actor_user_id=user.id,
            event_type="member_left",
        )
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
    # The owner (actor) adds someone else -> the subject of the event is the added
    # user, carried in payload.user (C5). Record before commit.
    await record_activity(
        session,
        subject_id=subject_id,
        actor_user_id=user.id,
        event_type="member_joined",
        payload={"via": "added", "user": _user_ref_payload(target)},
    )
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

    # Load the removed user for the event payload (owner removes someone else, so
    # the subject of the event is carried in payload.user — C5).
    target = (
        await session.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()

    await session.delete(member)
    await record_activity(
        session,
        subject_id=subject_id,
        actor_user_id=user.id,
        event_type="member_removed",
        payload={"user": _user_ref_payload(target)} if target else {},
    )
    await session.commit()


@router.get(
    "/{subject_id}/members/summary",
    response_model=MemberSummary,
)
async def members_summary(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Member avatar-stack data for a space (CONTRACTS C3).

    Any user with subject access (owner, member, or a community browser of a
    public space) may read it — it exposes only the email-free ``UserRef`` shape
    (the owner-only, email-bearing ``GET .../members`` endpoint is unchanged).
    ``members`` lists the owner first, then up to 11 members; ``count`` is the
    total number of people with access so the UI can render "+N".
    """
    subject = await require_subject_access(session, subject_id=subject_id, user=user)

    members: list[UserRef] = []
    if subject.owner_id is not None:
        owner = (
            await session.execute(select(User).where(User.id == subject.owner_id))
        ).scalar_one_or_none()
        if owner is not None:
            members.append(UserRef.model_validate(owner))

    member_rows = (
        await session.execute(
            select(User)
            .join(SubjectMember, SubjectMember.user_id == User.id)
            .where(SubjectMember.subject_id == subject_id)
            .order_by(User.id)
            .limit(11)
        )
    ).scalars().all()
    members.extend(UserRef.model_validate(u) for u in member_rows)

    total_members = await _member_count(session, subject_id)
    count = total_members + (1 if subject.owner_id is not None else 0)
    return MemberSummary(count=count, members=members)


@router.get(
    "/{subject_id}/activity",
    response_model=list[ActivityEventResponse],
)
async def list_activity(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=50, ge=1, le=200),
):
    """Space activity feed, newest-first (CONTRACTS C5).

    Visible to the space **owner or an explicit member only**. A community browser
    of a *public* space has subject access but is not a member, so they get
    **403** "Join this space to see its activity" (the feed may mention "Only me"
    documents). Access is enforced as: subject access AND (owner OR member row).
    """
    subject = await require_subject_access(session, subject_id=subject_id, user=user)
    is_owner = subject.owner_id == user.id
    if not is_owner and not await is_subject_member(session, subject_id, user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Join this space to see its activity",
        )

    rows = (
        await session.execute(
            select(ActivityEvent, User)
            .outerjoin(User, User.id == ActivityEvent.actor_user_id)
            .where(ActivityEvent.subject_id == subject_id)
            # Newest first; the id tiebreaker keeps ordering deterministic when
            # several events share a created_at (same-transaction inserts).
            .order_by(ActivityEvent.created_at.desc(), ActivityEvent.id.desc())
            .limit(limit)
        )
    ).all()

    return [
        ActivityEventResponse(
            id=event.id,
            event_type=event.event_type,
            actor=UserRef.model_validate(actor) if actor is not None else None,
            payload=event.payload or {},
            created_at=event.created_at,
        )
        for event, actor in rows
    ]
