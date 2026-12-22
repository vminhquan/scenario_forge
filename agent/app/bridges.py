"""Các Bridge kết nối vào qua WebSocket, để graph chạy được XOSC hợp lệ trên CARLA của chúng với ego không "não".

Bridge nằm cạnh CARLA sau NAT nên không gọi tới được; vì vậy Bridge tự mở socket này. Backend đưa cho nó URL
và một token đã ký trong bridge.welcome. Sau đó XOSC và kết quả đi thẳng agent ⇄ Bridge, không qua Backend.

  agent → Bridge  {"type": "validate.request", "request_id", "xosc", "xosc_sha256", "timeout_s"}
  Bridge → agent  {"type": "validate.result", "request_id", "status": "ok" | "error", "collision",
                    "collision_count", "collision_with", "scenario_duration_s", "wall_time_ms", "error_code", "error_message",
                    "trace_gz_b64", "invalid_reason"}  (trace.v1 của lần chạy, gzip + base64; Bridge >= 0.9.0)

Graph chạy trong một worker thread (endpoint đồng bộ); còn socket sống trên event loop. Vì vậy `validate` chuyển
request sang loop và chặn worker thread cho tới khi có câu trả lời.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger("agent.bridges")

# Số giây agent chờ thêm ngoài giới hạn chạy của chính Bridge: tải map, và một lượt test khác đang giữ CARLA.
WAIT_MARGIN_S = 60


def sign_bridge_token(secret: str, bridge_uid: str, expires: int) -> str:
    """`<bridge_uid>.<expires>.<hmac>`; Backend ký token này bằng cùng BRIDGE_AGENT_SECRET."""
    body = f"{bridge_uid}.{expires}"
    return f"{body}.{hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()}"


def verify_bridge_token(secret: str, token: str | None, now: float | None = None) -> str | None:
    """Bridge uid của một token hợp lệ, chưa hết hạn; ngược lại là None (và luôn là None khi không có secret)."""
    if not secret or not token or token.count(".") < 2:
        return None
    bridge_uid, expires, _ = token.rsplit(".", 2)
    if not bridge_uid or not expires.isdigit() or int(expires) < (time.time() if now is None else now):
        return None
    return bridge_uid if hmac.compare_digest(token, sign_bridge_token(secret, bridge_uid, int(expires))) else None


@dataclass(frozen=True)
class CarlaVerdict:
    """Một lần chạy XOSC trên CARLA với ego không "não".

    `ran` False: không có câu trả lời để đánh giá (Bridge vắng, CARLA sập)."""

    ran: bool
    collision: bool = False
    collision_count: int = 0
    # Thứ ego đâm vào đầu tiên (role_name hoặc type_id); `collision` chỉ True khi đó là critical actor.
    collision_with: str | None = None
    scenario_duration_s: float | None = None
    wall_time_ms: int | None = None
    code: str | None = None
    message: str | None = None
    # Lý do một va chạm không được tính (vd. xảy ra trước khi hazard bắt đầu); do Bridge đánh giá.
    invalid_reason: str | None = None
    # trace.v1 của lần chạy (gzip + base64) cho phần xem trước test case.
    # Không bao giờ nằm trong as_metrics vì as_metrics được gửi cho LLM.
    trace_gz_b64: str | None = None

    def as_metrics(self) -> dict[str, Any]:
        return {"ran": self.ran, "collision": self.collision, "collision_count": self.collision_count,
                "collision_with": self.collision_with, "scenario_duration_s": self.scenario_duration_s, "wall_time_ms": self.wall_time_ms,
                "code": self.code, "message": self.message, "invalid_reason": self.invalid_reason}


class Validator(Protocol):
    def validate(self, bridge_uid: str, xosc: str, xosc_sha256: str, timeout_s: float) -> CarlaVerdict: ...


@dataclass(frozen=True)
class CarlaCheck:
    """Cách build_xosc dùng CARLA: optional thì bỏ qua khi không có verdict trả về, required thì đánh trượt lượt chạy."""

    validator: Validator
    mode: Literal["optional", "required"]
    timeout_s: float


class _Link:
    def __init__(self, websocket: WebSocket) -> None:
        self.websocket = websocket
        self.loop = asyncio.get_running_loop()
        self.send_lock = asyncio.Lock()
        self.pending: dict[str, asyncio.Future[dict[str, Any]]] = {}

    async def request(self, payload: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        future: asyncio.Future[dict[str, Any]] = self.loop.create_future()
        self.pending[payload["request_id"]] = future
        try:
            async with self.send_lock:
                await self.websocket.send_json(payload)
            return await asyncio.wait_for(future, timeout_s)
        finally:
            self.pending.pop(payload["request_id"], None)

    def resolve(self, message: dict[str, Any]) -> None:
        future = self.pending.get(str(message.get("request_id")))
        if future is not None and not future.done():
            future.set_result(message)

    def drop(self) -> None:
        for future in self.pending.values():
            if not future.done():
                future.set_exception(ConnectionError("Bridge mất kết nối"))


class BridgeRegistry:
    """Các Bridge đang kết nối với process này, theo uid (chỉ một worker uvicorn nên bộ nhớ trong là toàn bộ bức tranh)."""

    def __init__(self) -> None:
        self._links: dict[str, _Link] = {}

    def connected(self, bridge_uid: str) -> bool:
        return bridge_uid in self._links

    async def serve(self, bridge_uid: str, websocket: WebSocket) -> None:
        """Phục vụ socket đã accept của một Bridge cho tới khi nó đóng; socket mới hơn của cùng Bridge sẽ thay thế nó."""
        link = _Link(websocket)
        previous = self._links.get(bridge_uid)
        self._links[bridge_uid] = link
        if previous is not None:
            previous.drop()
            await previous.websocket.close(code=4000, reason="replaced by a newer connection")
        logger.info("Bridge %s connected for CARLA validation", bridge_uid)
        try:
            await websocket.send_json({"type": "agent.welcome", "bridge_uid": bridge_uid})
            while True:
                message = await websocket.receive_json()
                if message.get("type") == "validate.result":
                    link.resolve(message)
        except WebSocketDisconnect:
            pass
        except Exception:  # noqa: BLE001 - frame lỗi định dạng chỉ đóng Bridge này
            logger.exception("Bridge %s socket failed", bridge_uid)
        finally:
            link.drop()
            if self._links.get(bridge_uid) is link:
                del self._links[bridge_uid]
            logger.info("Bridge %s disconnected", bridge_uid)

    def validate(self, bridge_uid: str, xosc: str, xosc_sha256: str, timeout_s: float) -> CarlaVerdict:
        """Chặn, gọi từ worker thread (không bao giờ từ event loop): chạy XOSC trên CARLA của Bridge đó."""
        link = self._links.get(bridge_uid)
        if link is None:
            return CarlaVerdict(ran=False, code="BRIDGE_NOT_CONNECTED", message=f"Bridge {bridge_uid} chưa kết nối agent.")
        payload = {"type": "validate.request", "request_id": uuid.uuid4().hex, "xosc": xosc, "xosc_sha256": xosc_sha256,
                   "timeout_s": int(timeout_s)}
        wait_s = timeout_s + WAIT_MARGIN_S
        try:
            answer = asyncio.run_coroutine_threadsafe(link.request(payload, wait_s), link.loop).result(wait_s + 5)
        except TimeoutError:
            return CarlaVerdict(ran=False, code="VALIDATION_TIMEOUT", message=f"Bridge không trả kết quả sau {wait_s:g} s.")
        except ConnectionError as exc:
            return CarlaVerdict(ran=False, code="BRIDGE_DISCONNECTED", message=str(exc))
        if answer.get("status") != "ok":
            return CarlaVerdict(ran=False, code=str(answer.get("error_code") or "BRIDGE_ERROR"),
                                message=str(answer.get("error_message") or "")[-1000:] or None)
        return CarlaVerdict(
            ran=True, collision=bool(answer.get("collision")), collision_count=int(answer.get("collision_count") or 0),
            collision_with=answer.get("collision_with") if isinstance(answer.get("collision_with"), str) else None,
            scenario_duration_s=answer.get("scenario_duration_s"), wall_time_ms=answer.get("wall_time_ms"),
            trace_gz_b64=answer.get("trace_gz_b64") if isinstance(answer.get("trace_gz_b64"), str) else None,
            invalid_reason=answer.get("invalid_reason") if isinstance(answer.get("invalid_reason"), str) else None,
        )
