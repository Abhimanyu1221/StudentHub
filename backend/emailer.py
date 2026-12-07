"""Minimal SMTP delivery for verification and password-recovery links.

The application never pretends an email was sent: callers receive an explicit
"not_configured" / "failed" status and surface it to the user. No message body
or credential is written to application logs.
"""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from urllib.parse import quote

from backend.config import settings

logger = logging.getLogger(__name__)


def smtp_configured() -> bool:
    return bool(settings.SMTP_HOST.strip())


def build_action_url(path: str, token: str) -> str:
    base = settings.APP_BASE_URL.rstrip("/")
    return f"{base}{path}?token={quote(token)}"


def send_email(to_address: str, subject: str, body: str) -> dict:
    """Send one plain-text email. Returns a status dictionary, never raises."""
    if not smtp_configured():
        return {
            "status": "not_configured",
            "message": "SMTP is not configured on this server. An administrator must complete this step manually.",
        }

    message = EmailMessage()
    message["From"] = settings.SMTP_FROM
    message["To"] = to_address
    message["Subject"] = subject
    message.set_content(body)

    try:
        if settings.SMTP_SSL:
            client = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.SMTP_TIMEOUT_SECONDS)
        else:
            client = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.SMTP_TIMEOUT_SECONDS)
            if settings.SMTP_STARTTLS:
                client.starttls()
        with client:
            if settings.SMTP_USERNAME:
                client.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            client.send_message(message)
        return {"status": "sent", "message": "Email sent."}
    except Exception as exc:  # noqa: BLE001 - never leak SMTP credentials
        logger.error("SMTP delivery failed (%s)", type(exc).__name__)
        return {
            "status": "failed",
            "message": "The mail server could not be reached. Contact the college administrator.",
        }


def verification_email(token: str) -> tuple[str, str]:
    url = build_action_url("/verify-email", token)
    subject = "StudentHub — verify your email address"
    body = (
        "Hello,\n\n"
        "A StudentHub account was registered with this email address.\n"
        f"Verify it within {settings.EMAIL_VERIFY_TOKEN_MINUTES // 60} hours by opening:\n\n{url}\n\n"
        "If you did not register, you can ignore this message.\n\n"
        "StudentHub, Fergusson College (Autonomous), Pune"
    )
    return subject, body


def password_reset_email(token: str) -> tuple[str, str]:
    url = build_action_url("/reset-password", token)
    subject = "StudentHub — reset your password"
    body = (
        "Hello,\n\n"
        "A password reset was requested for your StudentHub account.\n"
        f"This single-use link expires in {settings.PASSWORD_RESET_TOKEN_MINUTES} minutes:\n\n{url}\n\n"
        "If you did not request a reset, no action is required.\n\n"
        "StudentHub, Fergusson College (Autonomous), Pune"
    )
    return subject, body
