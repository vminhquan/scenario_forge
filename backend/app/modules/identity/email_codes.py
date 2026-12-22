"""Mã email 6 chữ số: xác minh khi đăng ký (địa chỉ phải tồn tại và thuộc về người dùng) và đặt lại mật khẩu."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from html import escape
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.config import get_settings
from app.shared.domain.errors import TooManyRequests, ValidationFailed
from app.shared.infrastructure.mailer import send_email
from app.shared.infrastructure.models import EmailCode, EmailCodePurpose

CODE_TTL = timedelta(minutes=10)
RESEND_AFTER = timedelta(seconds=60)
MAX_ATTEMPTS = 5

_SUBJECTS = {
    EmailCodePurpose.REGISTER: ("Mã xác minh đăng ký Scenario Forge", "Mã xác minh email của bạn"),
    EmailCodePurpose.RESET_PASSWORD: ("Mã đặt lại mật khẩu Scenario Forge", "Mã đặt lại mật khẩu của bạn"),
}


def code_hash(email: str, purpose: EmailCodePurpose, code: str) -> str:
    message = f"{email}:{purpose.value}:{code}".encode()
    return hmac.new(get_settings().jwt_secret.encode(), message, hashlib.sha256).hexdigest()


def _latest(email: str, purpose: EmailCodePurpose):
    return (
        select(EmailCode)
        .where(EmailCode.email == email, EmailCode.purpose == purpose, EmailCode.consumed_at.is_(None))
        .order_by(EmailCode.created_at.desc(), EmailCode.id.desc())
        .limit(1)
        .with_for_update()
    )


async def issue_code(
    session: AsyncSession, email: str, purpose: EmailCodePurpose, payload: dict[str, Any] | None = None,
) -> None:
    """Gửi mail một mã mới (thay mọi mã trước đó). Bên gọi commit; gửi thất bại thì không để lại gì."""
    now = datetime.now(UTC)
    latest = await session.scalar(_latest(email, purpose))
    if latest is not None and now - latest.created_at < RESEND_AFTER:
        wait = int((RESEND_AFTER - (now - latest.created_at)).total_seconds()) + 1
        raise TooManyRequests(f"Vui lòng đợi {wait} giây trước khi gửi lại mã.", {"retry_after_seconds": wait})
    await session.execute(
        update(EmailCode)
        .where(EmailCode.email == email, EmailCode.purpose == purpose, EmailCode.consumed_at.is_(None))
        .values(consumed_at=now)
    )
    code = f"{secrets.randbelow(1_000_000):06d}"
    session.add(EmailCode(
        email=email, purpose=purpose, code_hash=code_hash(email, purpose, code), payload=payload or {},
        expires_at=now + CODE_TTL,
    ))
    await session.flush()
    subject, heading = _SUBJECTS[purpose]
    minutes = int(CODE_TTL.total_seconds() // 60)
    text = f"{heading}: {code}. Mã có hiệu lực trong {minutes} phút. Nếu bạn không yêu cầu, hãy bỏ qua email này."
    html = (
        '<div style="font-family:Arial,sans-serif;max-width:480px;margin:auto;padding:24px;color:#171717">'
        f'<h2 style="margin:0 0 12px">{escape(heading)}</h2>'
        f'<p style="font-size:32px;font-weight:700;letter-spacing:8px;margin:16px 0">{code}</p>'
        f'<p style="color:#4d4d4d">Mã có hiệu lực trong {minutes} phút. Không chia sẻ mã này với bất kỳ ai.</p>'
        '<p style="color:#8f8f8f;font-size:12px">Nếu bạn không yêu cầu, hãy bỏ qua email này.</p></div>'
    )
    await send_email(email, subject, html, text)


async def consume_code(session: AsyncSession, email: str, purpose: EmailCodePurpose, code: str) -> EmailCode:
    """Trả về mã còn hiệu lực khớp với input, đã đánh dấu là đã dùng. Nhập sai thì được đếm (và commit) trước khi báo lỗi."""
    row = await session.scalar(_latest(email, purpose))
    now = datetime.now(UTC)
    if row is None or row.expires_at < now:
        raise ValidationFailed("Mã đã hết hạn hoặc không tồn tại. Hãy gửi lại mã mới.")
    if row.attempts >= MAX_ATTEMPTS:
        raise ValidationFailed("Bạn đã nhập sai quá nhiều lần. Hãy gửi lại mã mới.")
    if not hmac.compare_digest(row.code_hash, code_hash(email, purpose, code.strip())):
        row.attempts += 1
        await session.commit()
        left = MAX_ATTEMPTS - row.attempts
        raise ValidationFailed(f"Mã không đúng. Còn {left} lần thử." if left else "Mã không đúng. Hãy gửi lại mã mới.")
    row.consumed_at = now
    return row
