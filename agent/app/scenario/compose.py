"""Cấu trúc mặc định cho một case plan, dùng khi LLM soạn kịch bản đã hết số lần thử.

Recipe của từng behaviour (app.scenario.plan.BEHAVIOURS) được viết thành actor và action, với các con số ước chừng.
Sau đó solver tìm những con số qua được các bước kiểm tra, tại từng chỗ trên map có đủ thứ plan cần. Plan giữ nguyên
(loại actor, behaviour, side, road, tốc độ ego, thời tiết): chỉ có việc ai đứng ở đâu và khi nào di chuyển là do
module này viết thay cho LLM.
"""

from __future__ import annotations

import math
import random
import time
from collections.abc import Iterator

from app.catalog.models import SelectedSnapshot
from app.contracts import GenerationRequest
from app.scenario.lanes import LaneGraph
from app.scenario.physics import LANE_WIDTH_M, LIMITS, blueprints, kind_of
from app.scenario.plan import BEHAVIOURS, PEDESTRIAN_BEHAVIOURS, CasePlan
from app.scenario.solve import describe_changes, search, sites, Context
from app.scenario.spec import ActionSpec, ActorSpec, EgoSpec, ScenarioSpec, StartLane

TIME_LIMIT_S = 40.0
MAX_SITES = 8
SITE_EVALUATIONS = 300


def _action(actor: str, at: float, kind: str, **values) -> ActionSpec:
    return ActionSpec.model_validate({"actor": actor, "at_time_s": at, "type": kind, "target_speed_kmh": None,
                                      "acceleration_mps2": None, "direction": None, "duration_s": None, **values})


def _lane_change_s(kind: str) -> float:
    return math.ceil(LANE_WIDTH_M / LIMITS[kind].max_lateral_mps * 13) / 10  # dài hơn mức ngắn nhất 30 %


def structure(plan: CasePlan, request: GenerationRequest, snapshot: SelectedSnapshot, start: StartLane, side: int,
              rng: random.Random) -> ScenarioSpec | None:
    """Behaviour của plan dưới dạng actor và action tại `start`. `side` là lane bên cạnh được dùng (+1 trái, -1 phải),
    hoặc mép đường nơi người đi bộ đứng."""
    by_kind: dict[str, list[str]] = {}
    for blueprint in sorted(blueprints(snapshot.catalog).values(), key=lambda item: item.id):
        if (kind := kind_of(blueprint)) is not None:
            by_kind.setdefault(kind, []).append(blueprint.id)
    if not by_kind.get(plan.critical_actor_kind) or not by_kind.get("car"):
        return None
    ego_kmh = plan.ego_speed_kmh
    kind = plan.critical_actor_kind
    top = LIMITS[kind].max_speed_kmh
    critical = f"{kind}1"
    change = _lane_change_s(kind)
    actors: list[ActorSpec] = []
    actions: list[ActionSpec] = []
    supports = list(plan.supporting_actor_kinds)

    def add(name: str, actor_kind: str, lane_offset: int, ds: float, kmh: float, road_edge: str | None = None) -> None:
        actors.append(ActorSpec(id=name, blueprint_id=rng.choice(by_kind[actor_kind]), lane_offset=lane_offset,
                                ds_m=ds, speed_kmh=round(min(max(kmh, 0.0), LIMITS[actor_kind].max_speed_kmh)),
                                road_edge=road_edge))

    def take(*kinds: str) -> str | None:
        found = next((item for item in supports if item in kinds), None)
        if found is not None:
            supports.remove(found)
        return found

    behaviour, duration = plan.behaviour, 12.0
    if behaviour in ("cut_in", "cut_in_brake", "weaving"):
        add(critical, kind, side, 12.0, ego_kmh)
        actions.append(_action(critical, 2.0, "lane_change", direction="into_ego_lane", duration_s=change))
        if behaviour == "cut_in_brake":
            actions.append(_action(critical, 2.0 + change, "brake_to_stop", acceleration_mps2=min(6.0, LIMITS[kind].max_decel_mps2)))
        else:
            actions.append(_action(critical, 2.0 + change, "speed", target_speed_kmh=round(ego_kmh * 0.5),
                                   acceleration_mps2=3.0))
        if behaviour == "weaving":
            actions.append(_action(critical, 2.0 + 2 * change + 1.0, "lane_change",
                                   direction="left" if side > 0 else "right", duration_s=change))
    elif behaviour == "overtake_cut_in":
        add(critical, kind, side, -12.0, min(ego_kmh + 25, top - 5))
        actions.append(_action(critical, 4.0, "lane_change", direction="into_ego_lane", duration_s=change))
        actions.append(_action(critical, 4.0 + change, "speed", target_speed_kmh=round(ego_kmh * 0.6), acceleration_mps2=4.0))
    elif behaviour == "occluded_cut_in":
        big = take("truck", "bus", "van")
        if big is None or not by_kind.get(big):
            return None
        add(f"{big}2", big, side, 14.0, ego_kmh * 0.85)
        add(critical, kind, side, 28.0, ego_kmh * 0.85)
        actions.append(_action(critical, 2.5, "lane_change", direction="into_ego_lane", duration_s=change))
        actions.append(_action(critical, 2.5 + change, "speed", target_speed_kmh=round(ego_kmh * 0.4), acceleration_mps2=4.0))
    elif behaviour == "sudden_brake":
        add(critical, kind, 0, 20.0, ego_kmh)
        actions.append(_action(critical, 2.0, "brake_to_stop", acceleration_mps2=min(7.0, LIMITS[kind].max_decel_mps2)))
    elif behaviour == "slow_vehicle":
        add(critical, kind, 0, 35.0, ego_kmh * 0.35)
    elif behaviour == "stopped_vehicle":
        add(critical, kind, 0, 45.0, 0.0)
    elif behaviour == "cut_out_reveal":
        lead = take(*supports) or "car"
        if not by_kind.get(lead):
            return None
        add(critical, kind, 0, 60.0, 0.0)
        add(f"{lead}2", lead, 0, 18.0, ego_kmh)
        actions.append(_action(f"{lead}2", 2.0, "lane_change", direction="left" if side > 0 else "right",
                               duration_s=_lane_change_s(lead)))
        duration = 14.0
    elif behaviour in PEDESTRIAN_BEHAVIOURS:
        edge, ds = "left" if side > 0 else "right", 30.0
        if behaviour == "occluded_pedestrian":
            parked = take("car", "van", "truck", "bus") or "car"
            if not by_kind.get(parked):
                return None
            add(f"{parked}2", parked, 0, ds, 0.0, road_edge=edge)
            ds += LIMITS[parked].length_m / 2 + 1.0  # ngay phía trước đầu xe đỗ
        add(critical, kind, 0, ds, 0.0, road_edge=edge)
        actions.append(_action(critical, 2.0, "speed", target_speed_kmh=plan.critical_speed_kmh or 10.0))
    else:
        return None
    # Các xe phụ mà plan vẫn còn liệt kê: đặt ở lane bên cạnh phía kia nếu có, lùi dần về phía sau.
    for number, extra in enumerate(supports, start=len(actors) + 1):
        if not by_kind.get(extra):
            return None
        add(f"{extra}{number}", extra, -side if BEHAVIOURS[behaviour].adjacent_lane else side, -30.0 - 12.0 * number,
            ego_kmh * 0.8)
    ego_locked = request.ego_blueprint_id
    return ScenarioSpec(
        map_name=plan.map_name, title=plan.title,
        ego=EgoSpec(blueprint_id=None if ego_locked else by_kind["car"][0], start=start, speed_kmh=ego_kmh),
        actors=actors, actions=actions, critical_actor=critical, duration_s=duration)


def _sides(plan: CasePlan, graph: LaneGraph, start: StartLane) -> list[int]:
    found = graph.locate(start.road_id, start.lane_id, start.s)
    if found is None:
        return []
    if plan.behaviour in PEDESTRIAN_BEHAVIOURS:
        return [1 if plan.side == "left" else -1]
    have = [offset for offset, name in ((-1, "right"), (1, "left")) if graph.neighbor(found.point, name) is not None]
    if plan.side:
        wanted = 1 if plan.side == "left" else -1
        return [wanted] if wanted in have else []
    return have or ([] if BEHAVIOURS[plan.behaviour].adjacent_lane or plan.behaviour == "cut_out_reveal" else [-1])


def compose(request: GenerationRequest, snapshot: SelectedSnapshot, graph: LaneGraph, *,
            time_limit_s: float = TIME_LIMIT_S) -> Iterator[tuple[ScenarioSpec, list[str]]]:
    """Các kịch bản hợp lệ theo cấu trúc mặc định của plan, mỗi chỗ một kịch bản, tốt nhất trước: (spec, những gì đã
    quyết định)."""
    plan = request.case_plan
    ctx = Context(request, snapshot, graph, time.perf_counter() + time_limit_s)
    rng = random.Random(f"{request.seed}:{plan.case_no}:{plan.behaviour}")
    tried = 0
    for start in sites(plan, graph, request.seed):
        if ctx.out_of_time() or tried >= MAX_SITES:
            return
        for side in _sides(plan, graph, start):
            base = structure(plan, request, snapshot, start, side, rng)
            if base is None:
                return
            tried += 1
            found = search(base, ctx, rng, budget=SITE_EVALUATIONS)
            if found.cost == 0:
                yield found.spec, [f"hệ thống tự dựng theo case_plan ({plan.behaviour}) tại road {start.road_id}, lane "
                                   f"{start.lane_id}, s {start.s:g}", *describe_changes(base, found.spec)]
                break
