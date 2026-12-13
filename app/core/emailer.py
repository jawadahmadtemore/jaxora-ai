"""SMTP email for verification / password reset (Stage 5).

Stdlib smtplib in a worker thread. Without SMTP_HOST/SMTP_FROM the
callers return an honest 503 — mail is never simulated, and tokens are
never written to logs unless EMAIL_DEBUG_LOG=true (local dev only).
"""
from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage

logger = logging.getLogger("jaxora.email")


class EmailNotConfigured(Exception):
    pass


def _send_sync(settings, to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)


async def send_email(settings, to: str, subject: str, body: str) -> None:
    if not settings.smtp_configured:
        raise EmailNotConfigured(
            "Email is not configured: set SMTP_HOST and SMTP_FROM "
            "(plus SMTP_USER/SMTP_PASSWORD if your provider needs login). "
            "No email was sent.")
    await asyncio.to_thread(_send_sync, settings, to, subject, body)
    logger.info("email sent to %s (%s)", to, subject)
