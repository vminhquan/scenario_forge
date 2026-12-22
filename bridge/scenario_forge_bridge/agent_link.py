"""WebSocket thứ hai, nối thẳng tới agent.

Agent gửi một XOSC vừa sinh (validate.request). Bridge trả lời ego không có ADS có va chạm trên CARLA của máy này
hay không. Không phải đi vòng qua backend.

Backend cấp URL và một token đã ký trong bridge.welcome (trường `agent`). Mỗi welcome kèm một token mới, và mỗi lần
kết nối lại dùng token mới nhất. Các lần chạy này dùng chung RunExecutor.carla với các lần chạy test, nên CARLA chỉ
chạy một kịch bản mỗi lúc.
"""
from __future__ import annotations

import asyncio
import json
import random
from collections.abc import Callable

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, InvalidURI

from scenario_forge_bridge.runner import RunExecutor

MAX_BACKOFF_SECONDS = 30

Log = Callable[[str], None]
# {"ws_url", "token"} mới nhất từ bridge.welcome; None khi backend không cấp nữa.
Current = Callable[[], "dict | None"]


async def _answer(ws: ClientConnection, message: dict, executor: RunExecutor, log: Log) -> None:
    result = await executor.validate(message)
    try:
        await ws.send(json.dumps({"type": "validate.result", "request_id": message.get("request_id"), **result}))
    except ConnectionClosed:
        log("Mất kết nối agent trước khi gửi kết quả kiểm tra; agent sẽ coi là chưa kiểm tra được.")


async def _session(info: dict, executor: RunExecutor, log: Log) -> None:
    tasks: set[asyncio.Task] = set()
    async with connect(
        info["ws_url"],
        additional_headers={"Authorization": f"Bearer {info['token']}"},
        open_timeout=10,
        ping_interval=20,
        ping_timeout=20,
        # validate.request chứa nguyên một XOSC.
        max_size=None,
    ) as ws:
        try:
            async for raw in ws:
                message = json.loads(raw)
                kind = message.get("type")
                if kind == "agent.welcome":
                    log(f"Đã kết nối agent để kiểm tra kịch bản trên CARLA ({info['ws_url']}).")
                elif kind == "validate.request":
                    # Trả lời ở nền: socket vẫn đọc tiếp (ping, request khác) trong lúc CARLA chạy.
                    task = asyncio.create_task(_answer(ws, message, executor, log))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
        finally:
            for task in tasks:
                task.cancel()


async def run(current: Current, executor: RunExecutor, log: Log) -> None:
    """Giữ socket tới agent khi backend còn cấp.

    Trả về khi backend ngừng cấp hoặc agent từ chối token. bridge.welcome kế tiếp sẽ chạy lại với token mới.
    """
    backoff = 1.0
    while (info := current()) is not None:
        try:
            await _session(info, executor, log)
            log("agent đóng kết nối kiểm tra kịch bản.")
            backoff = 1.0
        except InvalidStatus as exc:
            if exc.response.status_code in (401, 403):
                # agent đóng trước khi nhận token sai hoặc hết hạn: handshake trả về 403.
                log("agent từ chối token kiểm tra kịch bản; đợi token mới từ máy chủ.")
                return
            log(f"agent trả về HTTP {exc.response.status_code} khi kết nối kiểm tra kịch bản.")
        except ConnectionClosed as exc:
            if exc.rcvd is not None and exc.rcvd.code == 1008:
                log("agent từ chối token kiểm tra kịch bản; đợi token mới từ máy chủ.")
                return
            if exc.rcvd is not None and exc.rcvd.code == 4000:
                log("Một tiến trình Bridge khác đã kết nối agent bằng cùng Bridge; tiến trình này ngừng kiểm tra.")
                return
            log("Mất kết nối agent (kiểm tra kịch bản).")
        except InvalidURI:
            log(f"Địa chỉ agent không hợp lệ: {info['ws_url']}")
            return
        except (OSError, asyncio.TimeoutError) as exc:
            log(f"Không kết nối được agent {info['ws_url']}: {exc or exc.__class__.__name__}")
        await asyncio.sleep(min(backoff, MAX_BACKOFF_SECONDS) + random.uniform(0, 0.5))
        backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)
