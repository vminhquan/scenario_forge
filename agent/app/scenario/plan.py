"""The plan of one test case, written by the planner LLM before the composing loop, and what a map can host.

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
from app.scenario.physics import LIMITS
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


def map_facts(graph: LaneGraph, kinds: set[str], presets: list[str]) -> dict:
    """What a map can host, for the planner: vehicle kinds, usable weather, and which roads exist for each lane need."""
    roads: list[str | None] = [None, "straight", "curve", "junction_approach", "intersection_4way_approach"]
    def available(extra: set[str]) -> list[str]:
        return [road or "any" for road in roads if has_location(graph, ({road} if road else set()) | extra)]
    return {
        "vehicle_kinds": sorted(kinds),
        "weather_presets": [name for name in presets if preset(name) is not None],
        "same_lane_roads": available(set()),
        "adjacent_lane_roads": available({"multi_lane"}),
        "adjacent_lane_sides": [side for side in ("left", "right") if has_location(graph, {"multi_lane"}, side)],
    }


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


def case_problems(case: CasePlan, graph: LaneGraph | None, kinds: set[str], presets: list[str],
                  form: dict | None = None) -> list[str]:
    """Facts a case plan gets wrong; [] when every value exists and the map has a place for it."""
    if graph is None:
        return [f"case {case.case_no}: map {case.map_name} không nằm trong các map đã cho."]
    where, problems = f"case {case.case_no} ({case.map_name})", []
    for kind in (case.critical_actor_kind, *case.supporting_actor_kinds):
        if kind not in kinds:
            problems.append(f"{where}: map không có xe loại {kind}; chỉ có {', '.join(sorted(kinds))}.")
    if case.weather_preset not in presets or preset(case.weather_preset) is None:
        usable = [name for name in presets if preset(name) is not None]
        problems.append(f"{where}: weather_preset {case.weather_preset} không dùng được; chọn trong {usable}.")
    tags = case.needed_tags()
    if not has_location(graph, tags, case.side if BEHAVIOURS[case.behaviour].adjacent_lane else None):
        need = ", ".join(sorted(tags)) or "làn xe chạy"
        problems.append(f"{where}: map không có chỗ nào có đồng thời {need}"
                        + (f" với làn kề bên {case.side}" if case.side else "") + ": đổi road/side hoặc map.")
    limits = LIMITS[case.critical_actor_kind]
    if case.behaviour == "overtake_cut_in" and case.ego_speed_kmh >= limits.max_speed_kmh - 5:
        problems.append(f"{where}: {case.critical_actor_kind} tối đa {limits.max_speed_kmh:g} km/h, không vượt được ego "
                        f"{case.ego_speed_kmh:g} km/h: giảm ego_speed_kmh.")
    if not 10 <= case.ego_speed_kmh <= LIMITS["car"].max_speed_kmh:
        problems.append(f"{where}: ego_speed_kmh phải trong [10, {LIMITS['car'].max_speed_kmh:g}].")
    if case.behaviour == "occluded_cut_in" and not {"truck", "bus", "van"} & set(case.supporting_actor_kinds):
        problems.append(f"{where}: occluded_cut_in cần một xe lớn phụ (truck/bus/van) trong supporting_actor_kinds.")
    if case.behaviour == "cut_out_reveal" and not case.supporting_actor_kinds:
        problems.append(f"{where}: cut_out_reveal cần một xe phụ đổi làn để lộ critical.")
    form = form or {}
    allowed = set().union(*(ADVERSARY_KINDS.get(code, {code}) for code in form.get("actor_types") or []))
    if allowed and case.critical_actor_kind not in allowed:
        problems.append(f"{where}: form đã chọn loại tác nhân {sorted(form['actor_types'])}; critical_actor_kind "
                        f"{case.critical_actor_kind} không khớp.")
    codes = form.get("environment_codes") or []
    if codes and not any(environment_matches(code, case.weather_preset, case.lighting) for code in codes):
        problems.append(f"{where}: form đã chọn môi trường {codes}; {case.weather_preset} lúc {case.lighting} không khớp.")
    return problems
