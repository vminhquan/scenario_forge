from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.bridge.schemas import BridgePairRequest, ConnectionInfo
from app.shared.config import get_settings
from app.shared.domain.errors import DomainError, NotFound, Unauthorized, ValidationFailed
from app.shared.infrastructure.models import Bridge, BridgeConnection, BridgePairCode, Project, RuntimeMode

PAIR_CODE_TTL = timedelta(minutes=10)
CODE_DIGITS = 6


class TooManyAttempts(DomainError):
    code, status_code = "TOO_MANY_ATTEMPTS", 429


class SharedBridgeCannotPair(DomainError):
    code, status_code = "SHARED_BRIDGE_CANNOT_PAIR", 409


def now() -> datetime:
    return datetime.now(UTC)


# Bridge gửi heartbeat mỗi 15 s; lỡ ba nhịp nghĩa là process đang giữ nó đã mất.
ONLINE_WINDOW = timedelta(seconds=45)


def bridge_online(bridge: Bridge) -> bool:
    """Online ở bất kỳ process backend nào: có process giữ socket của nó và vừa nhận tin từ nó gần đây."""
    from app.modules.bridge.hub import hub

    if hub.is_local(bridge.id):
        return True
    return bool(bridge.online_since and bridge.last_seen_at and now() - bridge.last_seen_at < ONLINE_WINDOW)


def new_code() -> str:
    return f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"


def hash_code(code: str) -> str:
    """Hash có khoá: nếu lộ bảng, không có secret của server thì không thể đảo ngược bằng cách thử hết 10^6 mã."""
    return hmac.new(get_settings().jwt_secret.encode(), f"bridge-pair:{code}".encode(), hashlib.sha256).hexdigest()


def hash_device_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_agent_token(secret: str, bridge_uid: str, expires: int) -> str:
    """`<bridge_uid>.<expires>.<hmac>`, được agent kiểm tra (app.bridges.verify_bridge_token) bằng cùng secret."""
    body = f"{bridge_uid}.{expires}"
    return f"{body}.{hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()}"


def agent_link(bridge_uid: str) -> dict[str, str] | None:
    """Trường `agent` của bridge.welcome: Bridge mở socket tới agent ở đâu và bằng token nào; None khi tắt."""
    settings = get_settings()
    if not settings.agent_bridge_ws_url or not settings.bridge_agent_secret:
        return None
    expires = int(time.time()) + settings.agent_bridge_token_ttl_hours * 3600
    return {"ws_url": settings.agent_bridge_ws_url, "token": sign_agent_token(settings.bridge_agent_secret, bridge_uid, expires)}


async def project_bridge_uid(session: AsyncSession, project_id: int) -> str | None:
    """Bridge có CARLA dùng để kiểm tra các scenario sinh ra của project: máy dùng chung với project SHARED,
    nếu không thì là Bridge đã pair của project (mỗi project dùng một CARLA server)."""
    if await session.scalar(select(Project.runtime_mode).where(Project.id == project_id)) is RuntimeMode.SHARED:
        return await session.scalar(
            select(Bridge.uid).where(Bridge.is_shared.is_(True), Bridge.revoked_at.is_(None)).order_by(Bridge.id).limit(1)
        )
    return await session.scalar(
        select(Bridge.uid)
        .join(BridgeConnection, BridgeConnection.bridge_id == Bridge.id)
        .where(BridgeConnection.project_id == project_id, BridgeConnection.revoked_at.is_(None), Bridge.revoked_at.is_(None))
        .order_by(BridgeConnection.paired_at.desc())
        .limit(1)
    )


def new_uid(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(5).upper()}"


class AttemptLimiter:
    """Số lần `pair` thất bại theo địa chỉ client (trong bộ nhớ): không để đoán được 10^6 mã bằng brute force."""

    def __init__(self, limit: int = 10, window_seconds: float = 600) -> None:
        self.limit = limit
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _trim(self, key: str, at: float) -> deque[float]:
        failures = self._failures[key]
        while failures and at - failures[0] > self.window:
            failures.popleft()
        return failures

    def check(self, key: str, at: float | None = None) -> None:
        if len(self._trim(key, time.monotonic() if at is None else at)) >= self.limit:
            raise TooManyAttempts("Nhập sai mã quá nhiều lần. Hãy thử lại sau ít phút.")

    def fail(self, key: str, at: float | None = None) -> None:
        moment = time.monotonic() if at is None else at
        self._trim(key, moment).append(moment)

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


limiter = AttemptLimiter()


async def issue_pair_code(session: AsyncSession, project_id: int, user_id: int) -> tuple[BridgePairCode, str]:
    # Mỗi project chỉ có một mã đang mở: tạo mã mới sẽ huỷ mã trước.
    await session.execute(
        update(BridgePairCode)
        .where(BridgePairCode.project_id == project_id, BridgePairCode.used_at.is_(None), BridgePairCode.cancelled_at.is_(None))
        .values(cancelled_at=now())
    )
    for _ in range(20):
        code = new_code()
        clash = await session.scalar(
            select(BridgePairCode.id).where(
                BridgePairCode.code_hash == hash_code(code),
                BridgePairCode.expires_at > now(),
                BridgePairCode.used_at.is_(None),
                BridgePairCode.cancelled_at.is_(None),
            )
        )
        if clash is None:
            break
    else:  # pragma: no cover - trùng 20 lần liên tiếp cần ~10^6 mã đang mở
        raise ValidationFailed("Không tạo được mã ghép nối, hãy thử lại")
    row = BridgePairCode(project_id=project_id, created_by=user_id, code_hash=hash_code(code), expires_at=now() + PAIR_CODE_TTL)
    session.add(row)
    await session.flush()
    return row, code


async def cancel_pair_code(session: AsyncSession, project_id: int, code_id: int) -> None:
    row = await session.scalar(select(BridgePairCode).where(BridgePairCode.id == code_id, BridgePairCode.project_id == project_id))
    if row is None:
        raise NotFound("Pair code not found")
    if row.used_at is None and row.cancelled_at is None:
        row.cancelled_at = now()


def _replaced_connections_query(project_id: int, bridge_id: int):
    # BridgeConnection.bridge được nạp sẵn qua LEFT JOIN. PostgreSQL chỉ được khoá bảng connection.
    return select(BridgeConnection).where(
        BridgeConnection.project_id == project_id,
        BridgeConnection.bridge_id != bridge_id,
        BridgeConnection.revoked_at.is_(None),
    ).with_for_update(of=BridgeConnection)


async def redeem_pair_code(
    session: AsyncSession, body: BridgePairRequest, device_token: str | None
) -> tuple[Bridge, BridgeConnection, BridgePairCode, Project, str | None, list[BridgeConnection]]:
    """Kiểm tra OTP, đăng ký máy (hoặc dùng lại máy theo device token) và gắn nó vào project.

    Mỗi project dùng một CARLA server: connection của project tới mọi Bridge khác bị thu hồi và được trả về."""
    pair = await session.scalar(
        select(BridgePairCode)
        .where(
            BridgePairCode.code_hash == hash_code(body.code),
            BridgePairCode.expires_at > now(),
            BridgePairCode.used_at.is_(None),
            BridgePairCode.cancelled_at.is_(None),
        )
        .with_for_update()
    )
    if pair is None:
        raise ValidationFailed("Mã ghép nối không đúng hoặc đã hết hạn")
    project = await session.get(Project, pair.project_id)
    if project is None or project.deleted_at is not None:
        raise ValidationFailed("Project của mã ghép nối không còn tồn tại")

    bridge = None
    if device_token:
        bridge = await session.scalar(select(Bridge).where(Bridge.token_hash == hash_device_token(device_token), Bridge.revoked_at.is_(None)))
    if bridge is not None and bridge.is_shared:
        raise SharedBridgeCannotPair("Máy CARLA mặc định phục vụ mọi project ở chế độ máy mặc định, không ghép vào một project")
    new_token = None
    if bridge is None:
        new_token = secrets.token_urlsafe(32)
        bridge = Bridge(uid=new_uid("BRG"), token_hash=hash_device_token(new_token), name=body.name or body.hostname or "Scenario Forge Bridge")
        session.add(bridge)
    bridge.name = body.name or bridge.name
    bridge.hostname = body.hostname or bridge.hostname
    bridge.os = body.os or bridge.os
    bridge.bridge_version = body.bridge_version or bridge.bridge_version
    bridge.last_seen_at = now()
    if body.carla:
        bridge.carla_host, bridge.carla_port, bridge.carla_reachable = body.carla.host, body.carla.port, body.carla.reachable
    await session.flush()

    # Thu hồi trước khi ghi liên kết mới: project chỉ được giữ một connection còn hiệu lực (partial unique index).
    replaced = list((await session.scalars(
        _replaced_connections_query(project.id, bridge.id)
    )).all())
    for item in replaced:
        item.revoked_at = now()
    await session.flush()

    connection = await session.scalar(
        select(BridgeConnection).where(BridgeConnection.bridge_id == bridge.id, BridgeConnection.project_id == project.id)
    )
    if connection is None:
        connection = BridgeConnection(uid=new_uid("CONN"), bridge_id=bridge.id, project_id=project.id, paired_by=pair.created_by)
        session.add(connection)
    else:
        # Pair lại sau khi unpair: cùng máy và project thì giữ nguyên connection id.
        connection.revoked_at = None
        connection.paired_by = pair.created_by
        connection.paired_at = now()
    await session.flush()
    pair.used_at = now()
    pair.connection_id = connection.id
    return bridge, connection, pair, project, new_token, replaced


async def bridge_from_token(session: AsyncSession, token: str | None) -> Bridge:
    if not token:
        raise Unauthorized("Bridge token is required")
    bridge = await session.scalar(select(Bridge).where(Bridge.token_hash == hash_device_token(token), Bridge.revoked_at.is_(None)))
    if bridge is None:
        raise Unauthorized("Bridge token is invalid or revoked")
    return bridge


async def active_connections(session: AsyncSession, bridge_id: int) -> list[ConnectionInfo]:
    rows = (
        await session.execute(
            select(BridgeConnection, Project.name)
            .join(Project, Project.id == BridgeConnection.project_id)
            .where(BridgeConnection.bridge_id == bridge_id, BridgeConnection.revoked_at.is_(None), Project.deleted_at.is_(None))
            .order_by(BridgeConnection.paired_at)
        )
    ).tuples().all()
    return [ConnectionInfo(connection_uid=row.uid, project_id=row.project_id, project_name=name, paired_at=row.paired_at) for row, name in rows]
