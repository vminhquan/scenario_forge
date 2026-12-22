"""Cấu hình Bridge trong thư mục config của từng user (platformdirs):

- Ubuntu:  ~/.config/scenario-forge-bridge/config.json
- Windows: %LOCALAPPDATA%\\ScenarioForge\\scenario-forge-bridge\\config.json
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from platformdirs import user_config_dir

from scenario_forge_bridge.carla_probe import DEFAULT_HOST, DEFAULT_PORT

APP_NAME = "scenario-forge-bridge"
APP_AUTHOR = "ScenarioForge"
DEFAULT_SERVER = "http://localhost:8000/api/v1"


def config_dir() -> Path:
    override = os.environ.get("SF_BRIDGE_CONFIG_DIR")
    return Path(override) if override else Path(user_config_dir(APP_NAME, APP_AUTHOR))


@dataclass
class Connection:
    connection_uid: str
    project_id: int
    project_name: str
    paired_at: str


@dataclass
class BridgeConfig:
    server: str = DEFAULT_SERVER
    name: str = ""
    bridge_uid: str | None = None
    carla_host: str = DEFAULT_HOST
    carla_port: int = DEFAULT_PORT
    # Simulator Runner: một Python riêng (có carla và các gói ScenarioRunner cần) chạy scenario_runner.py.
    # Bản Bridge đóng gói không có gói `carla`, nên mọi thứ chạm tới CARLA đều chạy trong Python đó.
    runner_python: str = ""
    runner_root: str = ""   # thư mục chứa scenario_runner.py
    carla_root: str = ""    # thư mục cài CARLA; PythonAPI/carla cung cấp gói `agents`
    carla_version: str = ""  # phiên bản CARLA server mà runner được cài cho (`setup-runner`)
    # Thư mục cài CARLA của mọi phiên bản đã cài bằng `setup-runner`: Bridge đổi runner khi phiên bản server đổi.
    carla_roots: dict[str, str] = field(default_factory=dict)
    camera: str = "follow"  # follow: đưa camera cửa sổ CARLA theo ego khi chạy; off: không động vào
    # Số bước mô phỏng mỗi giây: ScenarioRunner chạy CARLA ở sync mode với bước cố định 1/sim_hz s.
    sim_hz: int = 100
    # Máy CARLA mặc định của hệ thống (bridge.welcome `shared`): phục vụ mọi project, không dừng khi chưa có project.
    shared: bool = False
    connections: list[Connection] = field(default_factory=list)

    @property
    def ws_url(self) -> str:
        base = self.server.rstrip("/")
        if base.startswith("https://"):
            base = "wss://" + base[len("https://"):]
        elif base.startswith("http://"):
            base = "ws://" + base[len("http://"):]
        return f"{base}/bridge/ws"

    def upsert_connection(self, connection: Connection) -> None:
        self.connections = [item for item in self.connections if item.project_id != connection.project_id] + [connection]

    def remove_connection(self, connection_uid: str) -> None:
        self.connections = [item for item in self.connections if item.connection_uid != connection_uid]


def path() -> Path:
    return config_dir() / "config.json"


def load() -> BridgeConfig:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return BridgeConfig()
    connections = [Connection(**item) for item in data.pop("connections", []) if isinstance(item, dict)]
    known = {key: value for key, value in data.items() if key in BridgeConfig.__dataclass_fields__}
    return BridgeConfig(**known, connections=connections)


def save(config: BridgeConfig) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(config), indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(target)
