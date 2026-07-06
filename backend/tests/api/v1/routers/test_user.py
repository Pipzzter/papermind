"""Integration tests for the users router (``/api/v1/users``).

These run against the real test database: a user is registered through the auth
flow to obtain a JWT, then the authenticated profile / key-management / listing
endpoints are exercised end-to-end.
"""

import pytest
from fastapi import status
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def _register_and_token(client: AsyncClient, email: str, password: str) -> str:
    """Register a user and return a bearer token for them."""
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Test User"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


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


async def test_get_me_requires_auth(async_client: AsyncClient):
    resp = await async_client.get("/api/v1/users/me")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_set_and_delete_gemini_key(async_client: AsyncClient):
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


async def test_list_users_requires_auth(async_client: AsyncClient):
    resp = await async_client.get("/api/v1/users/")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_list_users_returns_registered_users(async_client: AsyncClient):
    token = await _register_and_token(async_client, "lister@example.com", "secretpw")
    await _register_and_token(async_client, "other@example.com", "secretpw")

    resp = await async_client.get(
        "/api/v1/users/", headers={"Authorization": f"Bearer {token}"}
    )

    assert resp.status_code == status.HTTP_200_OK
    emails = {u["email"] for u in resp.json()}
    assert {"lister@example.com", "other@example.com"} <= emails
