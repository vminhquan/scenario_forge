from __future__ import annotations

import socket

import pytest

from scenario_forge_bridge import config as config_store
from scenario_forge_bridge import credentials
from scenario_forge_bridge.carla_probe import probe_carla
from scenario_forge_bridge.config import BridgeConfig, Connection


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SF_BRIDGE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("SF_BRIDGE_TOKEN_STORE", "file")


def test_probe_detects_open_and_closed_port() -> None:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        assert probe_carla("127.0.0.1", port).reachable
    closed = probe_carla("127.0.0.1", port, timeout=0.5)
    assert not closed.reachable and closed.error
    assert "error" not in closed.payload()


def test_ws_url_from_server() -> None:
    assert BridgeConfig(server="http://localhost:8000/api/v1/").ws_url == "ws://localhost:8000/api/v1/bridge/ws"
    assert BridgeConfig(server="https://forge.example.com/api/v1").ws_url == "wss://forge.example.com/api/v1/bridge/ws"


def test_config_round_trip_and_one_connection_per_project() -> None:
    cfg = BridgeConfig(server="http://x/api/v1", bridge_uid="BRG-1")
    cfg.upsert_connection(Connection("CONN-A", 5, "P5", "2026-10-04T00:00:00Z"))
    cfg.upsert_connection(Connection("CONN-B", 5, "P5", "2026-10-05T00:00:00Z"))
    cfg.upsert_connection(Connection("CONN-C", 6, "P6", "2026-10-05T00:00:00Z"))
    config_store.save(cfg)
    loaded = config_store.load()
    assert loaded.bridge_uid == "BRG-1"
    assert [item.connection_uid for item in loaded.connections] == ["CONN-B", "CONN-C"]
    loaded.remove_connection("CONN-B")
    assert [item.project_id for item in loaded.connections] == [6]


def test_token_file_store() -> None:
    assert credentials.load_token() is None
    where = credentials.save_token("secret-token")
    assert where.endswith("device-token")
    assert credentials.load_token() == "secret-token"
    credentials.delete_token()
    assert credentials.load_token() is None


def _pair_result(device_token, uid="BRG-OWN"):
    return {"bridge_uid": uid, "device_token": device_token,
            "connection": {"connection_uid": "CONN-1", "project_id": 7, "project_name": "P7", "paired_at": "2026-10-16T00:00:00Z"}}


def test_shared_machine_pairs_to_project_and_logs_back_in(monkeypatch) -> None:
    from typer.testing import CliRunner

    from scenario_forge_bridge import api
    from scenario_forge_bridge.cli import app

    sent: list[str | None] = []

    def fake_pair(server, code, *, token, **_):
        sent.append(token)
        if token == "shared-token":
            raise api.BridgeApiError("shared", 409, "SHARED_BRIDGE_CANNOT_PAIR")
        return _pair_result(None if token == "own-token" else "own-token")

    monkeypatch.setattr(api, "pair", fake_pair)
    runner = CliRunner()
    assert runner.invoke(app, ["login", "--token", "shared-token"]).exit_code == 0
    assert runner.invoke(app, ["config", "--camera", "off"]).exit_code == 0

    # config.json does not know it is shared yet (no `run`): the server's 409 parks the token and pairs as a new machine.
    result = runner.invoke(app, ["pair", "074774", "--no-run"])
    assert result.exit_code == 0, result.output
    assert sent == ["shared-token", None]
    assert credentials.load_token() == "own-token"
    assert credentials.load_token(credentials.SHARED_KEY) == "shared-token"
    assert config_store.load().bridge_uid == "BRG-OWN"
    assert config_store.load().camera == "follow"  # the paired machine's CARLA window follows the ego again

    # Back to the default machine without retyping the token; the project Bridge's token is kept for the next pair.
    assert runner.invoke(app, ["login"]).exit_code == 0
    assert credentials.load_token() == "shared-token"
    assert credentials.load_token(credentials.PROJECT_KEY) == "own-token"
    cfg = config_store.load()
    assert cfg.connections == [] and cfg.bridge_uid is None
    cfg.shared = True  # bridge.welcome of the shared token
    config_store.save(cfg)

    sent.clear()
    assert runner.invoke(app, ["pair", "123456", "--no-run"]).exit_code == 0
    assert sent == ["own-token"]  # same Bridge as before, no server round trip with the shared token
    assert credentials.load_token() == "own-token"
    assert credentials.load_token(credentials.PROJECT_KEY) is None
    assert not config_store.load().shared


def test_login_without_token_or_parked_token_fails() -> None:
    from typer.testing import CliRunner

    from scenario_forge_bridge.cli import app

    result = CliRunner().invoke(app, ["login"])
    assert result.exit_code == 1


def test_one_bridge_per_carla(tmp_path, monkeypatch) -> None:
    from scenario_forge_bridge import carla_lock

    monkeypatch.setattr(carla_lock.tempfile, "gettempdir", lambda: str(tmp_path))
    first = carla_lock.acquire("127.0.0.1", 2000)
    with pytest.raises(carla_lock.CarlaBusy):
        carla_lock.acquire("127.0.0.1", 2000)
    other = carla_lock.acquire("127.0.0.1", 3000)  # another CARLA on the same machine is free
    carla_lock.release(first)
    carla_lock.release(carla_lock.acquire("127.0.0.1", 2000))
    carla_lock.release(other)


def test_carla_0_9_15_is_the_default_runner() -> None:
    from scenario_forge_bridge import runtime

    assert runtime.DEFAULT_VERSION == "0.9.15" == next(iter(runtime.RUNNERS))
    assert set(runtime.RUNNERS) == {"0.9.15", "0.9.16"}
