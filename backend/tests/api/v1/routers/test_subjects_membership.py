"""Leaving a space — ``DELETE /subjects/{id}/subscribe`` (CONTRACTS C3).

This endpoint shipped with **zero** coverage, which is why it needed a file of
its own. The reachable states are all here: owner (400), member of a public
space (204 + ``member_left``), member of a *private* space who joined by invite
(204 — the path nobody had ever exercised, and the one that would trap invited
users if it regressed), non-member (204, idempotent), and leave-then-rejoin.

Every case asserts the 204 has **no body**: C3 freezes the shape, and the
frontend already holds ``owner_username``/``slug`` so it can navigate without
one.
"""

import secrets

import pytest
from app.models.activity_event import ActivityEvent
from app.models.subject import Subject
from app.models.subject_invite import SubjectInvite
from app.models.subject_member import SubjectMember
from app.models.user import User
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select

pytestmark = pytest.mark.asyncio


async def _register_and_token(client: AsyncClient, email: str) -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secretpw", "full_name": "T"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _user_id(session, email: str) -> int:
    return (
        await session.execute(select(User).where(User.email == email))
    ).scalar_one().id


async def _make_subject(session, owner_id: int, *, slug: str, is_global: bool) -> Subject:
    subject = Subject(
        name=slug, slug=slug, owner_id=owner_id, is_global=is_global
    )
    session.add(subject)
    await session.commit()
    await session.refresh(subject)
    return subject


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _member_count(session, subject_id: int, user_id: int) -> int:
    return (
        await session.execute(
            select(func.count())
            .select_from(SubjectMember)
            .where(
                SubjectMember.subject_id == subject_id,
                SubjectMember.user_id == user_id,
            )
        )
    ).scalar()


async def _event_count(session, subject_id: int, event_type: str) -> int:
    return (
        await session.execute(
            select(func.count())
            .select_from(ActivityEvent)
            .where(
                ActivityEvent.subject_id == subject_id,
                ActivityEvent.event_type == event_type,
            )
        )
    ).scalar()


# --------------------------------------------------------------------------- #
# Public space: join -> leave
# --------------------------------------------------------------------------- #


async def test_member_leaves_public_space_204_and_row_gone(
    async_client: AsyncClient, db_session
):
    await _register_and_token(async_client, "leave-owner@m.com")
    owner_id = await _user_id(db_session, "leave-owner@m.com")
    subject = await _make_subject(db_session, owner_id, slug="leave-pub", is_global=True)

    member_token = await _register_and_token(async_client, "leave-member@m.com")
    member_id = await _user_id(db_session, "leave-member@m.com")

    joined = await async_client.post(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(member_token)
    )
    assert joined.status_code == status.HTTP_204_NO_CONTENT
    assert await _member_count(db_session, subject.id, member_id) == 1

    left = await async_client.delete(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(member_token)
    )
    assert left.status_code == status.HTTP_204_NO_CONTENT
    # C3: no response body on leave.
    assert left.content == b""

    assert await _member_count(db_session, subject.id, member_id) == 0
    assert await _event_count(db_session, subject.id, "member_left") == 1


async def test_left_space_disappears_from_my_library(
    async_client: AsyncClient, db_session
):
    """The whole point of the button: the space leaves ``GET /subjects/``."""
    await _register_and_token(async_client, "lib-owner@m.com")
    owner_id = await _user_id(db_session, "lib-owner@m.com")
    subject = await _make_subject(db_session, owner_id, slug="lib-pub", is_global=True)

    member_token = await _register_and_token(async_client, "lib-member@m.com")
    await async_client.post(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(member_token)
    )

    listed = await async_client.get("/api/v1/subjects/", headers=_auth(member_token))
    assert "lib-pub" in {s["slug"] for s in listed.json()["subjects"]}

    await async_client.delete(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(member_token)
    )

    after = await async_client.get("/api/v1/subjects/", headers=_auth(member_token))
    assert "lib-pub" not in {s["slug"] for s in after.json()["subjects"]}


# --------------------------------------------------------------------------- #
# Private space: invited member can always get back out
# --------------------------------------------------------------------------- #


async def test_invited_member_leaves_private_space_204(
    async_client: AsyncClient, db_session
):
    """A user invited into a PRIVATE space must be able to leave it.

    ``subscribe`` 400s on a private space (you cannot self-join one), but
    ``unsubscribe`` deliberately carries no such check — otherwise every
    invite-joined member of a private space would be stuck forever. This is the
    path that had never been executed.
    """
    await _register_and_token(async_client, "priv-owner@m.com")
    owner_id = await _user_id(db_session, "priv-owner@m.com")
    subject = await _make_subject(db_session, owner_id, slug="priv-sp", is_global=False)

    invite = SubjectInvite(
        subject_id=subject.id,
        token=secrets.token_urlsafe(24),
        created_by_user_id=owner_id,
    )
    db_session.add(invite)
    await db_session.commit()
    await db_session.refresh(invite)

    joiner_token = await _register_and_token(async_client, "priv-joiner@m.com")
    joiner_id = await _user_id(db_session, "priv-joiner@m.com")

    accepted = await async_client.post(
        f"/api/v1/invites/{invite.token}/accept", headers=_auth(joiner_token)
    )
    assert accepted.status_code == status.HTTP_200_OK, accepted.text
    assert await _member_count(db_session, subject.id, joiner_id) == 1

    # Sanity: the space really is private, so self-join would have been refused.
    resub = await async_client.post(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(joiner_token)
    )
    assert resub.status_code == status.HTTP_400_BAD_REQUEST

    left = await async_client.delete(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(joiner_token)
    )
    assert left.status_code == status.HTTP_204_NO_CONTENT, left.text
    assert left.content == b""
    assert await _member_count(db_session, subject.id, joiner_id) == 0

    # And they really are locked out again afterwards.
    gone = await async_client.get(
        f"/api/v1/subjects/{subject.id}/documents", headers=_auth(joiner_token)
    )
    assert gone.status_code == status.HTTP_403_FORBIDDEN


# --------------------------------------------------------------------------- #
# Owner / non-member edges
# --------------------------------------------------------------------------- #


async def test_owner_cannot_leave_own_space_400(
    async_client: AsyncClient, db_session
):
    owner_token = await _register_and_token(async_client, "self-owner@m.com")
    owner_id = await _user_id(db_session, "self-owner@m.com")
    subject = await _make_subject(db_session, owner_id, slug="own-sp", is_global=True)

    resp = await async_client.delete(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(owner_token)
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    # The space survives — leaving is not a back-door delete.
    assert (
        await db_session.execute(
            select(func.count()).select_from(Subject).where(Subject.id == subject.id)
        )
    ).scalar() == 1


async def test_non_member_leave_is_idempotent_204_without_event(
    async_client: AsyncClient, db_session
):
    await _register_and_token(async_client, "idem-owner@m.com")
    owner_id = await _user_id(db_session, "idem-owner@m.com")
    subject = await _make_subject(db_session, owner_id, slug="idem-sp", is_global=True)

    stranger_token = await _register_and_token(async_client, "idem-stranger@m.com")

    # Never joined -> still 204, and no phantom "member_left" in the feed.
    first = await async_client.delete(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(stranger_token)
    )
    assert first.status_code == status.HTTP_204_NO_CONTENT
    assert await _event_count(db_session, subject.id, "member_left") == 0

    second = await async_client.delete(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(stranger_token)
    )
    assert second.status_code == status.HTTP_204_NO_CONTENT
    assert await _event_count(db_session, subject.id, "member_left") == 0


async def test_leave_missing_space_404(async_client: AsyncClient):
    token = await _register_and_token(async_client, "nf-leave@m.com")
    resp = await async_client.delete(
        "/api/v1/subjects/999999/subscribe", headers=_auth(token)
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


async def test_leave_then_rejoin_leaves_exactly_one_membership_row(
    async_client: AsyncClient, db_session
):
    await _register_and_token(async_client, "cycle-owner@m.com")
    owner_id = await _user_id(db_session, "cycle-owner@m.com")
    subject = await _make_subject(db_session, owner_id, slug="cycle-sp", is_global=True)

    member_token = await _register_and_token(async_client, "cycle-member@m.com")
    member_id = await _user_id(db_session, "cycle-member@m.com")

    for _ in range(2):
        joined = await async_client.post(
            f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(member_token)
        )
        assert joined.status_code == status.HTTP_204_NO_CONTENT
        left = await async_client.delete(
            f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(member_token)
        )
        assert left.status_code == status.HTTP_204_NO_CONTENT

    final = await async_client.post(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(member_token)
    )
    assert final.status_code == status.HTTP_204_NO_CONTENT
    # The unique (subject_id, user_id) membership never duplicates across cycles.
    assert await _member_count(db_session, subject.id, member_id) == 1


async def test_leaving_leaves_your_documents_behind(
    async_client: AsyncClient, db_session
):
    """Documented contract: leaving does NOT withdraw what you uploaded.

    W1-F's confirm dialog has to say this, so it is pinned here rather than left
    as a docstring claim.
    """
    from app.models.document import Document

    owner_token = await _register_and_token(async_client, "keep-owner@m.com")
    owner_id = await _user_id(db_session, "keep-owner@m.com")
    subject = await _make_subject(db_session, owner_id, slug="keep-sp", is_global=True)

    member_token = await _register_and_token(async_client, "keep-member@m.com")
    member_id = await _user_id(db_session, "keep-member@m.com")
    await async_client.post(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(member_token)
    )

    doc = Document(
        subject_id=subject.id,
        filename="theirs.pdf",
        file_path="/tmp/theirs.pdf",
        total_pages=1,
        owner_id=member_id,
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)

    await async_client.delete(
        f"/api/v1/subjects/{subject.id}/subscribe", headers=_auth(member_token)
    )

    # The document survives and the owner still sees it.
    listed = await async_client.get(
        f"/api/v1/subjects/{subject.id}/documents", headers=_auth(owner_token)
    )
    assert doc.id in {d["id"] for d in listed.json()["documents"]}
