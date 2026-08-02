"""Integration tests for Google sign-in (``POST /api/v1/auth/google``).

These run against the real test database. The Google ID-token verification
(``google.oauth2.id_token.verify_oauth2_token``) is patched so the tests need no
real Google credentials or network — we inject a fake verified ``idinfo`` and
assert our account-resolution / token behaviour (DECISIONS D3, CONTRACTS C2).
"""

from types import SimpleNamespace

import pytest
from app.api.v1.routers import auth as auth_router
from fastapi import status
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


def _configure_client_id(monkeypatch, client_id: str = "test-google-client-id"):
    """Force ``settings.google_client_id`` seen by the router (frozen settings)."""
    monkeypatch.setattr(
        auth_router,
        "get_settings",
        lambda: SimpleNamespace(google_client_id=client_id),
    )


def _patch_verifier(monkeypatch, idinfo, calls: list | None = None):
    """Patch the Google verifier to return ``idinfo`` (or raise if it's an Exception).

    Accepts ``**kwargs`` so the stub keeps matching the real signature as the
    router passes more options (e.g. ``clock_skew_in_seconds``). Pass ``calls``
    to capture each invocation's kwargs for assertions.
    """

    def _fake(credential, request, client_id, **kwargs):  # noqa: ANN001 - test stub
        if calls is not None:
            calls.append(kwargs)
        if isinstance(idinfo, Exception):
            raise idinfo
        return idinfo

    monkeypatch.setattr(auth_router.id_token, "verify_oauth2_token", _fake)


async def _me(client: AsyncClient, token: str) -> dict:
    resp = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    return resp.json()


async def test_google_creates_new_user(async_client: AsyncClient, monkeypatch):
    _configure_client_id(monkeypatch)
    _patch_verifier(
        monkeypatch,
        {
            "sub": "google-sub-1001",
            "email": "newgoogle@example.com",
            "email_verified": True,
            "name": "New Google User",
            "picture": "https://pics.example.com/ng.png",
        },
    )

    resp = await async_client.post(
        "/api/v1/auth/google", json={"credential": "fake-jwt"}
    )

    assert resp.status_code == status.HTTP_200_OK, resp.text
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]

    # The new account carries Google's profile fields.
    me = await _me(async_client, body["access_token"])
    assert me["email"] == "newgoogle@example.com"
    assert me["full_name"] == "New Google User"
    assert me["avatar_url"] == "https://pics.example.com/ng.png"


async def test_google_links_existing_email_account(
    async_client: AsyncClient, monkeypatch
):
    # A password account exists first (no avatar, no google_id).
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "linkme@example.com", "password": "secretpw"},
    )
    assert reg.status_code == status.HTTP_201_CREATED, reg.text

    _configure_client_id(monkeypatch)
    _patch_verifier(
        monkeypatch,
        {
            "sub": "google-sub-2002",
            "email": "linkme@example.com",
            "email_verified": True,
            "name": "Linked Name",
            "picture": "https://pics.example.com/linked.png",
        },
    )

    resp = await async_client.post(
        "/api/v1/auth/google", json={"credential": "fake-jwt"}
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text

    # The existing account was linked: avatar/full_name filled from Google.
    me = await _me(async_client, resp.json()["access_token"])
    assert me["email"] == "linkme@example.com"
    assert me["avatar_url"] == "https://pics.example.com/linked.png"
    assert me["full_name"] == "Linked Name"

    # And the original password still logs in (link didn't clobber the hash).
    login = await async_client.post(
        "/api/v1/auth/token",
        data={"username": "linkme@example.com", "password": "secretpw"},
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert login.status_code == status.HTTP_200_OK, login.text


async def test_google_existing_google_id_logs_in_same_user(
    async_client: AsyncClient, monkeypatch
):
    _configure_client_id(monkeypatch)
    idinfo = {
        "sub": "google-sub-3003",
        "email": "repeat@example.com",
        "email_verified": True,
        "name": "Repeat User",
        "picture": "https://pics.example.com/r.png",
    }
    _patch_verifier(monkeypatch, idinfo)

    first = await async_client.post(
        "/api/v1/auth/google", json={"credential": "fake-jwt"}
    )
    assert first.status_code == status.HTTP_200_OK, first.text
    id_first = (await _me(async_client, first.json()["access_token"]))["id"]

    # Sign in again with the SAME google sub -> same user, no duplicate.
    second = await async_client.post(
        "/api/v1/auth/google", json={"credential": "fake-jwt-2"}
    )
    assert second.status_code == status.HTTP_200_OK, second.text
    id_second = (await _me(async_client, second.json()["access_token"]))["id"]

    assert id_first == id_second


async def test_google_rejects_unverified_email(
    async_client: AsyncClient, monkeypatch
):
    _configure_client_id(monkeypatch)
    _patch_verifier(
        monkeypatch,
        {
            "sub": "google-sub-4004",
            "email": "unverified@example.com",
            "email_verified": False,
            "name": "Unverified",
        },
    )

    resp = await async_client.post(
        "/api/v1/auth/google", json={"credential": "fake-jwt"}
    )
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED
    assert resp.json()["detail"] == "Invalid Google credential"


async def test_google_invalid_credential_returns_401(
    async_client: AsyncClient, monkeypatch
):
    _configure_client_id(monkeypatch)
    # verify_oauth2_token raises ValueError on a bad token.
    _patch_verifier(monkeypatch, ValueError("Token has wrong audience"))

    resp = await async_client.post(
        "/api/v1/auth/google", json={"credential": "bogus"}
    )
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED
    assert resp.json()["detail"] == "Invalid Google credential"


async def test_google_not_configured_returns_503(
    async_client: AsyncClient, monkeypatch
):
    # Empty client id => Google sign-in disabled.
    _configure_client_id(monkeypatch, client_id="")
    # Even if a verifier were present it must never be reached.
    _patch_verifier(monkeypatch, {"sub": "x", "email": "x@x.io", "email_verified": True})

    resp = await async_client.post(
        "/api/v1/auth/google", json={"credential": "whatever"}
    )
    assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert resp.json()["detail"] == "Google sign-in is not configured"


async def test_google_verification_allows_clock_skew(
    async_client: AsyncClient, monkeypatch
):
    """A sub-second clock difference must not reject a valid credential.

    google-auth defaults ``clock_skew_in_seconds`` to 0, so a token whose ``iat``
    is one second ahead of our clock fails with "Token used too early" — routine
    when the host drifts, and near-guaranteed inside a container whose clock lags.
    Regression test: the router must pass a non-zero tolerance.
    """
    _configure_client_id(monkeypatch)
    calls: list[dict] = []
    _patch_verifier(
        monkeypatch,
        {
            "sub": "google-sub-5005",
            "email": "skew@example.com",
            "email_verified": True,
            "name": "Skew User",
        },
        calls=calls,
    )

    resp = await async_client.post(
        "/api/v1/auth/google", json={"credential": "fake-jwt"}
    )

    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert len(calls) == 1
    assert calls[0]["clock_skew_in_seconds"] >= 5, (
        "the router must allow a few seconds of clock skew, got "
        f"{calls[0].get('clock_skew_in_seconds')!r}"
    )


async def test_google_requires_credential(async_client: AsyncClient, monkeypatch):
    _configure_client_id(monkeypatch)
    # Empty credential fails the schema (min_length=1) -> 422, before any verify.
    resp = await async_client.post("/api/v1/auth/google", json={"credential": ""})
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
