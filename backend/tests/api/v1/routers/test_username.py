"""Integration tests for user handles (usernames).

Covers registration with a username, uniqueness (409) and format/reserved (422)
at the register boundary, the ``PUT /users/me/username`` set + conflict flow, and
the ``GET /users/username-available`` live check. Runs against the real test DB.
"""

import pytest
from fastapi import status
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def _register(
    client: AsyncClient,
    email: str,
    *,
    username: str | None = None,
    password: str = "secretpw",
) -> str:
    """Register a user (optionally with a username); return their bearer token."""
    body: dict = {"email": email, "password": password, "full_name": "T"}
    if username is not None:
        body["username"] = username
    resp = await client.post("/api/v1/auth/register", json=body)
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# --------------------------------------------------------------------------- #
# Registration with a username
# --------------------------------------------------------------------------- #


async def test_register_with_username_sets_it_on_profile(async_client: AsyncClient):
    token = await _register(async_client, "ada@handles.com", username="ada")
    me = await async_client.get("/api/v1/users/me", headers=_auth(token))
    assert me.status_code == status.HTTP_200_OK
    assert me.json()["username"] == "ada"


async def test_register_without_username_leaves_it_null(async_client: AsyncClient):
    token = await _register(async_client, "nohandle@handles.com")
    me = await async_client.get("/api/v1/users/me", headers=_auth(token))
    assert me.json()["username"] is None


async def test_register_normalizes_username(async_client: AsyncClient):
    token = await _register(async_client, "grace@handles.com", username="  Grace-H  ")
    me = await async_client.get("/api/v1/users/me", headers=_auth(token))
    assert me.json()["username"] == "grace-h"


async def test_register_duplicate_username_returns_409(async_client: AsyncClient):
    await _register(async_client, "first@handles.com", username="dupe")
    resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "second@handles.com", "password": "secretpw", "username": "dupe"},
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
    assert resp.json()["detail"] == "That username is taken"


async def test_register_duplicate_username_is_case_insensitive(async_client: AsyncClient):
    await _register(async_client, "lower@handles.com", username="taken")
    resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "upper@handles.com", "password": "secretpw", "username": "TAKEN"},
    )
    assert resp.status_code == status.HTTP_409_CONFLICT


@pytest.mark.parametrize("bad", ["a", "Bad Name", "under_score", "-lead", "trail-"])
async def test_register_bad_username_returns_422(async_client: AsyncClient, bad):
    resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"bad-{abs(hash(bad))}@handles.com", "password": "secretpw", "username": bad},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


@pytest.mark.parametrize("reserved", ["admin", "chat", "study", "me", "new"])
async def test_register_reserved_username_returns_422(async_client: AsyncClient, reserved):
    resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"res-{reserved}@handles.com", "password": "secretpw", "username": reserved},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# --------------------------------------------------------------------------- #
# PUT /users/me/username
# --------------------------------------------------------------------------- #


async def test_set_username_updates_profile(async_client: AsyncClient):
    token = await _register(async_client, "setter@handles.com")
    resp = await async_client.put(
        "/api/v1/users/me/username",
        json={"username": "setter-one"},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert resp.json()["username"] == "setter-one"

    me = await async_client.get("/api/v1/users/me", headers=_auth(token))
    assert me.json()["username"] == "setter-one"


async def test_set_username_conflict_returns_409(async_client: AsyncClient):
    await _register(async_client, "owner-of-handle@handles.com", username="wanted")
    other = await _register(async_client, "wants-handle@handles.com")
    resp = await async_client.put(
        "/api/v1/users/me/username",
        json={"username": "wanted"},
        headers=_auth(other),
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
    assert resp.json()["detail"] == "That username is taken"


async def test_set_username_idempotent_for_self(async_client: AsyncClient):
    token = await _register(async_client, "self@handles.com", username="myself")
    # Re-saving the SAME handle must not 409 (excludes the caller's own row).
    resp = await async_client.put(
        "/api/v1/users/me/username",
        json={"username": "myself"},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["username"] == "myself"


@pytest.mark.parametrize("bad", ["x", "Has Space", "bad_underscore", "admin", "chat"])
async def test_set_username_bad_or_reserved_returns_422(async_client: AsyncClient, bad):
    token = await _register(async_client, f"putbad-{abs(hash(bad))}@handles.com")
    resp = await async_client.put(
        "/api/v1/users/me/username",
        json={"username": bad},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


async def test_set_username_requires_auth(async_client: AsyncClient):
    resp = await async_client.put(
        "/api/v1/users/me/username", json={"username": "nope"}
    )
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


# --------------------------------------------------------------------------- #
# GET /users/username-available
# --------------------------------------------------------------------------- #


async def test_username_available_reports_free_and_taken(async_client: AsyncClient):
    token = await _register(async_client, "checker@handles.com", username="checker")

    free = await async_client.get(
        "/api/v1/users/username-available", params={"u": "totally-free"}, headers=_auth(token)
    )
    assert free.json() == {"available": True, "valid": True}

    # Another user's handle is taken.
    await _register(async_client, "held@handles.com", username="held-name")
    taken = await async_client.get(
        "/api/v1/users/username-available", params={"u": "held-name"}, headers=_auth(token)
    )
    assert taken.json() == {"available": False, "valid": True}

    # The caller's OWN handle reads as available to them.
    mine = await async_client.get(
        "/api/v1/users/username-available", params={"u": "checker"}, headers=_auth(token)
    )
    assert mine.json() == {"available": True, "valid": True}

    # A malformed candidate is invalid (and not available).
    bad = await async_client.get(
        "/api/v1/users/username-available", params={"u": "Bad Name!"}, headers=_auth(token)
    )
    assert bad.json() == {"available": False, "valid": False}
