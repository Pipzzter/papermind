"""Outbound email helpers.

Currently only the password-reset email is wired up. SMTP is fully optional: if
``SMTP_HOST`` (and the related settings) are configured we send a real email via
``smtplib`` (run in a worker thread so we never block the event loop); otherwise
we fall back to LOGGING the reset URL with a loud warning so the reset flow works
end-to-end in development without a real mail server.
"""

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _smtp_configured() -> bool:
    """True when enough SMTP settings are present to attempt a real send."""
    settings = get_settings()
    return bool(settings.smtp_host and settings.email_from)


def _send_via_smtp(subject: str, to_email: str, body: str) -> None:
    """Blocking SMTP send. Runs inside ``asyncio.to_thread`` (see caller).

    Uses STARTTLS when the server offers it and authenticates when a username is
    configured. Kept intentionally small — this is a transactional reset email,
    not a full mailer.
    """
    settings = get_settings()
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.email_from
    message["To"] = to_email
    message.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port or 587) as server:
        server.ehlo()
        if server.has_extn("starttls"):
            server.starttls()
            server.ehlo()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password or "")
        server.send_message(message)


async def send_password_reset_email(to_email: str, reset_url: str) -> None:
    """Send (or dev-log) a password-reset email containing ``reset_url``.

    Never raises to the caller for a delivery problem: the forgot-password
    endpoint must always return a generic 200 (anti-enumeration), so a mail
    failure is logged rather than surfaced. When SMTP is not configured we log
    the reset URL as a loud warning so developers can complete the flow.
    """
    subject = "Reset your PaperMind password"
    body = (
        "We received a request to reset your PaperMind password.\n\n"
        f"Use the link below to choose a new password:\n{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email; your "
        "password will not change."
    )

    if not _smtp_configured():
        # Dev fallback: no SMTP wired up. Make the link findable in the logs.
        logger.warning(
            "SMTP is not configured; NOT sending a real email. "
            "Password-reset link for %s (dev fallback): %s",
            to_email,
            reset_url,
        )
        return

    try:
        await asyncio.to_thread(_send_via_smtp, subject, to_email, body)
        logger.info("Sent password-reset email to %s", to_email)
    except Exception:  # noqa: BLE001 - never leak delivery state to the caller
        logger.exception(
            "Failed to send password-reset email to %s; continuing so the "
            "endpoint still returns a generic response (anti-enumeration).",
            to_email,
        )
