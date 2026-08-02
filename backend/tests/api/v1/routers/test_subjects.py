"""Subject publishing + hardening: any owner may set is_global (create + PATCH)
since the v2 pivot (DECISIONS D2), duplicate slug -> 409, and DELETE cascades DB
rows + removes the subject's on-disk files.
"""

import pytest
from app.models.activity_event import ActivityEvent
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.folder import Folder
from app.models.study import FlashcardDeck, Quiz, StudyGuide
from app.models.subject import Subject
from app.models.subject_invite import SubjectInvite
from app.models.subject_member import SubjectMember
from app.models.user import User
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select, update

pytestmark = pytest.mark.asyncio


async def _register_and_token(client: AsyncClient, email: str) -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secretpw", "full_name": "T"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _promote_to_admin(session, email: str) -> None:
    await session.execute(
        update(User).where(User.email == email).values(is_admin=True)
    )
    await session.commit()


async def _user_id(session, email: str) -> int:
    res = await session.execute(select(User).where(User.email == email))
    return res.scalar_one().id


# --------------------------------------------------------------------------- #
# is_global is open to any owner (v2 pivot — DECISIONS D2)
# --------------------------------------------------------------------------- #


async def test_non_admin_owner_can_create_global_subject(async_client: AsyncClient):
    # v2 reversal: a non-admin may publish their own space to the community.
    token = await _register_and_token(async_client, "plebe@sub.com")
    resp = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "G", "slug": "g1", "is_global": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    assert resp.json()["is_global"] is True


async def test_non_admin_can_create_private_subject(async_client: AsyncClient):
    token = await _register_and_token(async_client, "plebe2@sub.com")
    resp = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "P", "slug": "p1", "is_global": False},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.json()["is_global"] is False


async def test_admin_can_create_global_subject(
    async_client: AsyncClient, db_session
):
    token = await _register_and_token(async_client, "admin@sub.com")
    await _promote_to_admin(db_session, "admin@sub.com")
    resp = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "G", "slug": "g2", "is_global": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.json()["is_global"] is True


async def test_non_admin_owner_can_patch_subject_global(async_client: AsyncClient):
    # v2 reversal: the owner may flip their own space public via PATCH.
    token = await _register_and_token(async_client, "plebe3@sub.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "P", "slug": "p3", "is_global": False},
        headers=headers,
    )
    subject_id = created.json()["id"]

    resp = await async_client.patch(
        f"/api/v1/subjects/{subject_id}",
        json={"is_global": True},
        headers=headers,
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert resp.json()["is_global"] is True


async def test_patch_noop_global_is_allowed_for_non_admin(async_client: AsyncClient):
    # Re-sending the SAME is_global value (false) must not 403.
    token = await _register_and_token(async_client, "plebe4@sub.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "P", "slug": "p4", "is_global": False},
        headers=headers,
    )
    subject_id = created.json()["id"]

    resp = await async_client.patch(
        f"/api/v1/subjects/{subject_id}",
        json={"is_global": False, "name": "P-renamed"},
        headers=headers,
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["name"] == "P-renamed"


# --------------------------------------------------------------------------- #
# GET /subjects/public — correct counts without N+1 (CONTRACTS C4)
# --------------------------------------------------------------------------- #


async def test_public_list_returns_correct_counts(
    async_client: AsyncClient, db_session
):
    """The public list computes document_count / member_count / is_subscribed in
    one grouped query (no per-row member lookup). Assert the numbers are right
    for a populated space, an empty space, and for both the owner and a member.
    """
    owner_token = await _register_and_token(async_client, "counts-owner@sub.com")
    owner_id = await _user_id(db_session, "counts-owner@sub.com")

    # A published space with 2 documents.
    populated = Subject(
        name="Populated", slug="populated", owner_id=owner_id, is_global=True
    )
    # A second published space with NO documents / members — must still appear
    # with zero counts (guards the LEFT JOIN + coalesce, not an INNER JOIN).
    empty = Subject(name="Empty", slug="empty", owner_id=owner_id, is_global=True)
    db_session.add_all([populated, empty])
    await db_session.commit()
    await db_session.refresh(populated)

    db_session.add_all(
        [
            Document(
                subject_id=populated.id,
                filename="a.pdf",
                file_path="/tmp/a.pdf",
                total_pages=1,
                owner_id=owner_id,
            ),
            Document(
                subject_id=populated.id,
                filename="b.pdf",
                file_path="/tmp/b.pdf",
                total_pages=1,
                owner_id=owner_id,
            ),
        ]
    )
    await db_session.commit()

    # A second user subscribes to the populated space (one member).
    member_token = await _register_and_token(async_client, "counts-member@sub.com")
    member_id = await _user_id(db_session, "counts-member@sub.com")
    db_session.add(SubjectMember(subject_id=populated.id, user_id=member_id))
    await db_session.commit()

    # As the member: 2 docs, 1 member, not owner, subscribed. ``exclude_mine``
    # is off throughout: this test is about the counts, and discovery hides
    # owned/joined spaces by default.
    resp = await async_client.get(
        "/api/v1/subjects/public?exclude_mine=false",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    by_slug = {s["slug"]: s for s in resp.json()["subjects"]}

    assert by_slug["populated"]["document_count"] == 2
    assert by_slug["populated"]["member_count"] == 1
    assert by_slug["populated"]["is_owner"] is False
    assert by_slug["populated"]["is_subscribed"] is True

    assert by_slug["empty"]["document_count"] == 0
    assert by_slug["empty"]["member_count"] == 0

    # As the owner: same counts, is_owner true, is_subscribed forced false.
    resp_owner = await async_client.get(
        "/api/v1/subjects/public?exclude_mine=false",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    owner_by_slug = {s["slug"]: s for s in resp_owner.json()["subjects"]}
    assert owner_by_slug["populated"]["document_count"] == 2
    assert owner_by_slug["populated"]["member_count"] == 1
    assert owner_by_slug["populated"]["is_owner"] is True
    assert owner_by_slug["populated"]["is_subscribed"] is False


# --------------------------------------------------------------------------- #
# duplicate slug -> 409
# --------------------------------------------------------------------------- #


async def test_duplicate_slug_returns_409(async_client: AsyncClient):
    token = await _register_and_token(async_client, "dup@sub.com")
    headers = {"Authorization": f"Bearer {token}"}
    body = {"name": "D", "slug": "dup-slug", "is_global": False}
    first = await async_client.post("/api/v1/subjects/", json=body, headers=headers)
    assert first.status_code == status.HTTP_201_CREATED
    second = await async_client.post("/api/v1/subjects/", json=body, headers=headers)
    assert second.status_code == status.HTTP_409_CONFLICT


# --------------------------------------------------------------------------- #
# Per-owner slug uniqueness (owner-scoped URLs)
# --------------------------------------------------------------------------- #


async def test_two_owners_can_create_the_same_slug(async_client: AsyncClient):
    """Slugs are unique PER OWNER: two different users may each own 'biology'."""
    token_a = await _register_and_token(async_client, "owner-a@slug.com")
    token_b = await _register_and_token(async_client, "owner-b@slug.com")
    body = {"name": "Biology", "slug": "biology", "is_global": False}
    a = await async_client.post(
        "/api/v1/subjects/", json=body, headers={"Authorization": f"Bearer {token_a}"}
    )
    b = await async_client.post(
        "/api/v1/subjects/", json=body, headers={"Authorization": f"Bearer {token_b}"}
    )
    assert a.status_code == status.HTTP_201_CREATED, a.text
    assert b.status_code == status.HTTP_201_CREATED, b.text
    assert a.json()["slug"] == b.json()["slug"] == "biology"
    assert a.json()["id"] != b.json()["id"]


async def test_same_owner_same_slug_returns_409(async_client: AsyncClient):
    token = await _register_and_token(async_client, "same-owner@slug.com")
    headers = {"Authorization": f"Bearer {token}"}
    body = {"name": "Biology", "slug": "biology"}
    first = await async_client.post("/api/v1/subjects/", json=body, headers=headers)
    assert first.status_code == status.HTTP_201_CREATED
    second = await async_client.post("/api/v1/subjects/", json=body, headers=headers)
    assert second.status_code == status.HTTP_409_CONFLICT
    assert second.json()["detail"] == "You already have a space with this URL slug"


async def test_owner_username_present_in_create_and_list(async_client: AsyncClient):
    # Register a user WITH a handle, then create a space owned by them.
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "handle-owner@slug.com", "password": "secretpw", "username": "prof-x"},
    )
    assert reg.status_code == status.HTTP_201_CREATED, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    created = await async_client.post(
        "/api/v1/subjects/", json={"name": "Genetics", "slug": "genetics"}, headers=headers
    )
    assert created.status_code == status.HTTP_201_CREATED, created.text
    assert created.json()["owner_username"] == "prof-x"

    listed = await async_client.get("/api/v1/subjects/", headers=headers)
    by_slug = {s["slug"]: s for s in listed.json()["subjects"]}
    assert by_slug["genetics"]["owner_username"] == "prof-x"


async def test_owner_username_in_public_list(async_client: AsyncClient):
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "pub-owner@slug.com", "password": "secretpw", "username": "publisher"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    await async_client.post(
        "/api/v1/subjects/",
        json={"name": "Astro", "slug": "astro", "is_global": True},
        headers=headers,
    )
    # The publisher owns this space, so discovery hides it unless exclude_mine
    # is switched off.
    listed = await async_client.get(
        "/api/v1/subjects/public?exclude_mine=false", headers=headers
    )
    by_slug = {s["slug"]: s for s in listed.json()["subjects"]}
    assert by_slug["astro"]["owner_username"] == "publisher"


async def test_owner_username_null_when_owner_has_no_handle(async_client: AsyncClient):
    # A user who registered without a handle -> owner_username is null on their spaces.
    token = await _register_and_token(async_client, "no-handle-owner@slug.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = await async_client.post(
        "/api/v1/subjects/", json={"name": "NH", "slug": "no-handle"}, headers=headers
    )
    assert created.status_code == status.HTTP_201_CREATED
    assert created.json()["owner_username"] is None


# --------------------------------------------------------------------------- #
# DELETE cascades + removes files
# --------------------------------------------------------------------------- #


async def test_delete_subject_cascades_and_removes_files(
    async_client: AsyncClient, db_session, tmp_path, monkeypatch
):
    from app.api.v1.routers import subjects as subjects_router

    # Point the on-disk upload root at a temp dir so we can assert file removal.
    monkeypatch.setattr(subjects_router, "UPLOAD_DIR", tmp_path)

    token = await _register_and_token(async_client, "delowner@sub.com")
    owner_id = await _user_id(db_session, "delowner@sub.com")

    subject = Subject(name="S", slug="del-s", owner_id=owner_id, is_global=False)
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)

    folder = Folder(subject_id=subject.id, name="f", owner_id=owner_id)
    db_session.add(folder)
    await db_session.commit()
    await db_session.refresh(folder)

    # On-disk files for the subject.
    subject_dir = tmp_path / str(subject.id)
    subject_dir.mkdir(parents=True)
    pdf = subject_dir / "a.pdf"
    pdf.write_bytes(b"%PDF fake")

    doc = Document(
        subject_id=subject.id,
        folder_id=folder.id,
        filename="a.pdf",
        file_path=str(pdf),
        total_pages=1,
        owner_id=owner_id,
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)

    chunk = DocumentChunk(
        document_id=doc.id, page_number=0, chunk_index=0, content="hi"
    )
    conversation = Conversation(
        user_id=owner_id, subject_id=subject.id, title="c"
    )
    db_session.add_all([chunk, conversation])
    await db_session.commit()

    # Everything else that hangs off a space, none of which this test used to
    # cover: a member, an activity row, an invite link, and one of each private
    # study artifact (which belong to the *member*, not the owner — deleting a
    # space really does destroy other people's work).
    member = User(email="cascade-member@sub.com", hashed_password="x")
    db_session.add(member)
    await db_session.flush()
    db_session.add_all(
        [
            SubjectMember(subject_id=subject.id, user_id=member.id),
            ActivityEvent(
                subject_id=subject.id,
                actor_user_id=owner_id,
                event_type="space_created",
            ),
            SubjectInvite(
                subject_id=subject.id,
                token="cascade-invite-token",
                created_by_user_id=owner_id,
            ),
            StudyGuide(user_id=member.id, subject_id=subject.id, title="g"),
            Quiz(user_id=member.id, subject_id=subject.id, title="q"),
            FlashcardDeck(user_id=member.id, subject_id=subject.id, name="d"),
        ]
    )
    await db_session.commit()

    subject_id = subject.id
    doc_id = doc.id

    resp = await async_client.delete(
        f"/api/v1/subjects/{subject_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_204_NO_CONTENT

    # DB rows cascaded away.
    assert (
        await db_session.execute(
            select(func.count()).select_from(Subject).where(Subject.id == subject_id)
        )
    ).scalar() == 0
    assert (
        await db_session.execute(
            select(func.count()).select_from(Document).where(Document.id == doc_id)
        )
    ).scalar() == 0
    assert (
        await db_session.execute(
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.document_id == doc_id)
        )
    ).scalar() == 0
    assert (
        await db_session.execute(
            select(func.count())
            .select_from(Conversation)
            .where(Conversation.subject_id == subject_id)
        )
    ).scalar() == 0
    assert (
        await db_session.execute(
            select(func.count())
            .select_from(Folder)
            .where(Folder.subject_id == subject_id)
        )
    ).scalar() == 0

    # ORM delete-orphan (members) + DB ON DELETE CASCADE (events, invites, and
    # all three study artifacts). Nothing may be left pointing at a dead space.
    for model in (
        SubjectMember,
        ActivityEvent,
        SubjectInvite,
        StudyGuide,
        Quiz,
        FlashcardDeck,
    ):
        remaining = (
            await db_session.execute(
                select(func.count())
                .select_from(model)
                .where(model.subject_id == subject_id)
            )
        ).scalar()
        assert remaining == 0, f"{model.__tablename__} rows orphaned by space delete"

    # On-disk directory removed.
    assert not subject_dir.exists()


async def test_delete_subject_forbidden_for_non_owner_non_admin(
    async_client: AsyncClient, db_session
):
    owner_token = await _register_and_token(async_client, "o@del.com")  # noqa: F841
    owner_id = await _user_id(db_session, "o@del.com")
    subject = Subject(name="S", slug="del-403", owner_id=owner_id)
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)

    stranger_token = await _register_and_token(async_client, "s@del.com")
    resp = await async_client.delete(
        f"/api/v1/subjects/{subject.id}",
        headers={"Authorization": f"Bearer {stranger_token}"},
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


async def test_admin_can_delete_any_subject(
    async_client: AsyncClient, db_session, tmp_path, monkeypatch
):
    from app.api.v1.routers import subjects as subjects_router

    monkeypatch.setattr(subjects_router, "UPLOAD_DIR", tmp_path)

    owner_token = await _register_and_token(async_client, "owner@del2.com")  # noqa: F841
    owner_id = await _user_id(db_session, "owner@del2.com")
    subject = Subject(name="S", slug="del-admin", owner_id=owner_id)
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)
    subject_id = subject.id

    admin_token = await _register_and_token(async_client, "admin@del2.com")
    await _promote_to_admin(db_session, "admin@del2.com")

    resp = await async_client.delete(
        f"/api/v1/subjects/{subject_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == status.HTTP_204_NO_CONTENT


async def test_delete_missing_subject_returns_404(
    async_client: AsyncClient, db_session, tmp_path, monkeypatch
):
    from app.api.v1.routers import subjects as subjects_router

    monkeypatch.setattr(subjects_router, "UPLOAD_DIR", tmp_path)
    token = await _register_and_token(async_client, "nf@del.com")
    resp = await async_client.delete(
        "/api/v1/subjects/999999",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


# --------------------------------------------------------------------------- #
# password policy at the register boundary
# --------------------------------------------------------------------------- #


async def test_register_short_password_returns_422(async_client: AsyncClient):
    resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "short@pw.com", "password": "short7!", "full_name": "T"},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


async def test_register_duplicate_email_returns_409(async_client: AsyncClient):
    body = {"email": "dupe@pw.com", "password": "secretpw", "full_name": "T"}
    first = await async_client.post("/api/v1/auth/register", json=body)
    assert first.status_code == status.HTTP_201_CREATED
    second = await async_client.post("/api/v1/auth/register", json=body)
    assert second.status_code == status.HTTP_409_CONFLICT
