"""Unit tests for the password-reset email helper.

These never send real email: the SMTP path is exercised with ``smtplib.SMTP``
fully mocked, and the dev-fallback path asserts the reset URL is logged when SMTP
is not configured.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from app.services import email as email_service

pytestmark = pytest.mark.asyncio

RESET_URL = "http://localhost:5173/reset-password?token=abc123"


def _settings(**overrides):
    base = {
        "smtp_host": None,
        "smtp_port": None,
        "smtp_user": None,
        "smtp_password": None,
        "email_from": None,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


async def test_dev_fallback_logs_url_when_smtp_not_configured(monkeypatch, caplog):
    monkeypatch.setattr(email_service, "get_settings", lambda: _settings())
    # Guard: smtplib must never be touched on the dev path.
    boom = MagicMock(side_effect=AssertionError("SMTP should not be used"))
    monkeypatch.setattr(email_service.smtplib, "SMTP", boom)

    with caplog.at_level("WARNING"):
        await email_service.send_password_reset_email("dev@example.com", RESET_URL)

    assert RESET_URL in caplog.text
    boom.assert_not_called()


async def test_sends_via_smtp_when_configured(monkeypatch):
    monkeypatch.setattr(
        email_service,
        "get_settings",
        lambda: _settings(
            smtp_host="smtp.example.com",
            smtp_port=587,
            smtp_user="mailer",
            smtp_password="pw",
            email_from="noreply@example.com",
        ),
    )

    smtp_instance = MagicMock()
    smtp_instance.has_extn.return_value = True
    smtp_cm = MagicMock()
    smtp_cm.__enter__.return_value = smtp_instance
    smtp_factory = MagicMock(return_value=smtp_cm)
    monkeypatch.setattr(email_service.smtplib, "SMTP", smtp_factory)

    await email_service.send_password_reset_email("user@example.com", RESET_URL)

    smtp_factory.assert_called_once_with("smtp.example.com", 587)
    smtp_instance.starttls.assert_called_once()
    smtp_instance.login.assert_called_once_with("mailer", "pw")
    smtp_instance.send_message.assert_called_once()
    sent_message = smtp_instance.send_message.call_args.args[0]
    assert sent_message["To"] == "user@example.com"
    assert RESET_URL in sent_message.get_content()


async def test_smtp_failure_is_swallowed(monkeypatch):
    """A delivery error must not propagate (endpoint stays generic-200)."""
    monkeypatch.setattr(
        email_service,
        "get_settings",
        lambda: _settings(
            smtp_host="smtp.example.com",
            email_from="noreply@example.com",
        ),
    )
    monkeypatch.setattr(
        email_service.smtplib,
        "SMTP",
        MagicMock(side_effect=OSError("connection refused")),
    )

    # Should not raise.
    await email_service.send_password_reset_email("user@example.com", RESET_URL)
