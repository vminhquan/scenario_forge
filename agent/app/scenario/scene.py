"""Người và xe nằm ngoài các lane chạy xe: chỗ người đi bộ hoặc xe đỗ đứng ở mép đường, và background.

Mép đường là mép ngoài của các lane chạy xe ở một bên hướng đi của ego (app.scenario.lanes.road_edge), đo theo bề
rộng lane thật của bản đồ. Phía ngoài mép là lề hoặc lane đỗ xe (xe có thể đỗ ở đó), vỉa hè, hoặc chỗ bản đồ không
mô tả gì.

Background là đúng những gì mô tả yêu cầu quanh sự cố (CasePlan.parked_vehicles, bystanders), không hơn: xe đỗ ở lề
đường và người đứng trên vỉa hè, quay mặt ra đường. Chúng đứng yên, nằm ngoài các lane của ego, tránh xa giao lộ và
mọi actor của kịch bản, nên không bao giờ tham gia vào sự cố. Lần chạy CARLA mà ego đâm vào một trong số chúng trước
là INVALID (Bridge runner.judge). Chỉ đặt được bao nhiêu thì đặt bấy nhiêu.
"""

from __future__ import annotations

import math
import random

from app.catalog.models import CatalogV1, LaneWaypoint, Pose
from app.scenario.lanes import PARKABLE, LaneGraph
from app.scenario.physics import blueprints, kind_of, size
from app.scenario.plan import CasePlan
from app.scenario.spec import ResolvedActor

# Người đi bộ có thể đứng ở phía ngoài các loại này (None: bản đồ không mô tả gì ở đó, như ở bó vỉa).
WALKABLE = (None, "NONE", "Shoulder", "Parking", "Sidewalk", "Border", "Curb")
PARK_CLEARANCE_M = 0.2  # khoảng hở giữa xe đỗ và lane chạy xe
# Người đi bộ sắp lao qua đường xuất phát cách các lane chạy xe chừng này (quãng run-up của nó, m): ActorSpec.run_up_m
# nếu nằm trong RUN_UP_RANGE_M, không thì RUN_UP_M. Run-up dài hơn cho ego nhiều thời gian hơn (level thấp hơn).
RUN_UP_M = 2.5
RUN_UP_RANGE_M = (0.6, 4.0)
SIDEWALK_M = 1.2  # bystander đứng lùi vào vỉa hè chừng này
ASSUMED_ROADSIDE_M = 2.5  # bề rộng lề hoặc lane đỗ xe khi catalog không cho
# Background dọc đường đi của ego: từ chừng này phía trước điểm xuất phát, tới hết quãng nó chạy trong kịch bản.
FIRST_M, MAX_REACH_M = 8.0, 150.0
PARKED_GAP_M, BYSTANDER_STEP_M = 1.5, 2.5
JUNCTION_CLEAR_M = 5.0
ACTOR_CLEAR_M = 2.0
# Không đặt xe đỗ background ở phía của người đi bộ chính trong quãng này trước nó: case mới quyết định nó có bị
# che khuất hay không.
CROSSING_CLEAR_M = 15.0


def lateral(graph: LaneGraph, point: LaneWaypoint, side: str, what: str, width: float = 0.0,
            run_up: float | None = None) -> float | None:
    """Khoảng cách ngang từ tâm lane của `point` tới chỗ `what` (pedestrian, parked, bystander) đứng ở phía `side`
    (người đi bộ đứng cách mép `run_up` mét). None khi mép đó không chứa được nó."""
    edge, beyond, beyond_width = graph.road_edge(point, side)
    if what == "parked":
        if not graph.can_park(point, side):
            return None
        return edge + max(width / 2 + PARK_CLEARANCE_M, (beyond_width or 0.0) / 2)
    if beyond not in WALKABLE:
        return None
    if what == "pedestrian":
        return edge + min(max(run_up if run_up is not None else RUN_UP_M, RUN_UP_RANGE_M[0]), RUN_UP_RANGE_M[1])
    return edge + ((beyond_width or ASSUMED_ROADSIDE_M) if beyond in PARKABLE else 0.0) + SIDEWALK_M


def pose(point: LaneWaypoint, side: str, offset: float, *, across: bool) -> Pose:
    """Cách `point` `offset` mét về phía `side` (CARLA: bên phải của yaw là (-sin, cos)). Quay mặt dọc theo lane,
    hoặc quay ngang về phía mặt đường."""
    yaw = math.radians(point.yaw)
    sign = 1.0 if side == "right" else -1.0
    heading = point.yaw + ((-90.0 if side == "right" else 90.0) if across else 0.0)
    return Pose(x=round(point.x - math.sin(yaw) * offset * sign, 2), y=round(point.y + math.cos(yaw) * offset * sign, 2),
                z=point.z, yaw=round((heading + 180.0) % 360.0 - 180.0, 2))


def background(plan: CasePlan, graph: LaneGraph, catalog: CatalogV1, ego: ResolvedActor, actors: list[ResolvedActor],
               duration_s: float, seed: int | str) -> list[ResolvedActor]:
    if not plan.parked_vehicles and not plan.bystanders:
        return []
    reach = min(MAX_REACH_M, ego.speed_kmh / 3.6 * duration_s + 20.0)
    way = graph.path(ego.road_id, ego.lane_id, ego.s, ahead=reach + 10.0)
    if way is None:
        return []
    rng = random.Random(f"{seed}:{plan.case_no}:background")
    known = blueprints(catalog)
    cars = sorted(item.id for item in catalog.vehicles if kind_of(item) == "car")
    walkers = sorted(item.id for item in catalog.walkers)
    # Các chỗ đã có người/xe dọc đường đi của ego: (side, hoặc None với actor trên lane; ds; nửa chiều dài; có phải
    # người đi bộ băng qua đường không).
    taken = []
    for actor in actors:
        found = graph.locate(actor.road_id, actor.lane_id, actor.s)
        x, y = (actor.pose.x, actor.pose.y) if actor.pose else (found.point.x, found.point.y) if found else way.at(way.origin)
        taken.append((actor.road_edge, way.project(x, y)[0] - way.origin, actor.length_m / 2, actor.kind == "pedestrian"))

    def clear(side: str, ds: float, half: float, parked: bool) -> bool:
        if way.first_junction(way.origin + ds - half - JUNCTION_CLEAR_M, way.origin + ds + half + JUNCTION_CLEAR_M) is not None:
            return False
        for other_side, other_ds, other_half, crossing in taken:
            if other_side not in (None, side) and not crossing:
                continue
            if abs(ds - other_ds) < half + other_half + ACTOR_CLEAR_M:
                return False
            if parked and crossing and other_side == side and other_ds - CROSSING_CLEAR_M <= ds <= other_ds:
                return False
        return True

    placed: list[ResolvedActor] = []

    def add(name: str, blueprint: str, kind: str, side: str, ds: float, offset: float, *, across: bool) -> None:
        point = way.point_at(way.origin + ds)
        length, width, height = size(known[blueprint], kind)
        placed.append(ResolvedActor(id=name, blueprint_id=blueprint, kind=kind, length_m=length, width_m=width,
                                    height_m=height, road_id=point.road_id, lane_id=point.lane_id, s=point.s, speed_kmh=0.0,
                                    pose=pose(point, side, offset, across=across), road_edge=side))
        taken.append((side, ds, max(length, width) / 2, False))

    count = 0
    for side in ("right", "left"):
        ds = FIRST_M
        while cars and count < plan.parked_vehicles and ds <= reach:
            blueprint = rng.choice(cars)
            length, width, _ = size(known[blueprint], "car")
            offset = lateral(graph, way.point_at(way.origin + ds), side, "parked", width)
            if offset is not None and clear(side, ds, length / 2, True):
                count += 1
                add(f"parked{count}", blueprint, "car", side, ds, offset, across=False)
                ds += length + PARKED_GAP_M
            else:
                ds += 2.0
    count, ds = 0, FIRST_M
    while walkers and count < plan.bystanders and ds <= reach:
        for side in ("right", "left"):
            offset = lateral(graph, way.point_at(way.origin + ds), side, "bystander")
            if count < plan.bystanders and offset is not None and clear(side, ds, 0.5, False):
                count += 1
                add(f"bystander{count}", rng.choice(walkers), "pedestrian", side, ds, offset, across=True)
        ds += BYSTANDER_STEP_M
    return placed

