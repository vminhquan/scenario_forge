"""Kênh WebSocket lâu dài tới backend.

Kênh xử lý welcome, heartbeat kèm kết quả probe CARLA, đồng bộ catalog, chạy mô phỏng (run.assign) và kết nối lại có
backoff. Welcome cũng có thể khởi động kênh agent (agent_link).
"""
from __future__ import annotations

import asyncio
import json
import random
import time
from collections.abc import Callable

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, InvalidURI

from scenario_forge_bridge import agent_link, api, runtime
from scenario_forge_bridge import config as config_store
from scenario_forge_bridge.carla_catalog import CarlaUnavailable
from scenario_forge_bridge.config import BridgeConfig, Connection
from scenario_forge_bridge.runner import RunExecutor, probe_carla_rpc, runner_problems

HEARTBEAT_SECONDS = 15
MAX_BACKOFF_SECONDS = 30

Log = Callable[[str], None]


class ChannelRejected(Exception):
    """Backend từ chối device token (đã thu hồi hoặc không biết): kết nối lại cũng vô ích."""


class CarlaDown(Exception):
    """`run --exit-when-carla-down`: CARLA không kết nối được quá lâu. Thoát để systemd khởi động lại Bridge."""


# Chu kỳ watchdog của --exit-when-carla-down probe CARLA (một lệnh gọi CARLA client, xem runner.probe_carla_rpc).
WATCHDOG_SECONDS = 30


async def _carla_watchdog(cfg: BridgeConfig, limit_s: float, log: Log) -> None:
    """Ném CarlaDown khi CARLA không kết nối được liên tục `limit_s` giây.

    Watchdog tự probe (cùng kiểu probe với heartbeat), nên vẫn chạy khi không kết nối được backend.
    """
    down_since: float | None = None
    while True:
        probe = await asyncio.to_thread(probe_carla_rpc, cfg)
        now = time.monotonic()
        if probe.reachable:
            down_since = None
        elif down_since is None:
            down_since = now
        elif now - down_since >= limit_s:
            raise CarlaDown(f"CARLA {probe.host}:{probe.port} không phản hồi liên tục {int(now - down_since)} giây ({probe.error}). Bridge thoát.")
        await asyncio.sleep(WATCHDOG_SECONDS)


async def _heartbeats(ws: ClientConnection, cfg: BridgeConfig, log: Log) -> None:
    last_reachable: bool | None = None
    while True:
        probe = await asyncio.to_thread(probe_carla_rpc, cfg)
        if probe.reachable != last_reachable:
            state = "đã chạy" if probe.reachable else f"chưa chạy ({probe.error})"
            log(f"CARLA {probe.host}:{probe.port} {state}")
            last_reachable = probe.reachable
        await ws.send(json.dumps({"type": "bridge.heartbeat", "carla": probe.payload()}))
        await asyncio.sleep(HEARTBEAT_SECONDS)


async def _sync_catalog(ws: ClientConnection, cfg: BridgeConfig, token: str, message: dict, log: Log) -> None:
    """Web yêu cầu dữ liệu CARLA của máy này: đọc mọi map và gửi lên project đã yêu cầu."""
    request_id, connection_uid = message.get("request_id"), message["connection_uid"]
    loop = asyncio.get_running_loop()
    events: asyncio.Queue = asyncio.Queue()

    async def send(kind: str, **fields) -> None:
        await ws.send(json.dumps({"type": kind, "request_id": request_id, "connection_uid": connection_uid, **fields}))

    def worker() -> None:
        # Chạy trong thread: các lệnh gọi CARLA chặn (tải một map mất vài giây tới vài phút).
        try:
            for result in runtime.collect(cfg, maps=message.get("maps"),
                                  on_loading=lambda i, n, name: loop.call_soon_threadsafe(events.put_nowait, ("loading", i, n, name))):
                loop.call_soon_threadsafe(events.put_nowait, ("result", result))
        except CarlaUnavailable as exc:
            loop.call_soon_threadsafe(events.put_nowait, ("fatal", str(exc)))
        except Exception as exc:  # noqa: BLE001
            loop.call_soon_threadsafe(events.put_nowait, ("fatal", f"Lỗi khi đọc CARLA: {exc}"))
        finally:
            loop.call_soon_threadsafe(events.put_nowait, ("end",))

    log(f"Nhận yêu cầu đồng bộ dữ liệu CARLA ({connection_uid}).")
    thread = asyncio.create_task(asyncio.to_thread(worker))
    synced, failed = [], []

    async def fail(result, error: str) -> None:
        failed.append({"map_name": result.map_name, "error": error})
        log(f"  ✗ {result.map_name}: {error}")
        await send("catalog.sync.progress", index=result.index, total=result.total, map_name=result.map_name, status="failed", error=error)

    while True:
        event = await events.get()
        if event[0] == "loading":
            _, index, total, name = event
            log(f"Đang đọc map {index}/{total}: {name}")
            await send("catalog.sync.progress", index=index, total=total, map_name=name, status="loading")
        elif event[0] == "result":
            result = event[1]
            if result.error:
                await fail(result, result.error)
                continue
            try:
                stored = await asyncio.to_thread(
                    api.upload_catalog, cfg.server, token, connection_uid, result.catalog, request_id,
                    on_retry=lambda n, wait, why, name=result.map_name: log(f"  ↻ Gửi lại {name} (lần {n}) sau {wait} giây: {why}"),
                )
            except api.BridgeApiError as exc:
                await fail(result, str(exc))
                continue
            synced.append(result.map_name)
            log(f"  ✓ {result.map_name}: {len(result.catalog['spawn_points'])} spawn point, {len(result.catalog['waypoints'])} waypoint")
            await send("catalog.sync.progress", index=result.index, total=result.total, map_name=result.map_name, status="uploaded",
                       snapshot_id=stored.get("snapshot_id"))
        elif event[0] == "fatal":
            failed.append({"map_name": None, "error": event[1]})
            log(event[1])
        else:
            break
    await thread
    log(f"Đồng bộ xong: {len(synced)} map thành công, {len(failed)} lỗi.")
    await send("catalog.sync.done", synced=synced, failed=failed)


def _close_detail(exc: ConnectionClosed, opened_at: float | None) -> str:
    """Bên nào đóng và đóng thế nào: 1006 = rớt kết nối không có close frame (mạng / proxy), 1011 = hết thời gian ping keepalive."""
    frame = exc.rcvd or exc.sent
    side = "máy chủ" if exc.rcvd else "Bridge" if exc.sent else "mạng"
    code = f"mã {frame.code}{' ' + frame.reason if frame.reason else ''}" if frame else "mã 1006, không có frame đóng"
    lasted = f", sau {time.monotonic() - opened_at:.0f} giây" if opened_at else ""
    return f"{side} đóng, {code}{lasted}"


def _apply_agent(state: dict, info: dict | None, executor: RunExecutor, log: Log) -> None:
    """Trường `agent` của bridge.welcome ({"ws_url", "token"}): giữ kênh agent chạy với token mới nhất."""
    state["agent"] = info if info and info.get("ws_url") and info.get("token") else None
    task = state.get("agent_task")
    if state["agent"] is None:
        if task is not None and not task.done():
            task.cancel()
        return
    if task is None or task.done():
        state["agent_task"] = asyncio.create_task(agent_link.run(lambda: state.get("agent"), executor, log))


def _connection(item: dict) -> Connection:
    return Connection(**{key: item[key] for key in Connection.__dataclass_fields__})


def _apply_connections(cfg: BridgeConfig, items: list[dict], shared: bool, bridge_uid: str | None) -> None:
    cfg.connections = [_connection(item) for item in items]
    cfg.shared = shared
    cfg.bridge_uid = bridge_uid or cfg.bridge_uid
    config_store.save(cfg)


def _should_stop(cfg: BridgeConfig, stop_when_unlinked: bool) -> bool:
    # Bridge shared (máy CARLA mặc định) không có connection và phục vụ mọi project: không bao giờ dừng vì lý do này.
    return stop_when_unlinked and not cfg.shared and not cfg.connections


async def _session(cfg: BridgeConfig, token: str, log: Log, stop_when_unlinked: bool, state: dict, executor: RunExecutor) -> bool:
    """Một phiên đã kết nối. Trả về True khi Bridge nên dừng (không còn project nào)."""
    async with connect(
        cfg.ws_url,
        additional_headers={"Authorization": f"Bearer {token}"},
        open_timeout=10,
        ping_interval=20,
        ping_timeout=20,
        # run.assign chứa XOSC của mọi test case: vượt xa mức mặc định 1 MiB.
        max_size=None,
    ) as ws:
        state["ws"] = ws
        state["opened_at"] = time.monotonic()
        heartbeat = asyncio.create_task(_heartbeats(ws, cfg, log))
        sync_task: asyncio.Task | None = None
        try:
            async for raw in ws:
                message = json.loads(raw)
                kind = message.get("type")
                if kind == "bridge.welcome":
                    state["connected"] = True
                    state["shared"] = bool(message.get("shared"))
                    _apply_connections(cfg, message.get("connections", []), state["shared"], message.get("bridge_uid"))
                    names = ", ".join(f"{item.project_name} ({item.connection_uid})" for item in cfg.connections) or "chưa có project nào"
                    if cfg.shared:
                        names = "máy CARLA mặc định (shared), nhận run của mọi project"
                    log(f"Đã kết nối máy chủ · Bridge {message.get('bridge_uid')} · {names}")
                    _apply_agent(state, message.get("agent"), executor, log)
                    if _should_stop(cfg, stop_when_unlinked):
                        log("Bridge chưa được ghép với project nào. Dùng `pair <mã 6 số>` để ghép.")
                        return True
                    await executor.resend_unacked()
                elif kind == "connection.added":
                    item = message["connection"]
                    cfg.upsert_connection(_connection(item))
                    config_store.save(cfg)
                    log(f"Đã thêm project {item['project_name']} · mã kết nối {item['connection_uid']}")
                elif kind == "connection.revoked":
                    cfg.remove_connection(message["connection_uid"])
                    config_store.save(cfg)
                    log(f"Project đã gỡ kết nối {message['connection_uid']}")
                    if _should_stop(cfg, stop_when_unlinked):
                        log("Không còn project nào được ghép. Bridge dừng.")
                        return True
                elif kind == "catalog.sync.request":
                    if sync_task is not None and not sync_task.done():
                        await ws.send(json.dumps({"type": "catalog.sync.done", "request_id": message.get("request_id"),
                                                  "connection_uid": message.get("connection_uid"), "synced": [],
                                                  "failed": [{"map_name": None, "error": "Bridge đang đồng bộ một yêu cầu khác"}]}))
                    else:
                        # Heartbeat và các message khác vẫn chạy trong lúc tải map.
                        sync_task = asyncio.create_task(_sync_catalog(ws, cfg, token, message, log))
                elif kind == "run.assign":
                    await executor.accept(message)
                elif kind == "run.cancel":
                    executor.cancel(message)
                elif kind == "ack":
                    executor.acknowledged(message)
                elif kind == "error":
                    if message.get("code") in ("RUN_NOT_FOUND", "TEST_CASE_NOT_IN_RUN", "INVALID_MESSAGE"):
                        executor.acknowledged(message)  # backend sẽ không bao giờ nhận: ngừng gửi lại
                    ref = f" ({message['ref']})" if message.get("ref") else ""
                    log(f"Máy chủ báo lỗi{ref}: {message.get('code')} {message.get('message') or ''}".rstrip())
        finally:
            state["ws"] = None
            heartbeat.cancel()
            if sync_task is not None:
                sync_task.cancel()
    return False


async def run(cfg: BridgeConfig, token: str, log: Log, *, stop_when_unlinked: bool = True, exit_when_carla_down: float = 0) -> None:
    """Ném ChannelRejected (token bị từ chối) hoặc CarlaDown (`exit_when_carla_down` > 0 giây không có CARLA)."""
    state: dict = {"ws": None}

    async def send(message: dict) -> None:
        ws = state.get("ws")
        if ws is None:
            log(f"Mất kết nối, chưa gửi được {message.get('type')} (phiên {message.get('run_id')}).")
            return
        try:
            await ws.send(json.dumps(message))
        except ConnectionClosed:
            log(f"Mất kết nối khi gửi {message.get('type')} (phiên {message.get('run_id')}).")

    problems = runner_problems(cfg)
    log("Simulator Runner sẵn sàng." if not problems else "Simulator Runner chưa sẵn sàng: " + "; ".join(problems))
    # Executor sống lâu hơn các phiên socket, để kết nối lại không làm gián đoạn kịch bản đang chạy.
    executor = RunExecutor(cfg, send, log, token)
    serving = asyncio.create_task(executor.serve())
    channel = asyncio.create_task(_reconnect_loop(cfg, token, log, stop_when_unlinked, state, executor))
    watchdog = asyncio.create_task(_carla_watchdog(cfg, exit_when_carla_down, log)) if exit_when_carla_down > 0 else None
    try:
        done, _ = await asyncio.wait([task for task in (channel, watchdog) if task is not None], return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()  # ném lại ChannelRejected / CarlaDown
    finally:
        # Kịch bản còn chạy sẽ giữ tiến trình sống trong worker thread cho tới khi xong.
        executor.stop_all()
        channel.cancel()
        if watchdog is not None:
            watchdog.cancel()
        serving.cancel()
        if state.get("agent_task") is not None:
            state["agent_task"].cancel()


async def _reconnect_loop(cfg: BridgeConfig, token: str, log: Log, stop_when_unlinked: bool, state: dict, executor: RunExecutor) -> None:
    backoff = 1.0
    while True:
        state["connected"] = False
        state["opened_at"] = None
        try:
            if await _session(cfg, token, log, stop_when_unlinked, state, executor):
                return
            opened_at = state.get("opened_at")
            log("Máy chủ đóng kết nối" + (f" sau {time.monotonic() - opened_at:.0f} giây." if opened_at else "."))
        except InvalidStatus as exc:
            if exc.response.status_code in (401, 403):
                raise ChannelRejected("Máy chủ từ chối device token (Bridge đã bị gỡ hoặc token sai). "
                                      "Hãy chạy lại `pair <mã>` (máy shared: `login --token <token mới>`).") from exc
            log(f"Máy chủ trả về HTTP {exc.response.status_code}.")
        except ConnectionClosed as exc:
            if exc.rcvd is not None and exc.rcvd.code == 1008:
                raise ChannelRejected(f"Máy chủ từ chối kết nối: {exc.rcvd.reason or 'policy violation'}") from exc
            if exc.rcvd is not None and exc.rcvd.code == 4000:
                raise ChannelRejected("Một tiến trình Bridge khác vừa kết nối bằng cùng token; tiến trình này dừng.") from exc
            log(f"Mất kết nối tới máy chủ ({_close_detail(exc, state.get('opened_at'))}).")
        except InvalidURI as exc:
            raise ChannelRejected(f"Địa chỉ máy chủ không hợp lệ: {cfg.ws_url}") from exc
        except (OSError, asyncio.TimeoutError) as exc:
            log(f"Không kết nối được {cfg.ws_url}: {exc or exc.__class__.__name__}")
        else:
            backoff = 1.0
            continue
        if state["connected"]:
            backoff = 1.0  # phiên trước đã chạy được: thử lại nhanh
        wait = min(backoff, MAX_BACKOFF_SECONDS) + random.uniform(0, 0.5)
        log(f"Thử kết nối lại sau {wait:.0f} giây…")
        await asyncio.sleep(wait)
        backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)
