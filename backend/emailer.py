"""Email delivery using Brevo API and SMTP fallback."""

from __future__ import annotations

import logging
import httpx
import smtplib

from email.message import EmailMessage
from urllib.parse import quote

from backend.config import settings


logger = logging.getLogger(__name__)

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


# ==========================================================
# Email Configuration
# ==========================================================

def brevo_configured() -> bool:
    return bool(
        settings.BREVO_API_KEY.strip()
        and settings.BREVO_SENDER_EMAIL.strip()
    )


def smtp_configured() -> bool:
    # Preserve compatibility with existing authentication routes.
    return brevo_configured() or bool(settings.SMTP_HOST.strip())


# ==========================================================
# Verification and Password Reset URLs
# ==========================================================

def build_action_url(path: str, token: str) -> str:
    base = settings.APP_BASE_URL.rstrip("/")
    return f"{base}{path}?token={quote(token)}"


# ==========================================================
# Brevo Email API
# ==========================================================

def send_brevo_email(
    to_address: str,
    subject: str,
    body: str
) -> dict:

    try:

        response = httpx.post(
            BREVO_API_URL,

            headers={
                "api-key": settings.BREVO_API_KEY,
                "accept": "application/json",
                "content-type": "application/json"
            },

            json={
                "sender": {
                    "name": settings.BREVO_SENDER_NAME,
                    "email": settings.BREVO_SENDER_EMAIL
                },
                "to": [
                    {"email": to_address}
                ],
                "subject": subject,
                "textContent": body
            },

            timeout=15.0
        )

        response.raise_for_status()

        return {
            "status": "sent",
            "message": "Email accepted for delivery."
        }

    except httpx.HTTPStatusError as exc:

        logger.error(
            "Brevo API error: HTTP %s",
            exc.response.status_code
        )

    except Exception as exc:

        logger.error(
            "Brevo delivery failed (%s)",
            type(exc).__name__
        )

    return {
        "status": "failed",
        "message": (
            "Email delivery failed. "
            "Contact the college administrator."
        )
    }


# ==========================================================
# Main Email Delivery Function
# ==========================================================

def send_email(
    to_address: str,
    subject: str,
    body: str
) -> dict:

    # Use Brevo as the primary email provider.
    if brevo_configured():

        return send_brevo_email(
            to_address,
            subject,
            body
        )

    # Use SMTP when Brevo is not configured.
    if not settings.SMTP_HOST.strip():

        return {
            "status": "not_configured",
            "message": (
                "Email delivery is not configured on this server. "
                "An administrator must complete this step manually."
            )
        }

    try:

        message = EmailMessage()

        message["From"] = settings.SMTP_FROM
        message["To"] = to_address
        message["Subject"] = subject

        message.set_content(body)

        if settings.SMTP_SSL:

            client = smtplib.SMTP_SSL(
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                timeout=settings.SMTP_TIMEOUT_SECONDS
            )

        else:

            client = smtplib.SMTP(
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                timeout=settings.SMTP_TIMEOUT_SECONDS
            )

        with client:

            if not settings.SMTP_SSL and settings.SMTP_STARTTLS:
                client.starttls()

            if settings.SMTP_USERNAME:

                client.login(
                    settings.SMTP_USERNAME,
                    settings.SMTP_PASSWORD
                )

            client.send_message(message)

        return {
            "status": "sent",
            "message": "Email sent."
        }

    except Exception as exc:

        logger.error(
            "SMTP delivery failed (%s)",
            type(exc).__name__
        )

        return {
            "status": "failed",
            "message": (
                "The mail server could not be reached. "
                "Contact the college administrator."
            )
        }


# ==========================================================
# Registration Verification Email
# ==========================================================

def verification_email(token: str) -> tuple[str, str]:

    url = build_action_url("/verify-email", token)

    subject = "StudentHub — verify your email address"

    body = (
        "Hello,\n\n"
        "A StudentHub account was registered with this email address.\n"
        f"Verify it within {settings.EMAIL_VERIFY_TOKEN_MINUTES // 60} "
        f"hours by opening:\n\n{url}\n\n"
        "If you did not register, you can ignore this message.\n\n"
        "StudentHub, Fergusson College (Autonomous), Pune"
    )

    return subject, body


# ==========================================================
# Password Recovery Email
# ==========================================================

def password_reset_email(token: str) -> tuple[str, str]:

    url = build_action_url("/reset-password", token)

    subject = "StudentHub — reset your password"

    body = (
        "Hello,\n\n"
        "A password reset was requested for your StudentHub account.\n"
        f"This single-use link expires in "
        f"{settings.PASSWORD_RESET_TOKEN_MINUTES} minutes:\n\n"
        f"{url}\n\n"
        "If you did not request a reset, no action is required.\n\n"
        "StudentHub, Fergusson College (Autonomous), Pune"
    )

    return subject, body
