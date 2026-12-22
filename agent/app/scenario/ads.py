"""Where a run with a driving system under test (ADS) starts, so that it still meets the prompt at T0.

A no-brain validation run starts every vehicle already at speed (the lead-in). An ADS starts from standstill and
drives itself, so on CARLA (Bridge, prepare_xosc with an ADS) the XOSC is played differently:

- The ego starts run_up_m(speed) back from where it is at the sync moment, standing, with a route along its lane; it has
  room to get up to the prompt's speed (at ADS_ACCEL_MPS2) and drive ADS_STEADY_S at it before the sync point.
- The sync moment is the plan's earliest action or its hazard (T0), whichever comes first: before it every vehicle
  drives steadily, so the whole scene is a function of where the ego is. Its point on the ego's lane is the gate.
- The ego reaching the gate at the prompt's speed (± tolerance) starts the scenario's timeline: every action runs
  that many seconds after it, as planned. Reaching it at another speed (too slow, or slowed down before it) makes the
  run invalid: the prompt's situation never happened.
- Every other vehicle on a lane keeps pace with the ego until then: it starts `ratio` × the ego's run-up back from
  its own place at the sync moment and drives `ratio` × the ego's speed (ratio = its speed / the ego's), so it is at
  its planned place and speed when the ego reaches the gate. Pedestrians, parked vehicles and the background stand
  where they are.

Positions are CARLA world coordinates on the lane paths the simulation drives.
"""

from __future__ import annotations

from app.catalog.models import Pose
from app.scenario.lanes import LaneGraph, Path
from app.scenario.spec import AdsActorStart, AdsStart, ResolvedAction, ResolvedActor

# How fast an ADS is assumed to get going from standstill (gentle, as a driving system does), and how long it then
# drives steadily at the prompt's speed before the sync point (as the lead-in gives a no-brain run).
ADS_ACCEL_MPS2 = 1.5
ADS_STEADY_S = 4.0
# The route given to the ADS: a point every ROUTE_STEP_M, on past the scenario's end by ROUTE_TAIL_M.
ROUTE_STEP_M = 5.0
ROUTE_TAIL_M = 30.0


def run_up_m(speed_mps: float) -> float:
    return speed_mps * speed_mps / (2 * ADS_ACCEL_MPS2) + speed_mps * ADS_STEADY_S


def sync_s(hazard: float, actions: list[ResolvedAction]) -> float:
    return min([hazard, *(action.at_time_s for action in actions)])


def ads_start(graph: LaneGraph, ego: ResolvedActor, actors: list[ResolvedActor], actions: list[ResolvedAction],
              hazard: float, lead_in_s: float, duration_s: float, tolerance_kmh: float) -> AdsStart | None:
    """None when some lane is too short behind for the run-up (or the ego does not move)."""
    speed = ego.speed_kmh / 3.6
    if speed <= 0:
        return None
    sync = sync_s(hazard, actions)
    back = run_up_m(speed)
    leg = _leg(graph, ego, speed * sync, back, speed * (duration_s - sync) + ROUTE_TAIL_M)
    if leg is None:
        return None
    start, gate, route = leg
    others = {}
    for actor in actors:
        own = actor.speed_kmh / 3.6
        if actor.pose is not None or own <= 0:
            continue
        ratio = own / speed
        found = _leg(graph, actor, own * sync, ratio * back, own * (duration_s - sync) + ROUTE_TAIL_M)
        if found is None:
            return None
        others[actor.id] = AdsActorStart(start=found[0], gate=found[1], ratio=round(ratio, 4), route=found[2])
    return AdsStart(gate=gate, gate_time_s=round(sync + lead_in_s, 3), speed_mps=round(speed, 3),
                    tolerance_mps=round(tolerance_kmh / 3.6, 3), ego=start, route=route, actors=others)


def _leg(graph: LaneGraph, body: ResolvedActor, at: float, back: float, ahead: float) -> tuple[Pose, Pose, list] | None:
    """(start pose `back` metres before `at`, pose at `at`, route from the start to `ahead` past `at`) along the
    body's lane from its planned start; None when the lanes behind are too short."""
    path = graph.path(body.road_id, body.lane_id, body.s, ahead=at + ahead + 1.0, behind=max(back - at, 0.0) + 1.0)
    if path is None or path.origin + at - back < -1e-6:
        return None
    first, gate = path.origin + at - back, path.origin + at
    last = min(gate + ahead, path.length)
    route, d = [], first
    while d < last:
        route.append(_point(path, d))
        d += ROUTE_STEP_M
    route.append(_point(path, last))
    return _pose(path, first), _pose(path, gate), route


def _pose(path: Path, d: float) -> Pose:
    x, y = path.at(d)
    point = path.point_at(d)
    return Pose(x=round(x, 2), y=round(y, 2), z=round(point.z, 2), yaw=round(point.yaw, 2))


def _point(path: Path, d: float) -> list[float]:
    x, y = path.at(d)
    return [round(x, 2), round(y, 2), round(path.point_at(d).z, 2)]
