"""Transactional email through Resend (https://resend.com/docs/api-reference/emails/send-email)."""
from __future__ import annotations

import logging

import httpx

from app.shared.config import get_settings
from app.shared.domain.errors import MailUnavailable

log = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"


async def send_email(to: str, subject: str, html: str, text: str) -> None:
    settings = get_settings()
    if not settings.resend_api_key:
        if settings.app_env in {"development", "test"}:
            # Local runs work without an email account: the message (and its code) goes to the backend log.
            log.warning("RESEND_API_KEY is not set; email to %s not sent. %s | %s", to, subject, text)
            return
        raise MailUnavailable("Hệ thống chưa cấu hình gửi email. Vui lòng liên hệ quản trị viên.")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                RESEND_URL,
                headers={"Authorization": f"Bearer {settings.resend_api_key}"},
                json={"from": settings.mail_from, "to": [to], "subject": subject, "html": html, "text": text},
            )
    except httpx.HTTPError as exc:
        log.warning("Resend unreachable: %s", exc)
        raise MailUnavailable("Không gửi được email lúc này. Vui lòng thử lại sau.") from exc
    if response.status_code >= 400:
        log.warning("Resend refused the email to %s: %s %s", to, response.status_code, response.text[:300])
        raise MailUnavailable("Không gửi được email lúc này. Vui lòng thử lại sau.")
