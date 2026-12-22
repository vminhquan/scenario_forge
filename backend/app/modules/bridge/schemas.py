from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.shared.infrastructure.models import DangerLevel, RunJobStatus, RunVerdict, RuntimeMode, SuiteRunStatus


class PairCodeResponse(BaseModel):
    id: int
    code: str
    expires_at: datetime
    ttl_seconds: int


class CarlaProbe(BaseModel):
    host: str = Field(default="127.0.0.1", max_length=255)
    port: int = Field(default=2000, ge=1, le=65535)
    reachable: bool


class BridgePairRequest(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")
    name: str = Field(default="", max_length=120)
    hostname: str = Field(default="", max_length=255)
    os: str = Field(default="", max_length=120)
    bridge_version: str = Field(default="", max_length=32)
    carla: CarlaProbe | None = None


class ConnectionInfo(BaseModel):
    connection_uid: str
    project_id: int
    project_name: str
    paired_at: datetime


class BridgePairResponse(BaseModel):
    bridge_uid: str
    # Chỉ trả về khi lần pair này đăng ký máy; các lần pair sau dùng lại token đã lưu.
    device_token: str | None
    connection: ConnectionInfo


class BridgeConnectionResponse(BaseModel):
    connection_uid: str
    bridge_uid: str
    name: str
    hostname: str
    os: str
    bridge_version: str
    online: bool
    carla_host: str | None
    carla_port: int | None
    carla_reachable: bool | None
    last_seen_at: datetime | None
    paired_at: datetime
    paired_by: int
    paired_by_name: str | None
    # Dữ liệu CARLA mà Bridge này đã đồng bộ vào project (catalog snapshot có source WORKER).
    synced_maps: list[str] = Field(default_factory=list)
    last_synced_at: datetime | None = None
    # Tiến độ trực tiếp của lần đồng bộ đang chạy (hoặc lần gần nhất đã xong từ khi backend khởi động), nếu không thì None.
    sync: dict | None = None


class TestCaseMapImpact(BaseModel):
    map_code: str
    # Số test case còn hoạt động (chưa discard / archive) trên map này, và các phiên bản CARLA dùng khi sinh chúng.
    count: int
    carla_versions: list[str]
    # CARLA server đang kết nối đã đồng bộ map này chưa; None khi chưa biết dữ liệu của server.
    on_server: bool | None


class ServerImpactResponse(BaseModel):
    """Những gì có thể hỏng khi đổi CARLA server của project: các test case được sinh dựa trên dữ liệu cũ."""

    test_case_count: int
    maps: list[TestCaseMapImpact]
    # Server đang kết nối (None = không có Bridge) và các phiên bản CARLA nó đã đồng bộ.
    connection_uid: str | None
    server_maps: list[str]
    server_carla_versions: list[str]


class CatalogSyncRequest(BaseModel):
    # Tên các map cần đọc; None = mọi map có trong CARLA của user.
    maps: list[str] | None = Field(default=None, max_length=100)


class CatalogSyncStarted(BaseModel):
    request_id: str


class BridgeCatalogUpload(BaseModel):
    # Chỉ None với máy dùng chung: các map của nó thành snapshot DEFAULT, mọi project SHARED đều thấy.
    connection_uid: str | None = Field(default=None, max_length=32)
    request_id: str | None = Field(default=None, max_length=64)
    catalog: dict


class BridgeCatalogStored(BaseModel):
    snapshot_id: int
    map_name: str
    created: bool


# ---- Simulator Runner qua socket Bridge (Bridge -> backend) ----


class BridgeRunMessage(BaseModel):
    """run.accepted / run.completed."""

    run_id: int


class BridgeRunRejected(BaseModel):
    run_id: int
    reason: str = Field(min_length=1, max_length=120)
    message: str | None = Field(default=None, max_length=4000)


class BridgeJobStarted(BaseModel):
    run_id: int
    test_case_id: int


class BridgeJobCompleted(BaseModel):
    run_id: int
    test_case_id: int
    # Phản hồi lại những gì đã chạy, được đối chiếu với test case đã khoá.
    revision: int
    xosc_sha256: str = Field(min_length=64, max_length=64)
    map_name: str | None = Field(default=None, max_length=120)
    verdict: RunVerdict
    exit_code: int | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    metrics: dict[str, Any] = Field(default_factory=dict)


class BridgeJobFailed(BaseModel):
    run_id: int
    test_case_id: int
    error_code: str = Field(min_length=1, max_length=120)
    error_message: str | None = Field(default=None, max_length=4000)


# ---- Simulator Runner API (frontend) ----


# Các ADS mà một Simulator run có thể đặt vào ghế lái ego. Bridge ánh xạ mỗi id tới một controller ScenarioRunner
# (scenario_forge_bridge.runner.ADS_CONTROLLERS); muốn thêm một ADS: thêm id vào AdsId, một mục ở đây và controller
# trên Bridge. `shared`: máy mặc định dùng chung cũng cung cấp ADS đó. Run kiểm tra cho agent không bao giờ dùng ADS
# (ego không có ADS).
AdsId = Literal["simple", "cruise"]
ADS_OPTIONS: dict[str, dict[str, Any]] = {
    "simple": {
        "name": "ADS Simple",
        "description": "Giữ làn, chạy đúng tốc độ kịch bản và phanh khi có xe hoặc người phía trước "
                       "(ScenarioRunner simple_vehicle_control). Không đánh lái né, bỏ qua đèn giao thông.",
        "shared": True,
    },
    "cruise": {
        "name": "ADS Cruise (kiểm tra)",
        "description": "Xuất phát từ đứng yên, tăng tốc 2 m/s² tới tốc độ của prompt rồi giữ làn, không phản ứng gì. "
                       "Dùng để kiểm tra xuất phát đứng yên: ego qua điểm T0 đúng tốc độ và tình huống của prompt.",
    },
}
# ADS mà run dùng chung sử dụng khi request không nêu ADS (client cũ).
SHARED_DEFAULT_ADS: AdsId = "simple"


class AdsOption(BaseModel):
    id: AdsId
    name: str
    description: str
    shared: bool = False


class SimulatorRunCreate(BaseModel):
    # Project OWN chọn Bridge đã pair; project SHARED chạy trên máy dùng chung và bỏ trống trường này.
    connection_uid: str | None = Field(default=None, min_length=1, max_length=32)
    test_case_ids: list[int] = Field(min_length=1, max_length=500)
    # Ai lái ego, chọn trên màn hình Test Suite: bắt buộc với OWN; SHARED dùng một trong các ADS dùng chung
    # (SHARED_DEFAULT_ADS khi bỏ trống).
    ads: AdsId | None = None


class SimulatorRunBridge(BaseModel):
    # None với máy dùng chung (không có connection tới project).
    connection_uid: str | None
    name: str
    online: bool


class SimulatorRunJob(BaseModel):
    test_case_id: int
    case_key: str
    title: str
    map_code: str
    adversary_type: str
    environment_code: str
    danger_level: DangerLevel
    revision: int | None
    status: RunJobStatus
    verdict: RunVerdict | None = None
    collision: bool | None = None
    min_ttc_seconds: float | None = None
    duration_ms: int | None = None
    exit_code: int | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    # Bridge đã upload trace để replay (GET .../cases/{test_case_id}/trace).
    has_trace: bool = False
    # Các yếu tố coverage của case (scenario_input.test_spec.test_scenario): behaviour, weather_preset, lighting,
    # speed_band, khi planner có đặt. Báo cáo nhóm verdict theo các yếu tố này và danger_level.
    factors: dict[str, str] = Field(default_factory=dict)


class SimulatorRunSummary(BaseModel):
    id: int
    status: SuiteRunStatus
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    dispatched_at: datetime | None
    accepted_at: datetime | None
    requested_by: int
    requested_by_name: str | None
    bridge: SimulatorRunBridge | None
    target: RuntimeMode = RuntimeMode.OWN
    # Run SHARED đang chờ hoặc đang chạy: 1 = máy dùng chung đang chạy nó, 2 = kế tiếp, ...
    queue_position: int | None = None
    # None: run có từ trước khi có lựa chọn ADS (ego không có ADS).
    ads: str | None = None
    total: int
    done: int
    passed: int
    failed: int
    # Số run không kiểm tra được corner case (verdict INVALID).
    invalid: int = 0
    # Job FAILED (lỗi Bridge / CARLA, timeout, thiếu kết quả) và verdict ERROR.
    errors: int
    test_case_ids: list[int]


class SimulatorRunDetail(SimulatorRunSummary):
    jobs: list[SimulatorRunJob]
    # Các test case được yêu cầu nhưng bị bỏ qua: (id, reason) — NOT_APPROVED, NOT_FOUND, NO_XOSC.
    skipped: list[dict[str, Any]] = Field(default_factory=list)


class CaseRunEntry(BaseModel):
    run_id: int
    created_at: datetime
    requested_by_name: str | None
    job: SimulatorRunJob
