from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from app.config import get_settings

logger = logging.getLogger(__name__)


def send_verification_email(to_email: str, verification_code: str) -> bool:
    """Send a verification code over SMTP when configured; otherwise return False to allow dev fallback."""
    settings = get_settings()
    smtp_host = settings.smtp_host.strip()
    if not smtp_host:
        logger.warning(
            "SMTP is not configured. Verification email was not sent. Set SMTP_HOST, SMTP_USERNAME, "
            "SMTP_PASSWORD, and SMTP_FROM_EMAIL in the environment/.env file."
        )
        return False

    msg = EmailMessage()
    msg["Subject"] = "SafeRoute verification code"
    msg["From"] = settings.smtp_from_email
    msg["To"] = to_email
    msg.set_content(
        "Your SafeRoute verification code is: "
        f"{verification_code}\n\n"
        "Use this code to complete your account setup."
    )

    try:
        with smtplib.SMTP(smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            server.send_message(msg)
        return True
    except Exception:
        logger.exception("Failed to send verification email to %s", to_email)
        return False
