"""Kịch bản do LLM soạn, và plan đã kiểm tra được dựng từ kịch bản đó.

Không có gì ở đây gọi tên một loại kịch bản: cut-in, xe phía trước phanh hay xe tải chạy chậm đều chỉ là vài actor
đặt tương đối so với ego cộng với các action có thời điểm. Mọi field đều bắt buộc, null nghĩa là "chưa đặt": tool
schema strict của API không cho phép giá trị mặc định.

Docstring của các class pydantic được giữ bằng tiếng Anh: chúng đi vào JSON schema (với ScenarioSpec là mô tả tool
gửi cho LLM).
"""

from __future__ import annotations

from typing import Any, Literal

from app.catalog.models import Pose
from app.scenario.environment import EnvironmentSelection
from pydantic import BaseModel, Field


class StartLane(BaseModel):
    road_id: int
    lane_id: int
    s: float


class EgoSpec(BaseModel):
    blueprint_id: str | None = Field(description="Null when the request locks the ego car.")
    start: StartLane = Field(description="The ego's position, copied exactly from a find_locations result.")
    speed_kmh: float


class ActorSpec(BaseModel):
    id: str = Field(description="Short unique name (letters, digits, underscore), e.g. moto1, truck1.")
    blueprint_id: str = Field(description="An id from catalog.vehicles (or catalog.pedestrians), of the kind case_plan "
                                          "asks for.")
    lane_offset: int = Field(description="Starting lane relative to the ego's lane: 0 same lane, +1 left, -1 right (in the "
                                         "driving direction). Only a same-direction lane that exists at ds_m (see "
                                         "describe_location). 0 when road_edge is set.")
    ds_m: float = Field(description="Longitudinal position relative to the ego, centre to centre (m): + ahead, - behind.")
    speed_kmh: float
    road_edge: Literal["left", "right"] | None = Field(default=None, description=(
        "A pedestrian, or a vehicle parked at the roadside (speed_kmh 0, no actions), stands just beyond the edge of the "
        "driving lanes on this side of the ego's travel, at ds_m; null for a vehicle driving in a lane."))
    run_up_m: float | None = Field(default=None, description=(
        "A pedestrian only: how far beyond the road edge it starts its dash into the road (m, 0.6-4); null: 2.5, and "
        "null for a vehicle. The system tunes it with the speeds."))


class ActionSpec(BaseModel):
    actor: str = Field(description="The actor's id (not the ego).")
    at_time_s: float = Field(description="When the action starts (simulation seconds).")
    type: Literal["speed", "lane_change", "brake_to_stop"]
    target_speed_kmh: float | None = Field(description="type=speed: target speed.")
    acceleration_mps2: float | None = Field(description="type=speed/brake_to_stop: magnitude of the acceleration or deceleration (m/s²).")
    direction: Literal["into_ego_lane", "left", "right"] | None = Field(
        description="type=lane_change: into_ego_lane (the system works out left/right to enter the ego's lane), or "
                    "left/right as seen by the actor.")
    duration_s: float | None = Field(description="type=lane_change: lane-change duration (s).")


class ScenarioSpec(BaseModel):
    """Submit the scenario that carries out case_plan; weather and lighting come from case_plan. The system checks it by
    simulation and writes the XOSC; otherwise it answers with the problems and their numbers (and tunes the numbers
    itself when only they are off)."""

    map_name: str
    title: str = Field(description="Short title of the scenario, in Vietnamese.")
    ego: EgoSpec
    actors: list[ActorSpec]
    actions: list[ActionSpec]
    critical_actor: str = Field(description="id of the actor that causes the incident (of kind case_plan.critical_actor_kind).")
    duration_s: float = Field(description="Scenario duration (s), 5-30.")


class ResolvedActor(BaseModel):
    """An actor placed on a real lane: what the exporter writes."""

    id: str
    blueprint_id: str
    kind: str
    length_m: float
    width_m: float
    height_m: float
    road_id: int
    lane_id: int
    s: float
    speed_kmh: float
    # Ngoài các lane chạy xe (người đi bộ, xe đỗ): pose world của CARLA, yaw là hướng nó quay mặt (và đi tới). Khi đó
    # road_id/lane_id/s là lane của ego ngang hàng với nó.
    pose: Pose | None = None
    road_edge: Literal["left", "right"] | None = None


class ResolvedAction(ActionSpec):
    # Tốc độ lúc action bắt đầu, lấy từ simulation: exporter dùng nó để đổi tỉ lệ (rate) ra thời lượng và quãng đường.
    speed_at_start_kmh: float
    # Phía mà lane change thực sự đi ("into_ego_lane" được simulation quy ra left/right).
    resolved_direction: Literal["left", "right"] | None = None


class AdsActorStart(BaseModel):
    """A vehicle keeping pace with the ego until the gate in a run with an ADS (app.scenario.ads)."""

    start: Pose
    gate: Pose  # vị trí của nó khi ego tới gate
    ratio: float  # tốc độ của nó / tốc độ của ego trước gate
    route: list[list[float]]  # [x, y, z] dọc lane của nó, toạ độ world của CARLA


class AdsStart(BaseModel):
    """How a run with a driving system under test starts and when its timeline begins (app.scenario.ads)."""

    gate: Pose  # tâm của ego tại thời điểm đồng bộ
    gate_time_s: float  # thời điểm đó trên timeline riêng của XOSC (đã tính lead-in)
    speed_mps: float  # tốc độ ego của prompt, phải giữ được khi tới gate
    tolerance_mps: float
    ego: Pose  # xuất phát đứng yên, lùi một quãng run-up so với gate
    route: list[list[float]]
    actors: dict[str, AdsActorStart] = Field(default_factory=dict)


class ScenarioPlan(BaseModel):
    title: str
    ego: ResolvedActor
    actors: list[ResolvedActor]
    actions: list[ResolvedAction]
    critical_actor: str
    duration_s: float
    environment: EnvironmentSelection
    # Tương tác nguy hiểm do simulation đo (ego không phản ứng): min TTC, thời điểm, gap, khoảng cách...
    metrics: dict[str, float | str | bool | None] = Field(default_factory=dict)
    # Các con số hệ thống đã tinh chỉnh bằng simulation sau khi LLM nộp (cấu trúc vẫn là của LLM).
    tuning: list[str] = Field(default_factory=list)
    # Mức khó tránh của sự cố (LOW/MEDIUM/HIGH/CRITICAL), tính từ t_avail (app.scenario.check), và lý do.
    danger_level: str | None = None
    danger_reason: str | None = None
    # Số giây chạy đều mà XOSC thêm vào trước kịch bản, để ego chạy đều một lúc trước hazard. Khi đó mọi xe đang chạy
    # xuất phát sớm hơn chừng ấy trên lane của nó (lead_in_starts, theo actor id).
    lead_in_s: float = 0.0
    lead_in_starts: dict[str, StartLane] = Field(default_factory=dict)
    # Điểm xuất phát trong XOSC (sau lead-in) của ego và mọi xe trên lane, theo toạ độ world của CARLA.
    start_poses: dict[str, Pose] = Field(default_factory=dict)
    # Cách một lần chạy có hệ thống lái cần kiểm thử xuất phát từ đứng yên mà vẫn khớp prompt tại T0.
    ads_start: AdsStart | None = None
    # Xe đỗ và người đứng mà mô tả yêu cầu (app.scenario.scene): đứng yên, không bao giờ tham gia sự cố.
    background: list[ResolvedActor] = Field(default_factory=list)
    # Spec đã kiểm tra mà plan này dựng từ đó: cấu trúc để tinh chỉnh ra các case khác cùng family (không lưu lại).
    spec: ScenarioSpec | None = Field(default=None, exclude=True)

    @property
    def start_id(self) -> str:
        return f"{self.ego.road_id}:{self.ego.lane_id}:{self.ego.s:g}"


class ValidationIssue(BaseModel):
    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    field: str | None = None
    # Cùng spec đó, chỉ đổi các con số để issue này qua được (tìm bằng simulation), và phần đã đổi.
    fix: Any = Field(default=None, exclude=True)
    fix_note: str | None = Field(default=None, exclude=True)


class ValidationResult(BaseModel):
    valid: bool
    issues: list[ValidationIssue] = Field(default_factory=list)
