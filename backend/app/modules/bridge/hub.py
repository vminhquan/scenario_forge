"""WebSocket hub: các socket Bridge đang sống và các trang Start up / Simulator Runner lắng nghe theo project.

Chạy được với nhiều process backend (uvicorn --workers N hoặc nhiều instance trên cùng một database):
mỗi process gửi tới các socket nó giữ và chuyển tiếp message tới các process khác qua
Postgres LISTEN/NOTIFY trên một channel. Mỗi socket Bridge chỉ nằm trong đúng một process, nên message
cho một Bridge (hoặc yêu cầu "dispatch run này") chỉ được xử lý bởi process đang giữ nó.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

import asyncpg
from fastapi import WebSocket
from sqlalchemy import text

logger = logging.getLogger(__name__)

CHANNEL = "scenario_forge_hub"
# Postgres từ chối payload NOTIFY từ 8000 byte trở lên; message lớn hơn chỉ được gửi trong process này.
MAX_NOTIFY_BYTES = 7900

DispatchHandler = Callable[[int, int], Awaitable[None]]


class BridgeHub:
    def __init__(self) -> None:
        self._project_listeners: dict[int, set[WebSocket]] = defaultdict(set)
        self._bridges: dict[int, WebSocket] = {}
        # connection_uid -> trạng thái đồng bộ catalog mới nhất, được giữ khớp giữa các process nhờ sự kiện tiến độ được chuyển tiếp.
        self.syncs: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        self.origin = secrets.token_hex(8)
        self._listen_task: asyncio.Task | None = None
        # Do run dispatcher gán: (bridge_id, run_id) -> gửi run.assign qua socket cục bộ.
        self.on_dispatch: DispatchHandler | None = None

    # ---- Chuyển tiếp giữa các process ----

    async def start(self, dsn: str) -> None:
        if self._listen_task is None:
            self._listen_task = asyncio.create_task(self._listen_forever(dsn.replace("postgresql+asyncpg://", "postgresql://")))

    async def stop(self) -> None:
        if self._listen_task is not None:
            self._listen_task.cancel()
            self._listen_task = None

    async def _listen_forever(self, dsn: str) -> None:
        delay = 1.0
        while True:
            connection: asyncpg.Connection | None = None
            try:
                connection = await asyncpg.connect(dsn)
                closed = asyncio.Event()
                connection.add_termination_listener(lambda _: closed.set())
                await connection.add_listener(CHANNEL, self._on_notify)
                delay = 1.0
                await closed.wait()
            except asyncio.CancelledError:
                if connection is not None:
                    await connection.close()
                raise
            except Exception:  # noqa: BLE001 - database đang khởi động lại: thử lại với backoff
                logger.warning("Hub listener disconnected; retrying in %.0fs", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)

    def _on_notify(self, _connection: Any, _pid: int, _channel: str, payload: str) -> None:
        try:
            envelope = json.loads(payload)
        except ValueError:
            return
        if envelope.get("origin") == self.origin:
            return
        asyncio.get_running_loop().create_task(self._apply_remote(envelope))

    async def _apply_remote(self, envelope: dict[str, Any]) -> None:
        kind = envelope.get("kind")
        try:
            if kind == "project":
                await self._deliver_project(int(envelope["project_id"]), envelope["message"])
            elif kind == "bridge":
                await self._send_local(int(envelope["bridge_id"]), envelope["message"])
            elif kind == "dispatch" and self.on_dispatch is not None and self.is_local(int(envelope["bridge_id"])):
                await self.on_dispatch(int(envelope["bridge_id"]), int(envelope["run_id"]))
        except Exception:  # noqa: BLE001 - một lần chuyển tiếp lỗi không được làm dừng listener
            logger.exception("Hub relay %s failed", kind)

    async def _notify(self, envelope: dict[str, Any]) -> None:
        from app.shared.infrastructure.db import engine  # import muộn: các test không có db cũng import hub

        payload = json.dumps({**envelope, "origin": self.origin}, separators=(",", ":"), default=str)
        if len(payload.encode()) > MAX_NOTIFY_BYTES:
            logger.warning("Hub message %s too large to relay (%d bytes)", envelope.get("kind"), len(payload))
            return
        try:
            async with engine.begin() as connection:
                await connection.execute(text("SELECT pg_notify(:channel, :payload)"), {"channel": CHANNEL, "payload": payload})
        except Exception:  # noqa: BLE001 - việc gửi cục bộ đã xong rồi
            logger.warning("Hub relay of %s failed", envelope.get("kind"))

    # ---- Listener phía frontend (trang Start up / Test Suite / Simulator Runner) ----

    async def add_listener(self, project_id: int, socket: WebSocket) -> None:
        async with self._lock:
            self._project_listeners[project_id].add(socket)

    async def remove_listener(self, project_id: int, socket: WebSocket) -> None:
        async with self._lock:
            self._project_listeners[project_id].discard(socket)
            if not self._project_listeners[project_id]:
                self._project_listeners.pop(project_id, None)

    async def publish_project(self, project_id: int, message: dict[str, Any]) -> None:
        await self._deliver_project(project_id, message)
        await self._notify({"kind": "project", "project_id": project_id, "message": message})

    async def _deliver_project(self, project_id: int, message: dict[str, Any]) -> None:
        if str(message.get("type", "")).startswith("catalog.sync") and message.get("connection_uid") and message.get("sync"):
            self.syncs[str(message["connection_uid"])] = message["sync"]
        async with self._lock:
            listeners = list(self._project_listeners.get(project_id, ()))
        for socket in listeners:
            try:
                await socket.send_json(message)
            except Exception:  # noqa: BLE001 - một tab đã đóng không được làm hỏng các tab khác
                await self.remove_listener(project_id, socket)

    # ---- Socket Bridge ----

    async def attach_bridge(self, bridge_id: int, socket: WebSocket) -> WebSocket | None:
        """Đăng ký socket Bridge và trả về socket bị nó thay thế (cùng Bridge kết nối lại)."""
        async with self._lock:
            previous = self._bridges.get(bridge_id)
            self._bridges[bridge_id] = socket
        return previous

    async def detach_bridge(self, bridge_id: int, socket: WebSocket) -> bool:
        """Gỡ socket nếu nó vẫn là socket hiện tại; False khi một socket mới hơn đã thay nó."""
        async with self._lock:
            if self._bridges.get(bridge_id) is not socket:
                return False
            del self._bridges[bridge_id]
            return True

    def is_local(self, bridge_id: int) -> bool:
        """Process này đang giữ socket Bridge (dùng bridge_online() để biết "online ở bất kỳ process nào")."""
        return bridge_id in self._bridges

    async def send_bridge(self, bridge_id: int, message: dict[str, Any]) -> bool:
        """Gửi qua socket cục bộ, nếu không thì chuyển tiếp tới process đang giữ nó. False = không gửi được cục bộ
        và không chuyển tiếp được; bên gọi kiểm tra sự hiện diện bằng bridge_online() trước."""
        if self.is_local(bridge_id):
            return await self._send_local(bridge_id, message)
        await self._notify({"kind": "bridge", "bridge_id": bridge_id, "message": message})
        return True

    async def _send_local(self, bridge_id: int, message: dict[str, Any]) -> bool:
        socket = self._bridges.get(bridge_id)
        if socket is None:
            return False
        try:
            await socket.send_json(message)
            return True
        except Exception:  # noqa: BLE001
            logger.info("Bridge %s socket closed while sending", bridge_id)
            return False

    async def request_dispatch(self, bridge_id: int, run_id: int) -> None:
        """Nhờ process đang giữ socket Bridge gửi run.assign cho run này."""
        if self.is_local(bridge_id) and self.on_dispatch is not None:
            await self.on_dispatch(bridge_id, run_id)
        else:
            await self._notify({"kind": "dispatch", "bridge_id": bridge_id, "run_id": run_id})

    def local_bridge_ids(self) -> list[int]:
        return list(self._bridges)

    async def close_bridge(self, bridge_id: int, code: int = 1000, reason: str = "") -> None:
        socket = self._bridges.get(bridge_id)
        if socket is not None:
            try:
                await socket.close(code=code, reason=reason)
            except Exception:  # noqa: BLE001
                pass


hub = BridgeHub()
