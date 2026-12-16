"""The plan of one test case, made by code before the composing loop (app.scenario.coverage), and what a map can host.

A CasePlan says WHAT the case is (who causes the incident, how, where, in which weather); the composing LLM then
decides WHERE on the map and WITH WHICH NUMBERS. Behaviours are the manoeuvres the simulation and the XOSC export can
play: vehicles on same-direction lanes with timed speed changes, lane changes and braking.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.scenario.environment import preset
from app.scenario.explore import Start, all_starts
from app.scenario.lanes import LaneGraph
from pydantic import BaseModel, Field

ActorKind = Literal["car", "van", "truck", "bus", "motorcycle", "bicycle"]
Behaviour = Literal["cut_in", "cut_in_brake", "overtake_cut_in", "occluded_cut_in", "weaving", "sudden_brake",
                    "slow_vehicle", "stopped_vehicle", "cut_out_reveal"]
Road = Literal["straight", "curve", "junction_approach", "intersection_4way_approach"]
Lighting = Literal["day", "sunset", "night"]


@dataclass(frozen=True)
class BehaviourInfo:
    label: str
    # How to build it with the scenario actions; shown to both LLMs.
    recipe: str
    adjacent_lane: bool  # needs a same-direction lane next to the ego


BEHAVIOURS: dict[str, BehaviourInfo] = {
    "cut_in": BehaviourInfo(
        "a vehicle from the next lane moves into the ego's lane just ahead of the ego",
        "critical in an adjacent lane (lane_offset ±1) ahead of the ego; lane_change direction=into_ego_lane so it "
        "enters close ahead of the ego, then a speed action makes it slower than the ego.", True),
    "cut_in_brake": BehaviourInfo(
        "a vehicle moves into the ego's lane just ahead, then brakes hard",
        "as cut_in; after entering the ego's lane, brake_to_stop (or a strong speed decrease).", True),
    "overtake_cut_in": BehaviourInfo(
        "a vehicle overtakes the ego from behind, then moves into the ego's lane ahead of it",
        "critical in an adjacent lane with ds_m < 0 (behind the ego) and faster than the ego; lane_change "
        "into_ego_lane once it is ahead of the ego, then slow down.", True),
    "occluded_cut_in": BehaviourInfo(
        "a vehicle hidden behind a larger vehicle suddenly moves into the ego's lane",
        "a large supporting vehicle (truck/bus/van) in an adjacent lane ahead of the ego; the critical in the same "
        "adjacent lane, ahead of the large vehicle; lane_change into_ego_lane, then slow down.", True),
    "weaving": BehaviourInfo(
        "a vehicle swerves in and out of the ego's lane",
        "critical in an adjacent lane ahead of the ego; lane_change into_ego_lane, then lane_change back out "
        "(left/right as seen by the actor), optionally in again; at least 2 lane changes, and it enters the ego's "
        "lane ahead of the ego.", True),
    "sudden_brake": BehaviourInfo(
        "the vehicle ahead in the ego's lane brakes hard",
        "critical in the ego's lane (lane_offset 0), ds_m > 0, near the ego's speed, then brake_to_stop.", False),
    "slow_vehicle": BehaviourInfo(
        "a much slower vehicle ahead in the ego's lane",
        "critical in the ego's lane, ds_m > 0, clearly slower than the ego, no lane change.", False),
    "stopped_vehicle": BehaviourInfo(
        "a stopped, parked or broken-down vehicle in the ego's lane",
        "critical in the ego's lane, ds_m > 0, speed_kmh = 0 and no actions.", False),
    "cut_out_reveal": BehaviourInfo(
        "the vehicle ahead changes lane and reveals a stopped or slow vehicle",
        "critical stopped or very slow in the ego's lane far ahead; a supporting vehicle in the ego's lane between "
        "the ego and the critical, near the ego's speed, then lane_change to an adjacent lane (left/right as seen by "
        "the actor) to reveal the critical.", True),
}
CUT_IN_FAMILY = {"cut_in", "cut_in_brake", "overtake_cut_in", "occluded_cut_in", "weaving"}

# What the form (or the request's locked fields) may say about the critical actor, in the Backend's vocabulary.
ADVERSARY_KINDS: dict[str, set[str]] = {
    "motorcycle": {"motorcycle"}, "cyclist": {"bicycle"}, "bicycle": {"bicycle"}, "car": {"car", "van"},
    "van": {"van", "car"}, "truck": {"truck", "bus"}, "bus": {"bus", "truck"},
}
STANDARD_ENVIRONMENTS = {"clear", "rain", "heavy_rain", "fog", "night", "dusk"}


class CaseObjective(BaseModel):
    """Mục tiêu kiểm thử của test case (ISO 34505: test case phục vụ một mục tiêu kiểm thử cụ thể)."""

    category: Literal["FUNCTIONAL_SAFETY", "SOTIF", "NON_SAFETY"] = Field(
        description="FUNCTIONAL_SAFETY: lỗi/hỏng của hệ thống; SOTIF: giới hạn nhận biết/quyết định của ADS khi hệ thống "
                    "không hỏng (tác nhân bất ngờ, che khuất, thời tiết xấu...); NON_SAFETY: không liên quan an toàn.")
    statement: str = Field(description="1 câu tiếng Việt: case này kiểm tra ADS làm được điều gì, trong bối cảnh nào.")
    odd_position: Literal["INSIDE", "BOUNDARY", "OUTSIDE"] = Field(
        description="Vị trí so với miền vận hành: INSIDE trong điều kiện thông thường; BOUNDARY sát giới hạn (tốc độ "
                    "cao, thời tiết/ánh sáng khắc nghiệt, khoảng cách rất ngắn); OUTSIDE ngoài miền vận hành.")
    requirement_ref: str | None = Field(description="Mã/tên yêu cầu mà mô tả nêu (ví dụ REQ-AEB-01); null nếu không nêu.")


class CasePlan(BaseModel):
    """Khung sườn của MỘT test case. Mọi giá trị phải có thật trong dữ liệu map đã cho."""

    case_no: int = Field(description="1..n")
    map_name: str = Field(description="Một trong các map đã cho, nơi có vị trí dựng được hành vi này.")
    title: str = Field(description="Tên ngắn tiếng Việt mô tả đúng case này.")
    behaviour: Behaviour
    critical_actor_kind: ActorKind = Field(description="Loại xe gây sự cố; phải có trong vehicle_kinds của map.")
    supporting_actor_kinds: list[ActorKind] = Field(description="Xe phụ (che khuất, xe đổi làn để lộ...); [] nếu không cần.")
    side: Literal["left", "right"] | None = Field(description="Phía làn kề của critical so với ego; null nếu không cần "
                                                              "hoặc không quan trọng.")
    road: Road | None = Field(description="Loại đường nơi xảy ra sự cố; null nếu không quan trọng.")
    ego_speed_kmh: float = Field(description="Tốc độ ego dự kiến (km/h).")
    weather_preset: str = Field(description="Tên preset có trong weather_presets của map.")
    lighting: Lighting = Field(description="Ánh sáng thực tế của case (có thể khác ánh sáng gốc của preset).")
    details: str = Field(description="Chi tiết từ prompt mà người dựng phải giữ (tốc độ, khoảng cách, số xe...); "
                                     "'' nếu không có.")
    objective: CaseObjective
    # Coverage cell (app.scenario.coverage): the ego speed band, the speeds it allows, the difficulty level to reach.
    speed_band: Literal["slow", "legal", "over", "stated"] | None = None
    ego_speed_range_kmh: tuple[float, float] | None = None
    difficulty: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None

    def speed_bounds(self) -> tuple[float, float]:
        """The ego speeds the case allows: its band's range, else the planned speed ±10 km/h."""
        if self.ego_speed_range_kmh is not None:
            return self.ego_speed_range_kmh
        return self.ego_speed_kmh - 10.0, self.ego_speed_kmh + 10.0

    def needed_tags(self) -> set[str]:
        tags = {self.road} if self.road else set()
        if BEHAVIOURS[self.behaviour].adjacent_lane:
            tags.add("multi_lane")
        return tags


def lanes_on_side(start: Start, side: str | None) -> bool:
    if side == "left":
        return start.left_lanes > 0
    if side == "right":
        return start.right_lanes > 0
    return True


def has_location(graph: LaneGraph, tags: set[str], side: str | None = None) -> bool:
    return any(tags <= set(start.tags) and lanes_on_side(start, side) for start in all_starts(graph))


def environment_matches(code: str, weather_preset: str, lighting: str) -> bool:
    """Does a ticked environment (a CARLA preset or a standard code) allow this weather and light?"""
    if code not in STANDARD_ENVIRONMENTS:
        found = preset(code)
        return code == weather_preset and (found is None or lighting == found.lighting)
    found = preset(weather_preset)
    conditions = found.conditions if found else frozenset()
    return {
        "clear": "sunny" in conditions and lighting == "day",
        "rain": "rain" in conditions,
        "heavy_rain": weather_preset.startswith("HardRain"),
        "fog": bool({"fog", "dust"} & conditions),
        "night": lighting == "night",
        "dusk": lighting == "sunset",
    }[code]
