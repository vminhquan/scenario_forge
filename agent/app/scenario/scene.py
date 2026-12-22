"""Road users off the driving lanes: where a pedestrian or a parked vehicle stands at a road edge, and the background.

A road edge is the outer edge of the driving lanes on one side of the ego's travel (app.scenario.lanes.road_edge),
measured from the real lane widths of the map. Beyond it: a shoulder or parking lane (a vehicle can park there), a
pavement, or nothing the map describes.

The background is what the description asks for around the incident (CasePlan.parked_vehicles, bystanders) and
nothing more: vehicles parked at the roadside and people standing on the pavement, facing the road. They are static,
off the ego's lanes, clear of junctions and of every scenario actor, so they never take part in the incident; a CARLA
run where the ego hits one first is INVALID (Bridge runner.judge). Only as many as fit are placed.
"""

from __future__ import annotations

import math
import random

from app.catalog.models import CatalogV1, LaneWaypoint, Pose
from app.scenario.lanes import PARKABLE, LaneGraph
from app.scenario.physics import blueprints, kind_of, size
from app.scenario.plan import CasePlan
from app.scenario.spec import ResolvedActor

# Beyond these a pedestrian can stand (None: the map describes nothing there, as at a kerb).
WALKABLE = (None, "NONE", "Shoulder", "Parking", "Sidewalk", "Border", "Curb")
PARK_CLEARANCE_M = 0.2  # between a parked vehicle and the driving lane
# A pedestrian about to dash across starts this far beyond the driving lanes (its run-up, m): ActorSpec.run_up_m
# within RUN_UP_RANGE_M, else RUN_UP_M. A longer run-up gives the ego more time (a lower level).
RUN_UP_M = 2.5
RUN_UP_RANGE_M = (0.6, 4.0)
SIDEWALK_M = 1.2  # bystanders stand this far onto the pavement
ASSUMED_ROADSIDE_M = 2.5  # width of a shoulder or parking lane the catalog does not give
# Background along the ego's way: from this far ahead of its start, up to what it drives in the scenario.
FIRST_M, MAX_REACH_M = 8.0, 150.0
PARKED_GAP_M, BYSTANDER_STEP_M = 1.5, 2.5
JUNCTION_CLEAR_M = 5.0
ACTOR_CLEAR_M = 2.0
# No parked background on the critical pedestrian's side this far before it: the case says whether it is hidden.
CROSSING_CLEAR_M = 15.0


def lateral(graph: LaneGraph, point: LaneWaypoint, side: str, what: str, width: float = 0.0,
            run_up: float | None = None) -> float | None:
    """Sideways distance from the centre of `point`'s lane at which `what` (pedestrian, parked, bystander) stands on
    `side` (a pedestrian `run_up` metres beyond the edge); None when that edge cannot host it."""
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
    """`offset` metres to `side` of `point` (CARLA: the right of yaw is (-sin, cos)); facing along the lane, or across
    it towards the road."""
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
    # Spots taken along the ego's way: (side or None for a lane actor, ds, half length).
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

