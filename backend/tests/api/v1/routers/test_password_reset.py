"""Integration tests for the forgot/reset-password flow (``/api/v1/auth``).

These run against the real test database. The email-send boundary is mocked so
no real mail is ever sent; the mock captures the reset URL (and therefore the
raw token) that the endpoint would have emailed, which the reset tests then use.

Covered:
- unknown email  -> 200, generic message, NO token stored (anti-enumeration)
- known email    -> 200, generic message, token HASH stored + email attempted
- valid token    -> 200, password actually changes (new works, old fails), cleared
- expired token  -> 400 (invalid or expired)
- invalid token  -> 400
- reused token   -> 400 (a successful reset consumes the token)
- weak password  -> 422 (same policy as registration)
"""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from app.models.user import User
from app.services.auth import hash_reset_token
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import select, update

pytestmark = pytest.mark.asyncio


@pytest.fixture()
def mock_send_email(monkeypatch):
    """Patch the email-send boundary used by the auth router.

    Returns an object whose ``.calls`` collects ``(to_email, reset_url)`` tuples,
    and which exposes helpers to pull the last emailed token. Guarantees no real
    email is sent.
    """
    from unittest.mock import AsyncMock

    from app.api.v1.routers import auth as auth_router

    mock = AsyncMock()
    monkeypatch.setattr(auth_router, "send_password_reset_email", mock)
    return mock


def _token_from_reset_url(reset_url: str) -> str:
    """Extract the ``token`` query parameter from a reset URL."""
    query = urlparse(reset_url).query
    return parse_qs(query)["token"][0]


async def _register(client: AsyncClient, email: str, password: str) -> None:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Reset User"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text


async def _login_status(client: AsyncClient, email: str, password: str) -> int:
    resp = await client.post(
        "/api/v1/auth/token",
        data={"username": email, "password": password},
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    return resp.status_code


async def _get_user(session, email: str) -> User:
    result = await session.execute(select(User).where(User.email == email))
    return result.scalar_one()


async def test_forgot_password_unknown_email_returns_200_and_stores_nothing(
    async_client: AsyncClient, db_session, mock_send_email
):
    resp = await async_client.post(
        "/api/v1/auth/forgot-password", json={"email": "nobody@example.com"}
    )

    assert resp.status_code == status.HTTP_200_OK
    # Generic, non-committal message (no enumeration).
    assert "message" in resp.json()
    # No user exists, so no email is attempted and nothing is stored.
    mock_send_email.assert_not_awaited()
    result = await db_session.execute(
        select(User).where(User.email == "nobody@example.com")
    )
    assert result.scalar_one_or_none() is None


async def test_forgot_password_known_email_stores_hash_and_sends(
    async_client: AsyncClient, db_session, mock_send_email
):
    await _register(async_client, "known@example.com", "secretpw")

    resp = await async_client.post(
        "/api/v1/auth/forgot-password", json={"email": "known@example.com"}
    )

    assert resp.status_code == status.HTTP_200_OK
    assert "message" in resp.json()

    # The email boundary was invoked with a reset link.
    mock_send_email.assert_awaited_once()
    (to_email, reset_url) = mock_send_email.await_args.args
    assert to_email == "known@example.com"
    assert reset_url.endswith(f"token={_token_from_reset_url(reset_url)}")
    assert "/reset-password?token=" in reset_url

    # Only the HASH of the emailed token is stored (never the raw token), plus a
    # future expiry.
    user = await _get_user(db_session, "known@example.com")
    raw_token = _token_from_reset_url(reset_url)
    assert user.reset_token_hash == hash_reset_token(raw_token)
    assert user.reset_token_hash != raw_token
    assert user.reset_token_expires_at is not None


async def test_forgot_password_same_generic_message_for_both(
    async_client: AsyncClient, mock_send_email
):
    """Known vs unknown email must yield an identical response (anti-enumeration)."""
    await _register(async_client, "real@example.com", "secretpw")

    known = await async_client.post(
        "/api/v1/auth/forgot-password", json={"email": "real@example.com"}
    )
    unknown = await async_client.post(
        "/api/v1/auth/forgot-password", json={"email": "ghost@example.com"}
    )

    assert known.status_code == unknown.status_code == status.HTTP_200_OK
    assert known.json() == unknown.json()


async def test_reset_password_valid_token_changes_password(
    async_client: AsyncClient, mock_send_email
):
    await _register(async_client, "reset@example.com", "oldsecret")

    # Kick off a reset and capture the emailed token.
    await async_client.post(
        "/api/v1/auth/forgot-password", json={"email": "reset@example.com"}
    )
    reset_url = mock_send_email.await_args.args[1]
    token = _token_from_reset_url(reset_url)

    resp = await async_client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "brandnewpw"},
    )
    assert resp.status_code == status.HTTP_200_OK

    # New password works; old one no longer does.
    assert (
        await _login_status(async_client, "reset@example.com", "brandnewpw")
        == status.HTTP_200_OK
    )
    assert (
        await _login_status(async_client, "reset@example.com", "oldsecret")
        == status.HTTP_401_UNAUTHORIZED
    )


async def test_reset_password_clears_token_fields(
    async_client: AsyncClient, db_session, mock_send_email
):
    await _register(async_client, "clear@example.com", "oldsecret")
    await async_client.post(
        "/api/v1/auth/forgot-password", json={"email": "clear@example.com"}
    )
    token = _token_from_reset_url(mock_send_email.await_args.args[1])

    resp = await async_client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "brandnewpw"},
    )
    assert resp.status_code == status.HTTP_200_OK

    user = await _get_user(db_session, "clear@example.com")
    assert user.reset_token_hash is None
    assert user.reset_token_expires_at is None


async def test_reset_password_reused_token_fails(
    async_client: AsyncClient, mock_send_email
):
    await _register(async_client, "reuse@example.com", "oldsecret")
    await async_client.post(
        "/api/v1/auth/forgot-password", json={"email": "reuse@example.com"}
    )
    token = _token_from_reset_url(mock_send_email.await_args.args[1])

    first = await async_client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "firstnewpw"},
    )
    assert first.status_code == status.HTTP_200_OK

    # The same token must not work a second time.
    second = await async_client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "secondnewpw"},
    )
    assert second.status_code == status.HTTP_400_BAD_REQUEST


async def test_reset_password_expired_token_fails(
    async_client: AsyncClient, db_session, mock_send_email
):
    await _register(async_client, "expired@example.com", "oldsecret")
    await async_client.post(
        "/api/v1/auth/forgot-password", json={"email": "expired@example.com"}
    )
    token = _token_from_reset_url(mock_send_email.await_args.args[1])

    # Force the token to have already expired.
    await db_session.execute(
        update(User)
        .where(User.email == "expired@example.com")
        .values(
            reset_token_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)
        )
    )
    await db_session.commit()

    resp = await async_client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "brandnewpw"},
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST

    # The old password still works (reset did not go through).
    assert (
        await _login_status(async_client, "expired@example.com", "oldsecret")
        == status.HTTP_200_OK
    )


async def test_reset_password_invalid_token_fails(async_client: AsyncClient):
    resp = await async_client.post(
        "/api/v1/auth/reset-password",
        json={"token": "not-a-real-token", "new_password": "brandnewpw"},
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


async def test_reset_password_weak_password_rejected(
    async_client: AsyncClient, mock_send_email
):
    await _register(async_client, "weak@example.com", "oldsecret")
    await async_client.post(
        "/api/v1/auth/forgot-password", json={"email": "weak@example.com"}
    )
    token = _token_from_reset_url(mock_send_email.await_args.args[1])

    resp = await async_client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "short7!"},
    )
    # Same 8..128 policy as registration -> schema validation 422.
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
