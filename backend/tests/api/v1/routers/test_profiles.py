"""Integration tests for the profile endpoints (CONTRACTS C3, DECISIONS D4).

Covers ``PATCH /users/me`` (bio/full_name/github normalization + clearing +
422 rejections) and ``GET /users/{username}`` (public profile shape, stats,
public-only spaces, reserved/unknown 404, case-insensitive match, no email leak).
"""

import pytest
from app.models.subject import Subject
from app.models.user import User
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import select

pytestmark = pytest.mark.asyncio


async def _register(client: AsyncClient, email: str, *, username: str | None = None) -> str:
    body = {"email": email, "password": "secretpw", "full_name": "Ada"}
    if username is not None:
        body["username"] = username
    resp = await client.post("/api/v1/auth/register", json=body)
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _uid(session, email: str) -> int:
    return (await session.execute(select(User).where(User.email == email))).scalar_one().id


# --------------------------------------------------------------------------- #
# PATCH /users/me
# --------------------------------------------------------------------------- #


async def test_patch_me_sets_bio_and_normalizes_github_url(async_client: AsyncClient):
    token = await _register(async_client, "patch1@p.com")
    headers = {"Authorization": f"Bearer {token}"}

    resp = await async_client.patch(
        "/api/v1/users/me",
        json={"bio": "I like graphs.", "github_url": "https://github.com/ada/repo"},
        headers=headers,
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    body = resp.json()
    assert body["bio"] == "I like graphs."
    # A full URL with an extra path segment is canonicalized to the handle.
    assert body["github_url"] == "https://github.com/ada"


async def test_patch_me_accepts_bare_handle(async_client: AsyncClient):
    token = await _register(async_client, "patch2@p.com")
    headers = {"Authorization": f"Bearer {token}"}
    resp = await async_client.patch(
        "/api/v1/users/me", json={"github_url": "ada-lovelace"}, headers=headers
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["github_url"] == "https://github.com/ada-lovelace"


async def test_patch_me_clears_with_empty_string(async_client: AsyncClient):
    token = await _register(async_client, "patch3@p.com")
    headers = {"Authorization": f"Bearer {token}"}
    # Set, then clear bio + github with "".
    await async_client.patch(
        "/api/v1/users/me",
        json={"bio": "x", "github_url": "ada"},
        headers=headers,
    )
    resp = await async_client.patch(
        "/api/v1/users/me", json={"bio": "", "github_url": ""}, headers=headers
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["bio"] is None
    assert resp.json()["github_url"] is None


async def test_patch_me_partial_leaves_other_fields(async_client: AsyncClient):
    token = await _register(async_client, "patch4@p.com")
    headers = {"Authorization": f"Bearer {token}"}
    await async_client.patch(
        "/api/v1/users/me", json={"bio": "keepme", "github_url": "ada"}, headers=headers
    )
    # PATCH only full_name; bio + github stay put (exclude_unset).
    resp = await async_client.patch(
        "/api/v1/users/me", json={"full_name": "Ada L."}, headers=headers
    )
    assert resp.status_code == status.HTTP_200_OK
    body = resp.json()
    assert body["full_name"] == "Ada L."
    assert body["bio"] == "keepme"
    assert body["github_url"] == "https://github.com/ada"


async def test_patch_me_rejects_foreign_host(async_client: AsyncClient):
    token = await _register(async_client, "patch5@p.com")
    headers = {"Authorization": f"Bearer {token}"}
    resp = await async_client.patch(
        "/api/v1/users/me", json={"github_url": "https://evil.com/x"}, headers=headers
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    assert resp.json()["detail"] == "Enter a GitHub profile URL or username"


async def test_patch_me_rejects_bad_handle(async_client: AsyncClient):
    token = await _register(async_client, "patch6@p.com")
    headers = {"Authorization": f"Bearer {token}"}
    resp = await async_client.patch(
        "/api/v1/users/me", json={"github_url": "bad handle!"}, headers=headers
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


async def test_patch_me_requires_auth(async_client: AsyncClient):
    resp = await async_client.patch("/api/v1/users/me", json={"bio": "x"})
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


# --------------------------------------------------------------------------- #
# GET /users/{username}
# --------------------------------------------------------------------------- #


async def test_public_profile_shape_and_public_spaces_only(
    async_client: AsyncClient, db_session
):
    # Owner has one public + one private space; profile shows only the public one.
    owner_token = await _register(async_client, "prof-owner@p.com", username="prof-ada")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    await async_client.patch(
        "/api/v1/users/me",
        json={"bio": "Graph theorist", "github_url": "ada"},
        headers=owner_headers,
    )
    await async_client.post(
        "/api/v1/subjects/",
        json={"name": "Public Space", "slug": "pub", "is_global": True},
        headers=owner_headers,
    )
    await async_client.post(
        "/api/v1/subjects/",
        json={"name": "Private Space", "slug": "priv", "is_global": False},
        headers=owner_headers,
    )

    # A different authed user views the profile.
    viewer_token = await _register(async_client, "viewer@p.com")
    resp = await async_client.get(
        "/api/v1/users/prof-ada",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    body = resp.json()
    assert body["username"] == "prof-ada"
    assert body["bio"] == "Graph theorist"
    assert body["github_url"] == "https://github.com/ada"
    assert "email" not in body  # never leak email
    assert body["stats"]["public_spaces"] == 1
    slugs = {s["slug"] for s in body["spaces"]}
    assert slugs == {"pub"}
    # The space carries the owner UserRef (C4) but no email.
    owner_ref = body["spaces"][0]["owner"]
    assert owner_ref["username"] == "prof-ada"
    assert "email" not in owner_ref


async def test_public_profile_shared_documents_count(
    async_client: AsyncClient, db_session
):
    from app.models.document import Document

    await _register(async_client, "shared-owner@p.com", username="sharer")
    owner_id = await _uid(db_session, "shared-owner@p.com")

    public = Subject(name="Pub", slug="pub2", owner_id=owner_id, is_global=True)
    private = Subject(name="Priv", slug="priv2", owner_id=owner_id, is_global=False)
    db_session.add_all([public, private])
    await db_session.commit()
    await db_session.refresh(public)
    await db_session.refresh(private)

    db_session.add_all(
        [
            # Counts: is_global doc in a public space.
            Document(subject_id=public.id, filename="a.pdf", file_path="/t/a", total_pages=1, owner_id=owner_id, is_global=True),
            # Does NOT count: "Only me" doc in the public space.
            Document(subject_id=public.id, filename="b.pdf", file_path="/t/b", total_pages=1, owner_id=owner_id, is_global=False),
            # Does NOT count: doc in a private space (even if flagged global).
            Document(subject_id=private.id, filename="c.pdf", file_path="/t/c", total_pages=1, owner_id=owner_id, is_global=True),
        ]
    )
    await db_session.commit()

    viewer_token = await _register(async_client, "viewer2@p.com")
    resp = await async_client.get(
        "/api/v1/users/sharer", headers={"Authorization": f"Bearer {viewer_token}"}
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert resp.json()["stats"]["shared_documents"] == 1


async def test_public_profile_case_insensitive(async_client: AsyncClient):
    await _register(async_client, "case@p.com", username="mixedcase")
    viewer_token = await _register(async_client, "case-viewer@p.com")
    resp = await async_client.get(
        "/api/v1/users/MixedCase",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["username"] == "mixedcase"


async def test_public_profile_unknown_returns_404(async_client: AsyncClient):
    token = await _register(async_client, "nf@p.com")
    resp = await async_client.get(
        "/api/v1/users/nobody-here", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


# `u`, `space`, `join` reach get_public_profile and hit the reserved guard -> 404.
# (`me` is served by the static `/users/me` route — the caller's own profile.)
@pytest.mark.parametrize("handle", ["u", "space", "join"])
async def test_public_profile_reserved_handles_404(async_client: AsyncClient, handle):
    token = await _register(async_client, f"res-{handle}@p.com")
    resp = await async_client.get(
        f"/api/v1/users/{handle}", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.parametrize("handle", ["me", "u", "space", "join"])
async def test_reserved_handles_cannot_be_registered(async_client: AsyncClient, handle):
    # The real guarantee (DoD): these four are in RESERVED_USERNAMES, so nobody
    # can register them as a handle and thereby own /u/<handle>.
    resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"reg-{handle}@p.com", "password": "secretpw", "username": handle},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


async def test_public_profile_requires_auth(async_client: AsyncClient):
    await _register(async_client, "noauth-target@p.com", username="target")
    resp = await async_client.get("/api/v1/users/target")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED
