"""Activity feed, members-summary, owner UserRef, and the by-owner resolver
(CONTRACTS C3/C4/C5). DB-backed via the real ``async_client``/``db_session``.
"""

import pytest
from app.models.user import User
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import select

pytestmark = pytest.mark.asyncio


async def _register(client: AsyncClient, email: str, *, username: str | None = None) -> str:
    body = {"email": email, "password": "secretpw", "full_name": email.split("@")[0]}
    if username is not None:
        body["username"] = username
    resp = await client.post("/api/v1/auth/register", json=body)
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _uid(session, email: str) -> int:
    return (await session.execute(select(User).where(User.email == email))).scalar_one().id


# --------------------------------------------------------------------------- #
# owner UserRef on subject list responses (C4)
# --------------------------------------------------------------------------- #


async def test_owner_userref_present_on_list_and_public(async_client: AsyncClient):
    token = await _register(async_client, "ownerref@a.com", username="owner-ref")
    headers = {"Authorization": f"Bearer {token}"}
    await async_client.post(
        "/api/v1/subjects/",
        json={"name": "Space", "slug": "sp", "is_global": True},
        headers=headers,
    )

    listed = await async_client.get("/api/v1/subjects/", headers=headers)
    owner = listed.json()["subjects"][0]["owner"]
    assert owner["username"] == "owner-ref"
    assert owner["full_name"] == "ownerref"
    assert "email" not in owner

    # exclude_mine=false: discovery hides the caller's own spaces by default, and
    # this assertion is about the owner UserRef, not about the discovery filter.
    public = await async_client.get(
        "/api/v1/subjects/public?exclude_mine=false", headers=headers
    )
    assert public.json()["subjects"][0]["owner"]["username"] == "owner-ref"


async def test_list_includes_subscribed_space(async_client: AsyncClient, db_session):
    """Regression for the build_subject_responses refactor: a subscribed (non-owned)
    space still appears in GET /subjects/ with is_subscribed=true, is_owner=false."""
    owner_token = await _register(async_client, "sub-list-owner@a.com", username="sub-owner")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    created = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "Pub", "slug": "sublist", "is_global": True},
        headers=owner_headers,
    )
    sid = created.json()["id"]

    member_token = await _register(async_client, "sub-list-member@a.com")
    member_headers = {"Authorization": f"Bearer {member_token}"}
    await async_client.post(f"/api/v1/subjects/{sid}/subscribe", headers=member_headers)

    listed = await async_client.get("/api/v1/subjects/", headers=member_headers)
    by_slug = {s["slug"]: s for s in listed.json()["subjects"]}
    assert "sublist" in by_slug
    assert by_slug["sublist"]["is_subscribed"] is True
    assert by_slug["sublist"]["is_owner"] is False
    assert by_slug["sublist"]["owner"]["username"] == "sub-owner"


# --------------------------------------------------------------------------- #
# Activity recording + feed access (C5)
# --------------------------------------------------------------------------- #


async def test_activity_records_create_publish_rename(async_client: AsyncClient):
    token = await _register(async_client, "act-owner@a.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "Orig", "slug": "act", "is_global": False},
        headers=headers,
    )
    sid = created.json()["id"]
    # Rename + publish in one PATCH -> two distinct events.
    await async_client.patch(
        f"/api/v1/subjects/{sid}",
        json={"name": "Renamed", "is_global": True},
        headers=headers,
    )

    resp = await async_client.get(
        f"/api/v1/subjects/{sid}/activity", headers=headers
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    events = resp.json()
    types = [e["event_type"] for e in events]
    assert "space_created" in types
    assert "space_renamed" in types
    assert "space_published" in types
    # Newest-first: the PATCH events precede the create event.
    assert types.index("space_created") == len(types) - 1
    renamed = next(e for e in events if e["event_type"] == "space_renamed")
    assert renamed["payload"] == {"from": "Orig", "to": "Renamed"}
    assert renamed["actor"]["id"] is not None
    assert "email" not in renamed["actor"]


async def test_activity_newest_first_ordering(async_client: AsyncClient, db_session):
    token = await _register(async_client, "order-owner@a.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = await async_client.post(
        "/api/v1/subjects/", json={"name": "O", "slug": "ord"}, headers=headers
    )
    sid = created.json()["id"]
    # Three renames produce ordered events.
    for name in ("A", "B", "C"):
        await async_client.patch(
            f"/api/v1/subjects/{sid}", json={"name": name}, headers=headers
        )
    resp = await async_client.get(f"/api/v1/subjects/{sid}/activity", headers=headers)
    renames = [e for e in resp.json() if e["event_type"] == "space_renamed"]
    tos = [e["payload"]["to"] for e in renames]
    assert tos == ["C", "B", "A"]  # newest first


async def test_activity_limit_param(async_client: AsyncClient):
    token = await _register(async_client, "limit-owner@a.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = await async_client.post(
        "/api/v1/subjects/", json={"name": "L", "slug": "lim"}, headers=headers
    )
    sid = created.json()["id"]
    for name in ("A", "B", "C"):
        await async_client.patch(
            f"/api/v1/subjects/{sid}", json={"name": name}, headers=headers
        )
    resp = await async_client.get(
        f"/api/v1/subjects/{sid}/activity?limit=2", headers=headers
    )
    assert resp.status_code == status.HTTP_200_OK
    assert len(resp.json()) == 2


async def test_activity_community_non_member_gets_403(
    async_client: AsyncClient, db_session
):
    owner_token = await _register(async_client, "act-pub-owner@a.com")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    created = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "Pub", "slug": "pubact", "is_global": True},
        headers=owner_headers,
    )
    sid = created.json()["id"]

    # A community browser has subject ACCESS (it's public) but is not a member.
    stranger_token = await _register(async_client, "stranger@a.com")
    resp = await async_client.get(
        f"/api/v1/subjects/{sid}/activity",
        headers={"Authorization": f"Bearer {stranger_token}"},
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert resp.json()["detail"] == "Join this space to see its activity"


async def test_activity_member_can_see_and_join_recorded(
    async_client: AsyncClient, db_session
):
    owner_token = await _register(async_client, "join-owner@a.com")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    created = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "J", "slug": "joinsp", "is_global": True},
        headers=owner_headers,
    )
    sid = created.json()["id"]

    member_token = await _register(async_client, "joiner@a.com")
    member_headers = {"Authorization": f"Bearer {member_token}"}
    sub = await async_client.post(
        f"/api/v1/subjects/{sid}/subscribe", headers=member_headers
    )
    assert sub.status_code == status.HTTP_204_NO_CONTENT

    # The member can now read the feed and sees their own member_joined event.
    resp = await async_client.get(
        f"/api/v1/subjects/{sid}/activity", headers=member_headers
    )
    assert resp.status_code == status.HTTP_200_OK
    joined = [e for e in resp.json() if e["event_type"] == "member_joined"]
    assert joined and joined[0]["payload"] == {"via": "subscribe"}


async def test_activity_member_add_remove_payload_user(
    async_client: AsyncClient, db_session
):
    owner_token = await _register(async_client, "mgr-owner@a.com")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    created = await async_client.post(
        "/api/v1/subjects/", json={"name": "M", "slug": "mgr"}, headers=owner_headers
    )
    sid = created.json()["id"]

    await _register(async_client, "addee@a.com", username="addee")
    addee_id = await _uid(db_session, "addee@a.com")

    add = await async_client.post(
        f"/api/v1/subjects/{sid}/members",
        json={"email": "addee@a.com"},
        headers=owner_headers,
    )
    assert add.status_code == status.HTTP_201_CREATED
    await async_client.delete(
        f"/api/v1/subjects/{sid}/members/{addee_id}", headers=owner_headers
    )

    resp = await async_client.get(f"/api/v1/subjects/{sid}/activity", headers=owner_headers)
    events = {e["event_type"]: e for e in resp.json()}
    assert events["member_joined"]["payload"]["via"] == "added"
    assert events["member_joined"]["payload"]["user"]["username"] == "addee"
    assert events["member_removed"]["payload"]["user"]["id"] == addee_id


# --------------------------------------------------------------------------- #
# GET /subjects/{id}/members/summary (C3)
# --------------------------------------------------------------------------- #


async def test_members_summary_owner_first_and_count(
    async_client: AsyncClient, db_session
):
    owner_token = await _register(async_client, "sum-owner@a.com", username="sum-owner")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    created = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "S", "slug": "sum", "is_global": True},
        headers=owner_headers,
    )
    sid = created.json()["id"]

    member_token = await _register(async_client, "sum-member@a.com", username="sum-member")
    await async_client.post(
        f"/api/v1/subjects/{sid}/subscribe",
        headers={"Authorization": f"Bearer {member_token}"},
    )

    resp = await async_client.get(
        f"/api/v1/subjects/{sid}/members/summary", headers=owner_headers
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    body = resp.json()
    assert body["count"] == 2  # owner + 1 member
    assert body["members"][0]["username"] == "sum-owner"  # owner first
    usernames = {m["username"] for m in body["members"]}
    assert usernames == {"sum-owner", "sum-member"}
    for m in body["members"]:
        assert "email" not in m


async def test_members_summary_accessible_to_community_browser(
    async_client: AsyncClient, db_session
):
    owner_token = await _register(async_client, "sum-pub@a.com", username="sum-pub")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    created = await async_client.post(
        "/api/v1/subjects/",
        json={"name": "SP", "slug": "sumpub", "is_global": True},
        headers=owner_headers,
    )
    sid = created.json()["id"]

    # A non-member community browser of a PUBLIC space may read the summary.
    stranger_token = await _register(async_client, "sum-stranger@a.com")
    resp = await async_client.get(
        f"/api/v1/subjects/{sid}/members/summary",
        headers={"Authorization": f"Bearer {stranger_token}"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["count"] == 1  # just the owner


# --------------------------------------------------------------------------- #
# GET /subjects/by-owner/{username}/{slug} resolver (C3) — 200/403/404 matrix
# --------------------------------------------------------------------------- #


async def _make_owner_with_space(
    async_client, db_session, *, email, username, slug, is_global
):
    token = await _register(async_client, email, username=username)
    headers = {"Authorization": f"Bearer {token}"}
    await async_client.post(
        "/api/v1/subjects/",
        json={"name": slug, "slug": slug, "is_global": is_global},
        headers=headers,
    )
    return token, headers


async def test_by_owner_owner_gets_200(async_client: AsyncClient, db_session):
    token, headers = await _make_owner_with_space(
        async_client, db_session, email="bo-owner@a.com", username="bo-owner",
        slug="bio", is_global=False,
    )
    resp = await async_client.get(
        "/api/v1/subjects/by-owner/bo-owner/bio", headers=headers
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert resp.json()["slug"] == "bio"
    assert resp.json()["is_owner"] is True


async def test_by_owner_member_gets_200(async_client: AsyncClient, db_session):
    _, owner_headers = await _make_owner_with_space(
        async_client, db_session, email="bo-owner2@a.com", username="bo-owner2",
        slug="pubbio", is_global=True,
    )
    # subject id
    sid = (await async_client.get("/api/v1/subjects/", headers=owner_headers)).json()[
        "subjects"
    ][0]["id"]
    member_token = await _register(async_client, "bo-member@a.com")
    member_headers = {"Authorization": f"Bearer {member_token}"}
    await async_client.post(f"/api/v1/subjects/{sid}/subscribe", headers=member_headers)

    resp = await async_client.get(
        "/api/v1/subjects/by-owner/bo-owner2/pubbio", headers=member_headers
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["is_subscribed"] is True


async def test_by_owner_public_non_member_gets_200(async_client: AsyncClient, db_session):
    await _make_owner_with_space(
        async_client, db_session, email="bo-owner3@a.com", username="bo-owner3",
        slug="openpub", is_global=True,
    )
    stranger_token = await _register(async_client, "bo-stranger@a.com")
    resp = await async_client.get(
        "/api/v1/subjects/by-owner/bo-owner3/openpub",
        headers={"Authorization": f"Bearer {stranger_token}"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["is_owner"] is False
    assert resp.json()["is_subscribed"] is False


async def test_by_owner_private_non_member_gets_403(async_client: AsyncClient, db_session):
    await _make_owner_with_space(
        async_client, db_session, email="bo-owner4@a.com", username="bo-owner4",
        slug="secret", is_global=False,
    )
    stranger_token = await _register(async_client, "bo-stranger2@a.com")
    resp = await async_client.get(
        "/api/v1/subjects/by-owner/bo-owner4/secret",
        headers={"Authorization": f"Bearer {stranger_token}"},
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert resp.json()["detail"] == "This space is private"


async def test_by_owner_unknown_user_404(async_client: AsyncClient):
    token = await _register(async_client, "bo-nf@a.com")
    resp = await async_client.get(
        "/api/v1/subjects/by-owner/ghost/whatever",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


async def test_by_owner_unknown_slug_404(async_client: AsyncClient, db_session):
    _, headers = await _make_owner_with_space(
        async_client, db_session, email="bo-owner5@a.com", username="bo-owner5",
        slug="exists", is_global=True,
    )
    resp = await async_client.get(
        "/api/v1/subjects/by-owner/bo-owner5/does-not-exist", headers=headers
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


async def test_by_owner_case_insensitive_owner(async_client: AsyncClient, db_session):
    _, headers = await _make_owner_with_space(
        async_client, db_session, email="bo-owner6@a.com", username="bo-owner6",
        slug="ci", is_global=True,
    )
    resp = await async_client.get(
        "/api/v1/subjects/by-owner/BO-Owner6/ci", headers=headers
    )
    assert resp.status_code == status.HTTP_200_OK
