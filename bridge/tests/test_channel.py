from __future__ import annotations

import asyncio
import json

import pytest

from scenario_forge_bridge import channel
from scenario_forge_bridge import config as config_store
from scenario_forge_bridge.carla_probe import CarlaProbe
from scenario_forge_bridge.config import BridgeConfig
from scenario_forge_bridge.runner import RunExecutor

CONNECTION = {"connection_uid": "CONN-A", "project_id": 5, "project_name": "P5", "paired_at": "2026-10-15T00:00:00Z"}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SF_BRIDGE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(channel, "probe_carla_rpc", lambda cfg: CarlaProbe(cfg.carla_host, cfg.carla_port, True))


class FakeSocket:
    def __init__(self, frames: list[dict]):
        self.frames, self.sent = [json.dumps(item) for item in frames], []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.frames:
            raise StopAsyncIteration
        await asyncio.sleep(0)
        return self.frames.pop(0)

    async def send(self, raw: str) -> None:
        self.sent.append(json.loads(raw))


def session(monkeypatch, cfg: BridgeConfig, frames: list[dict]) -> tuple[bool, dict]:
    """Cho `frames` chạy qua một phiên channel; trả về (có yêu cầu dừng không, state)."""
    socket = FakeSocket(frames)
    monkeypatch.setattr(channel, "connect", lambda *args, **kwargs: socket)
    state: dict = {"ws": None}

    async def main() -> bool:
        executor = RunExecutor(cfg, lambda _: asyncio.sleep(0), lambda _: None)
        return await channel._session(cfg, "tok", lambda _: None, True, state, executor)

    return asyncio.run(asyncio.wait_for(main(), 10)), state


def test_a_bridge_without_projects_stops_but_the_shared_one_keeps_running(monkeypatch) -> None:
    stopped, _ = session(monkeypatch, BridgeConfig(), [{"type": "bridge.welcome", "bridge_uid": "BRG-1", "connections": []}])
    assert stopped is True
    cfg = BridgeConfig()
    stopped, state = session(monkeypatch, cfg, [{"type": "bridge.welcome", "bridge_uid": "BRG-S", "shared": True, "connections": []}])
    assert stopped is False and state["shared"] is True
    assert cfg.shared is True and config_store.load().shared is True and config_store.load().bridge_uid == "BRG-S"


def test_the_shared_bridge_does_not_stop_when_its_last_connection_is_revoked(monkeypatch) -> None:
    revoke = {"type": "connection.revoked", "connection_uid": "CONN-A"}
    stopped, _ = session(monkeypatch, BridgeConfig(), [{"type": "bridge.welcome", "connections": [CONNECTION]}, revoke])
    assert stopped is True
    cfg = BridgeConfig()
    stopped, _ = session(monkeypatch, cfg, [{"type": "bridge.welcome", "shared": True, "connections": [CONNECTION]}, revoke])
    assert stopped is False and cfg.connections == []


def test_run_cancel_reaches_the_executor(monkeypatch) -> None:
    seen = []
    monkeypatch.setattr(RunExecutor, "cancel", lambda self, message: seen.append(message))
    frame = {"type": "run.cancel", "run_id": 42, "reason": "MODE_SWITCHED"}
    session(monkeypatch, BridgeConfig(), [{"type": "bridge.welcome", "shared": True, "connections": []}, frame])
    assert seen == [frame]


def test_exits_when_carla_stays_down(monkeypatch) -> None:
    monkeypatch.setattr(channel, "probe_carla_rpc", lambda cfg: CarlaProbe(cfg.carla_host, cfg.carla_port, False, "refused"))
    monkeypatch.setattr(channel, "WATCHDOG_SECONDS", 0.01)

    async def never_connects(*args, **kwargs) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr(channel, "_reconnect_loop", never_connects)
    with pytest.raises(channel.CarlaDown, match="không phản hồi"):
        asyncio.run(asyncio.wait_for(channel.run(BridgeConfig(), "tok", lambda _: None, exit_when_carla_down=0.05), 10))
