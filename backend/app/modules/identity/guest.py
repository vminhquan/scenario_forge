"""Tài khoản khách (docs/03-backend.md): dùng thử app mà không cần đăng ký.

Khách là một dòng `users` thật (status GUEST, email giữ chỗ không nhận được thư, không có mật khẩu). Khách sở hữu
một project sandbox trên máy CARLA dùng chung, nên mọi route theo project chạy y nguyên. Khi đang đăng nhập bằng
tài khoản khách mà đăng ký (mã email hoặc Google), chính dòng đó thành tài khoản ACTIVE và sandbox được giữ lại.
Khách không có session mới trong `guest_retention_days` thì bị suspend và sandbox bị soft-delete.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.config import get_settings
from app.shared.domain.errors import Forbidden, TooManyRequests
from app.shared.infrastructure.audit import record_audit
from app.shared.infrastructure.db import SessionFactory
from app.shared.infrastructure.models import (
    OWNER_DEFAULT_RESPONSIBILITIES,
    AccountStatus,
    AuthSession,
    Project,
    ProjectUser,
    RoleCode,
    RuntimeMode,
    User,
)

logger = logging.getLogger("scenario_forge.guest")

# example.com không bao giờ nhận thư (RFC 2606) nhưng vẫn qua được EmailStr, khác với .invalid / .local.
GUEST_EMAIL_DOMAIN = "guest.example.com"
CLEANUP_SECONDS = 3600


def is_guest_email(email: str) -> bool:
    return email.lower().endswith(f"@{GUEST_EMAIL_DOMAIN}")


class _IpLimiter:
    """Số tài khoản khách tạo theo IP client mỗi giờ (lưu trong bộ nhớ, theo từng process)."""

    def __init__(self, window_s: float = 3600) -> None:
        self.window = window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, ip: str, limit: int) -> None:
        now = time.monotonic()
        hits = self._hits[ip]
        while hits and now - hits[0] > self.window:
            hits.popleft()
        if len(hits) >= limit:
            raise TooManyRequests("Đã tạo quá nhiều phiên dùng thử từ mạng này, thử lại sau hoặc đăng ký tài khoản")
        hits.append(now)


limiter = _IpLimiter()


async def create_guest(session: AsyncSession, client_ip: str) -> User:
    """Tạo khách mới và project sandbox của khách (runtime SHARED, khách là owner và ADMIN)."""
    settings = get_settings()
    if not settings.guest_enabled:
        raise Forbidden("Chế độ dùng thử đang tắt: hãy đăng ký tài khoản")
    token = secrets.token_hex(6)
    user = User(email=f"guest-{token}@{GUEST_EMAIL_DOMAIN}", display_name="Khách", account_status=AccountStatus.GUEST)
    session.add(user)
    await session.flush()
    project = Project(
        code=f"GUEST-{token.upper()}",
        name="Sandbox dùng thử",
        description="Project dùng thử của tài khoản khách. Đăng ký để giữ lại dữ liệu.",
        created_by=user.id,
        runtime_mode=RuntimeMode.SHARED,
    )
    session.add(project)
    await session.flush()
    membership = ProjectUser(project_id=project.id, user_id=user.id, role=RoleCode.ADMIN, added_by=user.id)
    membership.set_responsibilities(set(OWNER_DEFAULT_RESPONSIBILITIES), user.id)
    session.add(membership)
    await record_audit(session, project_id=project.id, actor_user_id=user.id, action="GUEST_CREATED",
                       entity_type="USER", entity_id=user.id)
    await session.flush()
    # Chỉ đếm khi các dòng đã được ghi, để lần thử thất bại không tiêu hạn mức của IP.
    # Khi chạy local mọi click đều từ một IP; giá trị 0 tắt giới hạn.
    if settings.app_env not in {"development", "test"} and settings.guest_creations_per_ip_per_hour > 0:
        limiter.hit(client_ip, settings.guest_creations_per_ip_per_hour)
    return user


async def claim_guest(session: AsyncSession, guest_id: int | None, email: str) -> User | None:
    """Dòng khách sẽ thành tài khoản cho `email`, hoặc None khi không có khách để nhận.

    Chỉ nhận khi email chưa ai dùng: tài khoản đã có (ví dụ được mời) giữ dòng riêng của nó."""
    if guest_id is None:
        return None
    user = await session.scalar(select(User).where(User.id == guest_id).with_for_update())
    if user is None or user.account_status is not AccountStatus.GUEST:
        return None
    if await session.scalar(select(User.id).where(User.email == email)) is not None:
        return None
    user.email = email
    # Các session khác của khách (tab khác) bị kết thúc; bên gọi cấp session mới.
    await session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await record_audit(session, project_id=None, actor_user_id=user.id, action="GUEST_CLAIMED",
                       entity_type="USER", entity_id=user.id)
    return user


async def expire_guests(session: AsyncSession, now: datetime | None = None) -> int:
    """Suspend các khách không mở session nào trong thời hạn lưu giữ và soft-delete project của họ."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=get_settings().guest_retention_days)
    # Mỗi lần refresh tạo một auth session mới, nên session mới nhất là hoạt động cuối của khách.
    last_seen = (
        select(AuthSession.user_id, func.max(AuthSession.created_at).label("seen"))
        .group_by(AuthSession.user_id)
        .subquery()
    )
    stale = list(
        await session.scalars(
            select(User)
            .outerjoin(last_seen, last_seen.c.user_id == User.id)
            .where(
                User.account_status == AccountStatus.GUEST,
                func.coalesce(last_seen.c.seen, User.created_at) < cutoff,
            )
            .with_for_update(of=User)
        )
    )
    for user in stale:
        user.account_status = AccountStatus.SUSPENDED
        await session.execute(
            update(Project)
            .where(Project.created_by == user.id, Project.deleted_at.is_(None))
            .values(deleted_at=now, deleted_by=user.id)
        )
        await session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await record_audit(session, project_id=None, actor_user_id=None, action="GUEST_EXPIRED",
                           entity_type="USER", entity_id=user.id)
    return len(stale)


async def guest_cleanup_loop() -> None:
    while True:
        try:
            async with SessionFactory() as session:
                expired = await expire_guests(session)
                await session.commit()
            if expired:
                logger.info("Expired %d guest accounts", expired)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - ví dụ database đang khởi động lại; thử lại ở lượt sau
            logger.exception("Guest cleanup failed")
        await asyncio.sleep(CLEANUP_SECONDS)
