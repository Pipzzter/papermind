"""Fernet encryption round-trips for stored secrets (app.core.security).

Covers both key sources:
- a dedicated ``ENCRYPTION_KEY`` (production shape), and
- the dev fallback where the key is derived from ``SECRET_KEY``.

Also verifies that decrypting with the wrong key returns ``None`` (graceful
degradation) rather than raising.
"""

from types import SimpleNamespace

import pytest
from app.core import security
from cryptography.fernet import Fernet


@pytest.fixture()
def reset_fernet_cache():
    """Ensure the lru_cached cipher is rebuilt for the test's settings, and
    restored afterwards so other tests keep the real settings/cipher."""
    original_settings = security.settings
    security._get_fernet.cache_clear()
    try:
        yield
    finally:
        security.settings = original_settings
        security._get_fernet.cache_clear()


def _use_settings(monkeypatch, *, encryption_key, secret_key="unit-secret"):
    monkeypatch.setattr(
        security,
        "settings",
        SimpleNamespace(encryption_key=encryption_key, secret_key=secret_key),
    )
    security._get_fernet.cache_clear()


def test_round_trip_with_encryption_key(monkeypatch, reset_fernet_cache):
    key = Fernet.generate_key().decode()
    _use_settings(monkeypatch, encryption_key=key)

    token = security.encrypt_secret("super-secret-value")
    assert token != "super-secret-value"
    assert security.decrypt_secret(token) == "super-secret-value"


def test_round_trip_with_fallback_derived_from_secret_key(
    monkeypatch, reset_fernet_cache
):
    # ENCRYPTION_KEY unset -> key derived from SECRET_KEY (dev fallback).
    _use_settings(monkeypatch, encryption_key=None, secret_key="fallback-secret")

    token = security.encrypt_secret("hello")
    assert security.decrypt_secret(token) == "hello"


def test_decrypt_with_wrong_key_returns_none(monkeypatch, reset_fernet_cache):
    key_a = Fernet.generate_key().decode()
    _use_settings(monkeypatch, encryption_key=key_a)
    token = security.encrypt_secret("secret")

    # Rotate to a different key; the old token must no longer decrypt, and we get
    # ``None`` instead of an exception.
    key_b = Fernet.generate_key().decode()
    _use_settings(monkeypatch, encryption_key=key_b)
    assert security.decrypt_secret(token) is None


def test_decrypt_garbage_returns_none(monkeypatch, reset_fernet_cache):
    _use_settings(monkeypatch, encryption_key=Fernet.generate_key().decode())
    assert security.decrypt_secret("this-is-not-a-fernet-token") is None


def test_invalid_encryption_key_raises_clear_error(monkeypatch, reset_fernet_cache):
    # A non-Fernet ENCRYPTION_KEY should fail loudly at cipher-build time.
    _use_settings(monkeypatch, encryption_key="too-short-not-base64")
    with pytest.raises(RuntimeError):
        security.encrypt_secret("x")
