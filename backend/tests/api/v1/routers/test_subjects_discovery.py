"""Space discovery: derived ``last_activity_at``, ``joined_at``/``relation``,
the member avatar preview, search, sorting, and ``/subjects/public`` pagination
(CONTRACTS C3/C4). Plus the page-image ``dpi`` bounds that the PDF zoom relies on.

DB-backed via the real ``async_client``/``db_session`` fixtures — the whole point
of these endpoints is the SQL they generate, so a mocked session would test
nothing.
"""

from datetime import datetime, timedelta, timezone

import pytest
from app.models.activity_event import ActivityEvent
from app.models.document import Document
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.user import User
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import select, update

pytestmark = pytest.mark.asyncio

# A fixed reference point so every "controlled timestamp" in this module is
# ordered relative to one another rather than to wall-clock now().
BASE_TIME = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


async def _register(
    client: AsyncClient, email: str, *, username: str | None = None
) -> str:
    body = {"email": email, "password": "secretpw", "full_name": email.split("@")[0]}
    if username is not None:
        body["username"] = username
    resp = await client.post("/api/v1/auth/register", json=body)
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _uid(session, email: str) -> int:
    return (
        await session.execute(select(User).where(User.email == email))
    ).scalar_one().id


async def _make_subject(session, **kwargs) -> Subject:
    subject = Subject(**kwargs)
    session.add(subject)
    await session.commit()
    await session.refresh(subject)
    return subject


async def _set_created_at(session, subject_id: int, when: datetime) -> None:
    """Pin a subject's ``created_at`` so ordering assertions are deterministic."""
    await session.execute(
        update(Subject).where(Subject.id == subject_id).values(created_at=when)
    )
    await session.commit()


def _by_slug(payload: dict) -> dict:
    return {s["slug"]: s for s in payload["subjects"]}


def _slugs(payload: dict) -> list[str]:
    return [s["slug"] for s in payload["subjects"]]


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


# --------------------------------------------------------------------------- #
# last_activity_at — derived, never stored
# --------------------------------------------------------------------------- #


async def test_last_activity_at_falls_back_to_created_at_for_an_empty_space(
    async_client: AsyncClient, db_session
):
    token = await _register(async_client, "la-empty@sp.com")
    owner_id = await _uid(db_session, "la-empty@sp.com")
    subject = await _make_subject(
        db_session, name="Quiet", slug="quiet", owner_id=owner_id
    )
    await _set_created_at(db_session, subject.id, BASE_TIME)

    resp = await async_client.get(
        "/api/v1/subjects/", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    space = _by_slug(resp.json())["quiet"]
    assert _dt(space["last_activity_at"]) == BASE_TIME
    assert _dt(space["created_at"]) == BASE_TIME


async def test_last_activity_at_tracks_uploads_then_activity_events(
    async_client: AsyncClient, db_session
):
    """A newer upload moves it; a newer event moves it again. Uploads and events
    are both counted because an upload's event is best-effort and may be missing.
    """
    token = await _register(async_client, "la-busy@sp.com")
    owner_id = await _uid(db_session, "la-busy@sp.com")
    subject = await _make_subject(
        db_session, name="Busy", slug="busy", owner_id=owner_id
    )
    await _set_created_at(db_session, subject.id, BASE_TIME)
    headers = {"Authorization": f"Bearer {token}"}

    uploaded_at = BASE_TIME + timedelta(days=1)
    db_session.add(
        Document(
            subject_id=subject.id,
            filename="a.pdf",
            file_path="/tmp/a.pdf",
            total_pages=1,
            owner_id=owner_id,
            uploaded_at=uploaded_at,
        )
    )
    await db_session.commit()

    resp = await async_client.get("/api/v1/subjects/", headers=headers)
    assert _dt(_by_slug(resp.json())["busy"]["last_activity_at"]) == uploaded_at

    event_at = BASE_TIME + timedelta(days=2)
    db_session.add(
        ActivityEvent(
            subject_id=subject.id,
            actor_user_id=owner_id,
            event_type="space_renamed",
            payload={"from": "Busy", "to": "Busy"},
            created_at=event_at,
        )
    )
    await db_session.commit()

    resp = await async_client.get("/api/v1/subjects/", headers=headers)
    assert _dt(_by_slug(resp.json())["busy"]["last_activity_at"]) == event_at


# --------------------------------------------------------------------------- #
# joined_at + relation
# --------------------------------------------------------------------------- #


async def test_joined_at_and_relation_for_owner_member_and_stranger(
    async_client: AsyncClient, db_session
):
    owner_token = await _register(async_client, "rel-owner@sp.com")
    owner_id = await _uid(db_session, "rel-owner@sp.com")
    subject = await _make_subject(
        db_session,
        name="Shared",
        slug="shared",
        owner_id=owner_id,
        is_global=True,
    )

    member_token = await _register(async_client, "rel-member@sp.com")
    member_id = await _uid(db_session, "rel-member@sp.com")
    joined_at = BASE_TIME + timedelta(hours=3)
    db_session.add(
        SubjectMember(
            subject_id=subject.id, user_id=member_id, created_at=joined_at
        )
    )
    await db_session.commit()

    # Owner: never "joined" their own space.
    owned = _by_slug(
        (
            await async_client.get(
                "/api/v1/subjects/",
                headers={"Authorization": f"Bearer {owner_token}"},
            )
        ).json()
    )["shared"]
    assert owned["relation"] == "owner"
    assert owned["joined_at"] is None
    assert owned["is_owner"] is True

    # Member: carries the membership timestamp.
    joined = _by_slug(
        (
            await async_client.get(
                "/api/v1/subjects/",
                headers={"Authorization": f"Bearer {member_token}"},
            )
        ).json()
    )["shared"]
    assert joined["relation"] == "member"
    assert _dt(joined["joined_at"]) == joined_at
    assert joined["is_subscribed"] is True

    # Stranger browsing discovery: no relationship at all.
    stranger_token = await _register(async_client, "rel-stranger@sp.com")
    seen = _by_slug(
        (
            await async_client.get(
                "/api/v1/subjects/public",
                headers={"Authorization": f"Bearer {stranger_token}"},
            )
        ).json()
    )["shared"]
    assert seen["relation"] == "none"
    assert seen["joined_at"] is None


# --------------------------------------------------------------------------- #
# member avatar preview
# --------------------------------------------------------------------------- #


async def test_members_preview_puts_owner_first_caps_at_five_and_hides_emails(
    async_client: AsyncClient, db_session
):
    owner_token = await _register(
        async_client, "stack-owner@sp.com", username="stack-owner"
    )
    owner_id = await _uid(db_session, "stack-owner@sp.com")
    subject = await _make_subject(
        db_session, name="Crowd", slug="crowd", owner_id=owner_id
    )

    for index in range(7):
        await _register(async_client, f"stack-{index}@sp.com")
        member_id = await _uid(db_session, f"stack-{index}@sp.com")
        db_session.add(
            SubjectMember(subject_id=subject.id, user_id=member_id)
        )
    await db_session.commit()

    resp = await async_client.get(
        "/api/v1/subjects/", headers={"Authorization": f"Bearer {owner_token}"}
    )
    space = _by_slug(resp.json())["crowd"]

    members = space["members"]
    # Owner first, then at most 5 members — the stack shows 6 faces while
    # member_count still reports every person with access, so the UI can say +N.
    assert members[0]["username"] == "stack-owner"
    assert len(members) == 6
    assert space["member_count"] == 7

    for member in members:
        assert "email" not in member
        assert set(member) == {"id", "username", "full_name", "avatar_url"}
    # The owner is never duplicated into the member slots.
    assert [m["id"] for m in members].count(owner_id) == 1


# --------------------------------------------------------------------------- #
# ?q= search
# --------------------------------------------------------------------------- #


async def test_search_matches_name_and_description_case_insensitively(
    async_client: AsyncClient, db_session
):
    token = await _register(async_client, "q-user@sp.com")
    headers = {"Authorization": f"Bearer {token}"}
    owner_id = await _uid(db_session, "q-user@sp.com")

    await _make_subject(db_session, name="Biology", slug="bio", owner_id=owner_id)
    await _make_subject(
        db_session,
        name="Notes",
        slug="notes",
        owner_id=owner_id,
        description="Study of CELLS and membranes",
    )
    await _make_subject(db_session, name="History", slug="hist", owner_id=owner_id)

    by_name = await async_client.get("/api/v1/subjects/?q=biol", headers=headers)
    assert _slugs(by_name.json()) == ["bio"]

    by_description = await async_client.get(
        "/api/v1/subjects/?q=cells", headers=headers
    )
    assert _slugs(by_description.json()) == ["notes"]

    blank = await async_client.get("/api/v1/subjects/?q=%20", headers=headers)
    assert len(blank.json()["subjects"]) == 3


async def test_search_escapes_like_wildcards(async_client: AsyncClient, db_session):
    """``%`` and ``_`` in the term are literal characters, not LIKE operators."""
    token = await _register(async_client, "q-escape@sp.com")
    headers = {"Authorization": f"Bearer {token}"}
    owner_id = await _uid(db_session, "q-escape@sp.com")

    await _make_subject(
        db_session, name="100% Pure", slug="pure", owner_id=owner_id
    )
    await _make_subject(
        db_session, name="1000 Ways", slug="ways", owner_id=owner_id
    )
    await _make_subject(db_session, name="a_b", slug="a-under-b", owner_id=owner_id)
    await _make_subject(db_session, name="axb", slug="axb", owner_id=owner_id)

    percent = await async_client.get("/api/v1/subjects/?q=100%25", headers=headers)
    assert _slugs(percent.json()) == ["pure"]

    underscore = await async_client.get("/api/v1/subjects/?q=a_b", headers=headers)
    assert _slugs(underscore.json()) == ["a-under-b"]


# --------------------------------------------------------------------------- #
# sorting
# --------------------------------------------------------------------------- #


async def test_list_subjects_sorts_by_every_documented_key(
    async_client: AsyncClient, db_session
):
    """Three spaces with controlled timestamps, one ordering assertion per key."""
    await _register(async_client, "sort-owner@sp.com")
    owner_id = await _uid(db_session, "sort-owner@sp.com")
    caller_token = await _register(async_client, "sort-caller@sp.com")
    caller_id = await _uid(db_session, "sort-caller@sp.com")
    headers = {"Authorization": f"Bearer {caller_token}"}

    # "charlie" is the caller's own (newest, least active); "alpha"/"bravo" are
    # owned by someone else and joined by the caller at known times.
    alpha = await _make_subject(
        db_session, name="Alpha", slug="alpha", owner_id=owner_id, is_global=True
    )
    bravo = await _make_subject(
        db_session, name="Bravo", slug="bravo", owner_id=owner_id, is_global=True
    )
    charlie = await _make_subject(
        db_session, name="Charlie", slug="charlie", owner_id=caller_id
    )
    await _set_created_at(db_session, alpha.id, BASE_TIME)
    await _set_created_at(db_session, bravo.id, BASE_TIME + timedelta(days=1))
    await _set_created_at(db_session, charlie.id, BASE_TIME + timedelta(days=2))

    db_session.add_all(
        [
            # Joined bravo first, alpha later -> joined order is alpha, bravo.
            SubjectMember(
                subject_id=bravo.id,
                user_id=caller_id,
                created_at=BASE_TIME + timedelta(days=3),
            ),
            SubjectMember(
                subject_id=alpha.id,
                user_id=caller_id,
                created_at=BASE_TIME + timedelta(days=4),
            ),
            # Activity makes bravo the most recently active space.
            ActivityEvent(
                subject_id=bravo.id,
                actor_user_id=owner_id,
                event_type="document_uploaded",
                payload={},
                created_at=BASE_TIME + timedelta(days=10),
            ),
            ActivityEvent(
                subject_id=alpha.id,
                actor_user_id=owner_id,
                event_type="document_uploaded",
                payload={},
                created_at=BASE_TIME + timedelta(days=5),
            ),
        ]
    )
    await db_session.commit()

    recent = await async_client.get("/api/v1/subjects/?sort=recent", headers=headers)
    assert _slugs(recent.json()) == ["bravo", "alpha", "charlie"]

    # ``recent`` is the default, so no sort param must give the same order.
    default = await async_client.get("/api/v1/subjects/", headers=headers)
    assert _slugs(default.json()) == _slugs(recent.json())

    # ``joined`` falls back to the space's creation for the owned one.
    joined = await async_client.get("/api/v1/subjects/?sort=joined", headers=headers)
    assert _slugs(joined.json()) == ["alpha", "bravo", "charlie"]

    newest = await async_client.get("/api/v1/subjects/?sort=newest", headers=headers)
    assert _slugs(newest.json()) == ["charlie", "bravo", "alpha"]

    by_name = await async_client.get("/api/v1/subjects/?sort=name", headers=headers)
    assert _slugs(by_name.json()) == ["alpha", "bravo", "charlie"]


async def test_list_subjects_filters_by_visibility_and_relation(
    async_client: AsyncClient, db_session
):
    await _register(async_client, "filter-owner@sp.com")
    owner_id = await _uid(db_session, "filter-owner@sp.com")
    caller_token = await _register(async_client, "filter-caller@sp.com")
    caller_id = await _uid(db_session, "filter-caller@sp.com")
    headers = {"Authorization": f"Bearer {caller_token}"}

    joined = await _make_subject(
        db_session,
        name="Joined",
        slug="joined",
        owner_id=owner_id,
        is_global=True,
    )
    await _make_subject(
        db_session, name="Mine", slug="mine", owner_id=caller_id, is_global=False
    )
    db_session.add(SubjectMember(subject_id=joined.id, user_id=caller_id))
    await db_session.commit()

    owned = await async_client.get("/api/v1/subjects/?relation=owner", headers=headers)
    assert _slugs(owned.json()) == ["mine"]

    member = await async_client.get(
        "/api/v1/subjects/?relation=member", headers=headers
    )
    assert _slugs(member.json()) == ["joined"]

    public = await async_client.get(
        "/api/v1/subjects/?visibility=public", headers=headers
    )
    assert _slugs(public.json()) == ["joined"]

    private = await async_client.get(
        "/api/v1/subjects/?visibility=private", headers=headers
    )
    assert _slugs(private.json()) == ["mine"]


@pytest.mark.parametrize(
    "query",
    [
        "sort=whenever",
        "visibility=semi-public",
        "relation=lurker",
    ],
)
async def test_list_subjects_rejects_unknown_enum_values(
    async_client: AsyncClient, query: str
):
    """Unknown filter values are a 422, never a silent fallback to the default."""
    token = await _register(async_client, f"enum-{query[:4]}@sp.com")
    resp = await async_client.get(
        f"/api/v1/subjects/?{query}", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# --------------------------------------------------------------------------- #
# /subjects/public — exclude_mine + pagination
# --------------------------------------------------------------------------- #


async def test_public_exclude_mine_hides_owned_and_joined_spaces(
    async_client: AsyncClient, db_session
):
    await _register(async_client, "disc-owner@sp.com")
    owner_id = await _uid(db_session, "disc-owner@sp.com")
    caller_token = await _register(async_client, "disc-caller@sp.com")
    caller_id = await _uid(db_session, "disc-caller@sp.com")
    headers = {"Authorization": f"Bearer {caller_token}"}

    joined = await _make_subject(
        db_session, name="Joined", slug="d-joined", owner_id=owner_id, is_global=True
    )
    await _make_subject(
        db_session, name="Mine", slug="d-mine", owner_id=caller_id, is_global=True
    )
    await _make_subject(
        db_session, name="Fresh", slug="d-fresh", owner_id=owner_id, is_global=True
    )
    db_session.add(SubjectMember(subject_id=joined.id, user_id=caller_id))
    await db_session.commit()

    excluded = await async_client.get("/api/v1/subjects/public", headers=headers)
    assert excluded.status_code == status.HTTP_200_OK, excluded.text
    assert _slugs(excluded.json()) == ["d-fresh"]
    assert excluded.json()["total"] == 1

    included = await async_client.get(
        "/api/v1/subjects/public?exclude_mine=false", headers=headers
    )
    assert set(_slugs(included.json())) == {"d-joined", "d-mine", "d-fresh"}
    assert included.json()["total"] == 3


async def test_public_paginates_with_total_and_has_more(
    async_client: AsyncClient, db_session
):
    owner_token = await _register(async_client, "page-owner@sp.com")  # noqa: F841
    owner_id = await _uid(db_session, "page-owner@sp.com")
    caller_token = await _register(async_client, "page-caller@sp.com")
    headers = {"Authorization": f"Bearer {caller_token}"}

    for index in range(5):
        subject = await _make_subject(
            db_session,
            name=f"Space {index}",
            slug=f"page-{index}",
            owner_id=owner_id,
            is_global=True,
        )
        # Newest last -> sort=newest returns page-4 .. page-0.
        await _set_created_at(db_session, subject.id, BASE_TIME + timedelta(days=index))

    first = await async_client.get(
        "/api/v1/subjects/public?limit=2&offset=0", headers=headers
    )
    assert first.status_code == status.HTTP_200_OK, first.text
    assert _slugs(first.json()) == ["page-4", "page-3"]
    assert first.json()["total"] == 5
    assert first.json()["has_more"] is True

    last = await async_client.get(
        "/api/v1/subjects/public?limit=2&offset=4", headers=headers
    )
    assert _slugs(last.json()) == ["page-0"]
    assert last.json()["total"] == 5
    assert last.json()["has_more"] is False


async def test_public_search_and_sort_keys(async_client: AsyncClient, db_session):
    owner_token = await _register(async_client, "psort-owner@sp.com")  # noqa: F841
    owner_id = await _uid(db_session, "psort-owner@sp.com")
    caller_token = await _register(async_client, "psort-caller@sp.com")
    headers = {"Authorization": f"Bearer {caller_token}"}

    old = await _make_subject(
        db_session, name="Old Space", slug="p-old", owner_id=owner_id, is_global=True
    )
    new = await _make_subject(
        db_session, name="New Space", slug="p-new", owner_id=owner_id, is_global=True
    )
    await _set_created_at(db_session, old.id, BASE_TIME)
    await _set_created_at(db_session, new.id, BASE_TIME + timedelta(days=1))

    # The older space is the busier one: documents + members + an event.
    extra_member = await _register(async_client, "psort-member@sp.com")  # noqa: F841
    extra_member_id = await _uid(db_session, "psort-member@sp.com")
    db_session.add_all(
        [
            SubjectMember(subject_id=old.id, user_id=extra_member_id),
            Document(
                subject_id=old.id,
                filename="a.pdf",
                file_path="/tmp/a.pdf",
                total_pages=1,
                owner_id=owner_id,
                uploaded_at=BASE_TIME + timedelta(days=9),
            ),
            ActivityEvent(
                subject_id=old.id,
                actor_user_id=owner_id,
                event_type="document_uploaded",
                payload={},
                created_at=BASE_TIME + timedelta(days=9),
            ),
        ]
    )
    await db_session.commit()

    newest = await async_client.get("/api/v1/subjects/public", headers=headers)
    assert _slugs(newest.json()) == ["p-new", "p-old"]

    for sort_key in ("active", "members", "documents"):
        resp = await async_client.get(
            f"/api/v1/subjects/public?sort={sort_key}", headers=headers
        )
        assert _slugs(resp.json()) == ["p-old", "p-new"], sort_key

    by_name = await async_client.get(
        "/api/v1/subjects/public?sort=name", headers=headers
    )
    assert _slugs(by_name.json()) == ["p-new", "p-old"]

    searched = await async_client.get(
        "/api/v1/subjects/public?q=OLD", headers=headers
    )
    assert _slugs(searched.json()) == ["p-old"]
    assert searched.json()["total"] == 1


@pytest.mark.parametrize("query", ["sort=trending", "limit=0", "limit=101", "offset=-1"])
async def test_public_rejects_out_of_range_query_params(
    async_client: AsyncClient, query: str
):
    token = await _register(async_client, f"pbad-{abs(hash(query)) % 9999}@sp.com")
    resp = await async_client.get(
        f"/api/v1/subjects/public?{query}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# --------------------------------------------------------------------------- #
# page-image dpi bounds (PDF zoom)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("dpi", [95, 401])
async def test_page_image_rejects_out_of_range_dpi(
    async_client: AsyncClient, dpi: int
):
    """``dpi`` is validated before the handler runs, so no document is needed."""
    token = await _register(async_client, f"dpi-{dpi}@sp.com")
    resp = await async_client.get(
        f"/api/v1/documents/999999/pages/0/image?dpi={dpi}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


@pytest.mark.parametrize("dpi", [96, 400])
async def test_page_image_accepts_dpi_bounds(async_client: AsyncClient, dpi: int):
    """The bounds themselves are valid — they get past validation to the 404."""
    token = await _register(async_client, f"dpi-ok-{dpi}@sp.com")
    resp = await async_client.get(
        f"/api/v1/documents/999999/pages/0/image?dpi={dpi}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
