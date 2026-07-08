from unittest.mock import AsyncMock, Mock

import pytest
from app.schemas.user import UserCreate
from app.services.auth import AuthService
from fastapi import HTTPException, status

pytestmark = pytest.mark.asyncio


@pytest.fixture()
def mock_user_service(user_factory):
    service = Mock()
    service.get_by_email = AsyncMock(return_value=None)
    service.create_user = AsyncMock()
    return service


async def test_register_user_success(mock_user_service, monkeypatch):
    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    monkeypatch.setattr("app.services.auth.get_password_hash", lambda _: "hashed")

    payload = UserCreate(email="new@example.com", password="secretpw")
    mock_user_service.create_user.return_value = Mock(email=payload.email)

    result = await AuthService.register_user(auth_service, payload)

    assert result.email == payload.email
    mock_user_service.create_user.assert_awaited_once()


async def test_register_user_existing_email(mock_user_service, user_factory):
    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    mock_user_service.get_by_email.return_value = user_factory()

    payload = UserCreate(email="demo@example.com", password="secretpw")

    with pytest.raises(HTTPException) as exc:
        await AuthService.register_user(auth_service, payload)

    assert exc.value.status_code == status.HTTP_409_CONFLICT


async def test_register_user_race_maps_to_conflict(mock_user_service, monkeypatch):
    """A unique-constraint IntegrityError at commit time becomes a 409."""
    from sqlalchemy.exc import IntegrityError

    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    mock_user_service.get_by_email.return_value = None
    mock_user_service.create_user.side_effect = IntegrityError(
        "INSERT", params=None, orig=Exception("duplicate key")
    )
    monkeypatch.setattr("app.services.auth.get_password_hash", lambda _: "hashed")

    payload = UserCreate(email="racer@example.com", password="secretpw")

    with pytest.raises(HTTPException) as exc:
        await AuthService.register_user(auth_service, payload)

    assert exc.value.status_code == status.HTTP_409_CONFLICT


async def test_authenticate_user_success(mock_user_service, user_factory, monkeypatch):
    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    mock_user_service.get_by_email.return_value = user_factory(hashed_password="hash")
    monkeypatch.setattr("app.services.auth.verify_password", lambda raw, hashed: True)

    user = await AuthService.authenticate_user(
        auth_service, "demo@example.com", "secret"
    )

    assert user.email == "demo@example.com"


async def test_authenticate_user_invalid_credentials(
    mock_user_service, user_factory, monkeypatch
):
    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    mock_user_service.get_by_email.return_value = user_factory(hashed_password="hash")
    monkeypatch.setattr("app.services.auth.verify_password", lambda raw, hashed: False)

    with pytest.raises(HTTPException) as exc:
        await AuthService.authenticate_user(auth_service, "demo@example.com", "bad")

    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED


async def test_authenticate_user_missing(mock_user_service):
    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    mock_user_service.get_by_email.return_value = None

    with pytest.raises(HTTPException) as exc:
        await AuthService.authenticate_user(
            auth_service, "missing@example.com", "secret"
        )

    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED


async def test_authenticate_user_null_hash_rejected(
    mock_user_service, user_factory, monkeypatch
):
    """A Google-only account (hashed_password=None) can't password-login.

    The guard must short-circuit to a 401 WITHOUT calling ``verify_password``
    (which would crash on a None hash).
    """
    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    google_only = user_factory(hashed_password=None)
    mock_user_service.get_by_email.return_value = google_only

    def _boom(_raw, _hashed):
        raise AssertionError("verify_password must not be called for a null hash")

    monkeypatch.setattr("app.services.auth.verify_password", _boom)

    with pytest.raises(HTTPException) as exc:
        await AuthService.authenticate_user(
            auth_service, "googleonly@example.com", "whatever"
        )

    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED


async def test_generate_token(monkeypatch):
    monkeypatch.setattr(
        "app.services.auth.create_access_token", lambda user_id, expires: "token"
    )

    token = AuthService.generate_token(1)

    assert token.access_token == "token"
    assert token.token_type == "bearer"


def _patch_admin_emails(monkeypatch, emails):
    from types import SimpleNamespace

    monkeypatch.setattr(
        "app.services.auth.get_settings",
        lambda: SimpleNamespace(admin_emails=tuple(e.lower() for e in emails)),
    )


async def test_register_sets_is_admin_for_admin_email(mock_user_service, monkeypatch):
    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    monkeypatch.setattr("app.services.auth.get_password_hash", lambda _: "hashed")
    _patch_admin_emails(monkeypatch, ["boss@example.com"])
    mock_user_service.create_user.return_value = Mock(email="boss@example.com")

    payload = UserCreate(email="boss@example.com", password="secretpw")
    await AuthService.register_user(auth_service, payload)

    # create_user must be told this user is an admin.
    _, kwargs = mock_user_service.create_user.call_args
    assert kwargs["is_admin"] is True


async def test_register_non_admin_email_not_admin(mock_user_service, monkeypatch):
    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    monkeypatch.setattr("app.services.auth.get_password_hash", lambda _: "hashed")
    _patch_admin_emails(monkeypatch, ["boss@example.com"])
    mock_user_service.create_user.return_value = Mock(email="rando@example.com")

    payload = UserCreate(email="rando@example.com", password="secretpw")
    await AuthService.register_user(auth_service, payload)

    _, kwargs = mock_user_service.create_user.call_args
    assert kwargs["is_admin"] is False


async def test_login_promotes_preexisting_admin(
    mock_user_service, user_factory, monkeypatch
):
    from unittest.mock import AsyncMock as _AsyncMock

    session = Mock()
    session.add = Mock()
    session.commit = _AsyncMock()
    session.refresh = _AsyncMock()

    auth_service = AuthService.__new__(AuthService)
    auth_service.user_service = mock_user_service
    auth_service.session = session

    existing = user_factory(email="boss@example.com", hashed_password="hash")
    existing.is_admin = False
    mock_user_service.get_by_email.return_value = existing
    monkeypatch.setattr("app.services.auth.verify_password", lambda raw, hashed: True)
    _patch_admin_emails(monkeypatch, ["boss@example.com"])

    user = await AuthService.authenticate_user(
        auth_service, "boss@example.com", "secretpw"
    )

    assert user.is_admin is True
    session.commit.assert_awaited_once()
