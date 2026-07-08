"""Integration tests for the users router (``/api/v1/users``).

These run against the real test database: a user is registered through the auth
flow to obtain a JWT, then the authenticated profile / key-management / listing
endpoints are exercised end-to-end.
"""

import pytest
from app.models.user import User
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import update

pytestmark = pytest.mark.asyncio


async def _register_and_token(client: AsyncClient, email: str, password: str) -> str:
    """Register a user and return a bearer token for them."""
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Test User"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _promote_to_admin(session, email: str) -> None:
    """Flag an existing user as admin directly in the DB (settings are frozen)."""
    await session.execute(
        update(User).where(User.email == email).values(is_admin=True)
    )
    await session.commit()


async def test_get_me_returns_profile(async_client: AsyncClient):
    token = await _register_and_token(async_client, "me@example.com", "secretpw")

    resp = await async_client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {token}"}
    )

    assert resp.status_code == status.HTTP_200_OK
    body = resp.json()
    assert body["email"] == "me@example.com"
    assert body["full_name"] == "Test User"
    assert body["has_gemini_key"] is False
    assert body["is_admin"] is False


async def test_get_me_requires_auth(async_client: AsyncClient):
    resp = await async_client.get("/api/v1/users/me")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_set_and_delete_gemini_key(async_client: AsyncClient, monkeypatch):
    # The endpoint validates the key against Gemini before storing; stub that out
    # so this test exercises storage/retrieval without a real network call.
    from app.api.v1.routers import user as user_router

    monkeypatch.setattr(
        user_router, "_validate_gemini_key_sync", lambda api_key: None
    )

    token = await _register_and_token(async_client, "key@example.com", "secretpw")
    headers = {"Authorization": f"Bearer {token}"}

    set_resp = await async_client.put(
        "/api/v1/users/me/gemini-key",
        json={"api_key": "sk-test-abc123"},
        headers=headers,
    )
    assert set_resp.status_code == status.HTTP_200_OK
    assert set_resp.json()["has_gemini_key"] is True

    # The profile now reflects the stored key.
    me_resp = await async_client.get("/api/v1/users/me", headers=headers)
    assert me_resp.json()["has_gemini_key"] is True

    del_resp = await async_client.delete("/api/v1/users/me/gemini-key", headers=headers)
    assert del_resp.status_code == status.HTTP_204_NO_CONTENT

    me_resp2 = await async_client.get("/api/v1/users/me", headers=headers)
    assert me_resp2.json()["has_gemini_key"] is False


async def test_set_gemini_key_rejects_invalid_key(
    async_client: AsyncClient, monkeypatch
):
    # Simulate the Gemini validation call failing (bad/unreachable key): the
    # endpoint must return 422 and NOT store anything.
    from app.api.v1.routers import user as user_router

    def _boom(api_key):
        raise RuntimeError("invalid api key")

    monkeypatch.setattr(user_router, "_validate_gemini_key_sync", _boom)

    token = await _register_and_token(async_client, "badkey@example.com", "secretpw")
    headers = {"Authorization": f"Bearer {token}"}

    resp = await async_client.put(
        "/api/v1/users/me/gemini-key",
        json={"api_key": "totally-invalid"},
        headers=headers,
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    # Nothing was persisted.
    me_resp = await async_client.get("/api/v1/users/me", headers=headers)
    assert me_resp.json()["has_gemini_key"] is False


async def test_reveal_gemini_key_roundtrips_plaintext(async_client: AsyncClient):
    """GET /users/me/gemini-key returns the decrypted key its owner stored."""
    token = await _register_and_token(async_client, "reveal@example.com", "secretpw")
    headers = {"Authorization": f"Bearer {token}"}

    # No key set yet -> null.
    empty = await async_client.get("/api/v1/users/me/gemini-key", headers=headers)
    assert empty.status_code == status.HTTP_200_OK
    assert empty.json() == {"api_key": None}

    # Store a key (validation stubbed suite-wide), then reveal it verbatim.
    set_resp = await async_client.put(
        "/api/v1/users/me/gemini-key",
        json={"api_key": "sk-reveal-xyz-123"},
        headers=headers,
    )
    assert set_resp.status_code == status.HTTP_200_OK

    reveal = await async_client.get("/api/v1/users/me/gemini-key", headers=headers)
    assert reveal.status_code == status.HTTP_200_OK
    assert reveal.json() == {"api_key": "sk-reveal-xyz-123"}


async def test_reveal_gemini_key_requires_auth(async_client: AsyncClient):
    resp = await async_client.get("/api/v1/users/me/gemini-key")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_list_users_requires_auth(async_client: AsyncClient):
    resp = await async_client.get("/api/v1/users/")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_list_users_forbidden_for_non_admin(async_client: AsyncClient):
    token = await _register_and_token(async_client, "plebe@example.com", "secretpw")

    resp = await async_client.get(
        "/api/v1/users/", headers={"Authorization": f"Bearer {token}"}
    )

    assert resp.status_code == status.HTTP_403_FORBIDDEN


async def test_list_users_returns_registered_users_for_admin(
    async_client: AsyncClient, db_session
):
    token = await _register_and_token(async_client, "lister@example.com", "secretpw")
    await _register_and_token(async_client, "other@example.com", "secretpw")
    await _promote_to_admin(db_session, "lister@example.com")

    resp = await async_client.get(
        "/api/v1/users/", headers={"Authorization": f"Bearer {token}"}
    )

    assert resp.status_code == status.HTTP_200_OK
    emails = {u["email"] for u in resp.json()}
    assert {"lister@example.com", "other@example.com"} <= emails
