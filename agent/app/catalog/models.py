"""Contract cho catalog CARLA đầu vào và các vị trí cut-in đã kiểm chứng.

Dạng catalog khớp với payload ``scenario-forge.catalog.v1`` của Bridge. Tài liệu ``catalog.v2`` còn mang thêm lane
bên cạnh và topology của lane, mà lane graph (app.scenario.lanes) đi theo. Các dữ kiện không mô hình hóa ở đây (đèn
tín hiệu, chi tiết nút giao...) được đọc qua các catalog tool của Backend.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Pose(BaseModel):
    """Tọa độ world của CARLA: đơn vị mét, yaw tính bằng độ."""

    x: float
    y: float
    z: float = 0.0
    yaw: float = 0.0


class NeighborLane(BaseModel):
    """Lane bên cạnh một waypoint, như get_left_lane / get_right_lane của CARLA thấy (tương đối theo chiều đi)."""

    road_id: int
    section_id: int = 0
    lane_id: int
    s: float = 0.0
    lane_type: str | None = None
    lane_width: float | None = None  # catalog đồng bộ trước khi Bridge xuất trường này: None


class LaneWaypoint(Pose):
    road_id: int
    section_id: int = 0
    lane_id: int
    s: float = 0.0
    lane_width: float = Field(default=3.5, gt=0)
    is_junction: bool = False
    lane_type: str = "Driving"
    # luật lane của catalog.v2
    junction_id: int | None = None
    lane_change: str | None = None
    left_lane: NeighborLane | None = None
    right_lane: NeighborLane | None = None


class JunctionInfo(BaseModel):
    """Dữ kiện nút giao của catalog.v2 mà lane graph cần (tâm, phạm vi và đường đi của lane không mô hình hóa ở đây)."""

    junction_id: int
    incoming_road_count: int | None = None
    four_way_candidate: bool | None = None


class TopologyEnd(BaseModel):
    road_id: int
    section_id: int = 0
    lane_id: int
    s: float = 0.0


class TopologyLink(BaseModel):
    """Topology bản đồ CARLA: đi tiếp từ lane `start` sẽ vào lane `end`."""

    start: TopologyEnd
    end: TopologyEnd


class Blueprint(BaseModel):
    # Giữ lại các thuộc tính blueprint thêm mà catalog có thể mang: chúng tới LLM cùng các dữ kiện về ego.
    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1, max_length=255)
    base_type: str | None = None
    number_of_wheels: int | None = None
    # Phanh hết cỡ từ 60 km/h đến khi dừng, đo trên CARLA của Bridge (m/s², chỉ ô tô); None: chưa đo.
    max_brake_mps2: float | None = Field(default=None, gt=0)


class RoadSpeed(BaseModel):
    """Giới hạn tốc độ OpenDRIVE của một road từ `from_s` trở đi (đến mục kế tiếp của road đó)."""

    road_id: int
    from_s: float = Field(ge=0)
    max_kmh: float = Field(gt=0)


class LaneRef(BaseModel):
    road_id: int
    section_id: int
    lane_id: int


class CatalogCutInSite(BaseModel):
    """Một vị trí đã kiểm chứng lúc đồng bộ CARLA, trước khi có snapshot ID."""

    site_id: str = Field(min_length=1)
    ego_lane: LaneRef
    motorcycle_lane: LaneRef
    ego_anchor: Pose
    motorcycle_anchor: Pose
    available_length_m: float = Field(gt=0)
    location_tags: list[str] = Field(default_factory=list)
    verification_source: Literal["carla_topology", "manual"]
    ego_s: float | None = Field(default=None, ge=0)
    motorcycle_s: float | None = Field(default=None, ge=0)
    s_direction: Literal[-1, 1] | None = None
    target_side: Literal["left", "right"] | None = None

    @model_validator(mode="after")
    def distinct_lanes(self) -> CatalogCutInSite:
        if self.ego_lane == self.motorcycle_lane:
            raise ValueError("Ego and motorcycle must start in different lanes")
        return self


class CatalogV1(BaseModel):
    format: Literal["scenario-forge.catalog.v1", "scenario-forge.catalog.v2"] = "scenario-forge.catalog.v1"
    carla_version: str = Field(min_length=1, max_length=64)
    map_name: str = Field(min_length=1, max_length=120)
    available_maps: list[str] = Field(default_factory=list)
    opendrive_hash: str | None = None
    vehicles: list[Blueprint] = Field(min_length=1)
    walkers: list[Blueprint] = Field(default_factory=list)
    spawn_points: list[Pose] = Field(min_length=1)
    waypoints: list[LaneWaypoint] = Field(min_length=1)
    weather_presets: list[str] = Field(default_factory=list)
    # None nghĩa là catalog cũ không có chỉ mục vị trí; [] nghĩa là Bridge đã kiểm tra và không tìm thấy vị trí nào.
    cut_in_sites: list[CatalogCutInSite] | None = None
    topology: list[TopologyLink] | None = None
    junctions: list[JunctionInfo] | None = None
    road_speeds: list[RoadSpeed] | None = None
    content_hash: str | None = None

    def speed_limit_kmh(self, road_id: int, s: float) -> float | None:
        """Giới hạn tốc độ OpenDRIVE tại `s` dọc theo road; None khi bản đồ không đặt giới hạn."""
        found = None
        for item in self.road_speeds or []:
            if item.road_id == road_id and item.from_s <= s + 1e-6 and (found is None or item.from_s >= found.from_s):
                found = item
        return found.max_kmh if found else None


class SnapshotRef(BaseModel):
    """Định danh bất biến của catalog mà Backend đã chọn."""

    snapshot_id: int = Field(gt=0)
    map_name: str = Field(min_length=1, max_length=120)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class SelectedSnapshot(BaseModel):
    ref: SnapshotRef
    catalog: CatalogV1

    @model_validator(mode="after")
    def matches_catalog(self) -> SelectedSnapshot:
        if self.ref.map_name != self.catalog.map_name:
            raise ValueError("Snapshot map_name does not match the catalog")
        if self.catalog.content_hash and self.ref.content_hash != self.catalog.content_hash:
            raise ValueError("Snapshot content_hash does not match the catalog")
        return self


class CutInSite(CatalogCutInSite):
    """Một cặp driving lane cùng chiều, kề nhau, đã kiểm chứng.

    Bằng chứng topology thật sự thuộc về bộ tìm vị trí, không thuộc schema này.
    ``available_length_m`` là quãng đường liên tục dùng được cho thao tác.
    """

    snapshot: SnapshotRef
