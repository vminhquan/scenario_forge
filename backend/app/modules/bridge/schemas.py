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
    # Only returned when this pairing registered the machine; later pairings reuse the stored token.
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
    # CARLA data this Bridge synced into the project (catalog snapshots with source WORKER).
    synced_maps: list[str] = Field(default_factory=list)
    last_synced_at: datetime | None = None
    # Live progress of a sync in flight (or the last one finished since the backend started), else None.
    sync: dict | None = None


class TestCaseMapImpact(BaseModel):
    map_code: str
    # Active (not discarded / archived) test cases on this map, and the CARLA versions they were generated against.
    count: int
    carla_versions: list[str]
    # Whether the connected CARLA server synced this map; None while no server data is known.
    on_server: bool | None


class ServerImpactResponse(BaseModel):
    """What changing the project's CARLA server may break: its test cases were generated against the old data."""

    test_case_count: int
    maps: list[TestCaseMapImpact]
    # Connected server (None = no Bridge) and the CARLA versions it synced.
    connection_uid: str | None
    server_maps: list[str]
    server_carla_versions: list[str]


class CatalogSyncRequest(BaseModel):
    # Map names to read; None = every map the user's CARLA has.
    maps: list[str] | None = Field(default=None, max_length=100)


class CatalogSyncStarted(BaseModel):
    request_id: str


class BridgeCatalogUpload(BaseModel):
    # None only for the shared machine: its maps become DEFAULT snapshots, visible to every SHARED project.
    connection_uid: str | None = Field(default=None, max_length=32)
    request_id: str | None = Field(default=None, max_length=64)
    catalog: dict


class BridgeCatalogStored(BaseModel):
    snapshot_id: int
    map_name: str
    created: bool


# ---- Simulator Runner over the Bridge socket (Bridge -> backend) ----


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
    # Echo of what was run, checked against the locked test case.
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


# ADS a Simulator run can put in the ego's seat. The Bridge maps each id to a ScenarioRunner controller
# (scenario_forge_bridge.runner.ADS_CONTROLLERS); to add one: an id in AdsId, an entry here and the controller on the
# Bridge. `shared`: the shared default machine offers it too. Validation runs for agent never use one (no-brain ego).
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
# What a shared run uses when the request names no ADS (older clients).
SHARED_DEFAULT_ADS: AdsId = "simple"


class AdsOption(BaseModel):
    id: AdsId
    name: str
    description: str
    shared: bool = False


class SimulatorRunCreate(BaseModel):
    # OWN projects pick their paired Bridge; SHARED projects run on the shared machine and leave it out.
    connection_uid: str | None = Field(default=None, min_length=1, max_length=32)
    test_case_ids: list[int] = Field(min_length=1, max_length=500)
    # Who drives the ego, picked on the Test Suite screen: required for OWN; SHARED takes one of the shared ADS
    # (SHARED_DEFAULT_ADS when left out).
    ads: AdsId | None = None


class SimulatorRunBridge(BaseModel):
    # None for the shared machine (no connection to a project).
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
    # The Bridge uploaded a replay trace (GET .../cases/{test_case_id}/trace).
    has_trace: bool = False
    # The case's coverage factors (scenario_input.test_spec.test_scenario): behaviour, weather_preset, lighting,
    # speed_band, when the planner set them. The report groups verdicts by these and danger_level.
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
    # SHARED runs still waiting or running: 1 = the shared machine is on it, 2 = next, ...
    queue_position: int | None = None
    # None: a run from before the ADS choice (no-brain ego).
    ads: str | None = None
    total: int
    done: int
    passed: int
    failed: int
    # Runs that did not test the corner case (verdict INVALID).
    invalid: int = 0
    # FAILED jobs (Bridge / CARLA error, timeout, missing result) and verdict ERROR.
    errors: int
    test_case_ids: list[int]


class SimulatorRunDetail(SimulatorRunSummary):
    jobs: list[SimulatorRunJob]
    # Requested test cases left out: (id, reason) — NOT_APPROVED, NOT_FOUND, NO_XOSC.
    skipped: list[dict[str, Any]] = Field(default_factory=list)


class CaseRunEntry(BaseModel):
    run_id: int
    created_at: datetime
    requested_by_name: str | None
    job: SimulatorRunJob
