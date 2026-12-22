"""Did a CARLA run play the checked scenario as planned? Measured on the run's trace.v1 at the hazard moment (T0).

As in Euro NCAP, a run counts only while the vehicles keep their planned speeds and gaps up to T0: the ego's mean
speed over the second before T0, and at T0 the critical actor's speed along the ego's heading and its gap from the
ego's front to its rear
along the road the ego then drives (a straight line along its heading cuts a bend short). Off by more than the
tolerances, the run is no evidence about this scenario either way.

A pedestrian walks across the ego's way from T0 on: its own speed counts, the highest over the second after T0 (the
walker gets going over a few frames).

Trace times start at the recorder's first sample, a little before ScenarioRunner's first tick: the scenario starts at
the first sample where the ego drives at least START_SHARE of its planned speed (its controller sets it at once).
When the recorder starts late, the ego already driving at that sample, the start is moved back by the time it took to
get there from its planned spawn.
"""

from __future__ import annotations

import base64
import gzip
import json
import math
from typing import Any

from app.scenario.check import HAZARD_GAP_TOLERANCE_M, HAZARD_SPEED_TOLERANCE_KMH
from app.scenario.physics import WALKER_ACCEL_MPS2
from app.scenario.spec import ScenarioPlan

EGO_WINDOW_S = 1.0
START_SHARE = 0.9
# A pedestrian must be hit by the ego's front: its centre at most this far behind the ego's front bumper.
FRONT_HIT_M = 1.0


def unpack(packed_b64: str | None) -> dict[str, Any] | None:
    if not packed_b64:
        return None
    try:
        return json.loads(gzip.decompress(base64.b64decode(packed_b64)))
    except (ValueError, OSError):
        return None


def deviations(plan: ScenarioPlan, trace: dict[str, Any]) -> list[str] | None:
    """What the run did differently from the plan up to T0 ([] when nothing); None when the trace cannot tell."""
    actors = trace.get("actors") or {}
    frames = trace.get("frames") or []
    ego = next((key for key, item in actors.items() if item.get("role") in ("hero", "ego", "ego_vehicle")), None)
    critical = next((key for key, item in actors.items() if item.get("role") == plan.critical_actor), None)
    hazard = plan.metrics.get("hazard_s")
    if ego is None or critical is None or not isinstance(hazard, (int, float)) or not frames:
        return None
    rows = [({str(row[0]): row for row in frame.get("a") or []}, float(frame["t"])) for frame in frames]
    planned = plan.ego.speed_kmh
    start = next((t for found, t in rows if ego in found and found[ego][4] * 3.6 >= START_SHARE * planned), None)
    if start is None:
        return [f"ego không đạt {START_SHARE:.0%} tốc độ kế hoạch ({planned:g} km/h) lúc nào"]
    start -= _late_recorder_s(plan, rows, ego, start)
    t0 = start + hazard + plan.lead_in_s
    problems = []
    window = [found[ego][4] * 3.6 for found, t in rows if t0 - EGO_WINDOW_S <= t <= t0 and ego in found]
    if window:
        mean = sum(window) / len(window)
        if abs(mean - planned) > HAZARD_SPEED_TOLERANCE_KMH:
            problems.append(f"ego chạy trung bình {mean:.1f} km/h trong {EGO_WINDOW_S:g} s trước T0, kế hoạch {planned:g} "
                            f"km/h (±{HAZARD_SPEED_TOLERANCE_KMH:g})")
    both = [index for index, (found, _) in enumerate(rows) if ego in found and critical in found]
    if not both:
        return problems
    at_t0 = min(both, key=lambda index: abs(rows[index][1] - t0))
    _, cx, cy, cyaw, cspeed = rows[at_t0][0][critical]
    gap, way_yaw = _along_ego_path([found[ego] for found, _ in rows[at_t0:] if ego in found], cx, cy)
    walker = next((item.kind for item in plan.actors if item.id == plan.critical_actor), None) == "pedestrian"
    if walker:
        cspeed = max((found[critical][4] for found, t in rows if t0 <= t <= t0 + EGO_WINDOW_S and critical in found),
                     default=cspeed)
    else:
        # As planned: its speed along the ego's way where it is (a lane change turns part of it sideways).
        cspeed *= math.cos(math.radians(cyaw - way_yaw))
    gap -= (float(actors[ego].get("length") or 0) + float(actors[critical].get("length") or 0)) / 2
    want_gap = plan.metrics.get("hazard_gap_m")
    if isinstance(want_gap, (int, float)) and abs(gap - want_gap) > HAZARD_GAP_TOLERANCE_M:
        problems.append(f"tại T0 đuôi {plan.critical_actor} cách đầu ego {gap:.1f} m, kế hoạch {want_gap:g} m "
                        f"(±{HAZARD_GAP_TOLERANCE_M:g}){_gap_parts(plan, rows, ego, critical, start, t0)}")
    if walker:
        problems += _front_hit(trace, rows, ego, critical, float(actors[ego].get("length") or 0), t0, plan)
    want_speed = plan.metrics.get("hazard_critical_kmh")
    if isinstance(want_speed, (int, float)) and abs(cspeed * 3.6 - want_speed) > HAZARD_SPEED_TOLERANCE_KMH:
        problems.append(f"tại T0 {plan.critical_actor} chạy {cspeed * 3.6:.1f} km/h, kế hoạch {want_speed:g} km/h "
                        f"(±{HAZARD_SPEED_TOLERANCE_KMH:g})")
    return problems


def _late_recorder_s(plan: ScenarioPlan, rows, ego: str, start: float) -> float:
    """How long the ego had already driven at its speed when the recorder's first sample came: the distance from its
    planned spawn along its heading at that sample, over its speed (0 when it was still standing there). Seen on
    CARLA at 100 Hz: 1.0-4.3 m, so T0 came 0.06-0.26 s late and the ego looked up to 1.4 m closer to a slower actor."""
    spawn = plan.start_poses.get(plan.ego.id)
    first = next(((found[ego], t) for found, t in rows if ego in found), None)
    if spawn is None or first is None or first[1] != start or plan.ego.speed_kmh <= 0:
        return 0.0
    yaw = math.radians(spawn.yaw)
    along = (first[0][1] - spawn.x) * math.cos(yaw) + (first[0][2] - spawn.y) * math.sin(yaw)
    return max(along, 0.0) / (plan.ego.speed_kmh / 3.6)


def _front_hit(trace: dict[str, Any], rows, ego: str, critical: str, ego_length: float, t0: float,
               plan: ScenarioPlan) -> list[str]:
    """A pedestrian hit anywhere but the ego's front (the ego already alongside when it steps in) is no corner case:
    where it was along the ego at the ego's first contact with it, and how far it had walked in the second after T0."""
    hit = next((float(event["t"]) for event in trace.get("events") or []
                if event.get("type") == "collision" and str(event.get("other")) == critical), None)
    if hit is None:
        return []
    found = min(rows, key=lambda row: abs(row[1] - hit))[0]
    if ego not in found or critical not in found:
        return []
    _, ex, ey, eyaw, _ = found[ego]
    _, cx, cy, _, _ = found[critical]
    ahead = (cx - ex) * math.cos(math.radians(eyaw)) + (cy - ey) * math.sin(math.radians(eyaw))
    behind = ego_length / 2 - ahead
    if behind <= FRONT_HIT_M:
        return []
    start = next(((row[0][critical][1], row[0][critical][2]) for row in rows if row[1] >= t0 and critical in row[0]), None)
    end = next(((row[0][critical][1], row[0][critical][2]) for row in rows if row[1] >= t0 + EGO_WINDOW_S
                and critical in row[0]), None)
    walked = math.hypot(end[0] - start[0], end[1] - start[1]) if start and end else None
    # As planned: from standing at T0, up to its speed at WALKER_ACCEL_MPS2.
    run = (plan.metrics.get("hazard_critical_kmh") or 0) / 3.6
    ramp = min(run / WALKER_ACCEL_MPS2, EGO_WINDOW_S)
    planned = WALKER_ACCEL_MPS2 * ramp ** 2 / 2 + run * (EGO_WINDOW_S - ramp)
    detail = f"; trong {EGO_WINDOW_S:g} s sau T0 đi được {walked:.1f} m, kế hoạch {planned:.1f} m" if walked is not None else ""
    return [f"{plan.critical_actor} chạm ego cách đầu xe {behind:.1f} m (hông hoặc đuôi xe), không phải đầu xe{detail}"]


def _gap_parts(plan: ScenarioPlan, rows, ego: str, critical: str, start: float, t0: float) -> str:
    """Where an off gap comes from: how far the ego drove from the scenario start to T0 against the plan, and for an
    actor placed at a world pose (road edge), where it first appeared against that pose, along and across the ego's
    heading."""
    driven = [found[ego] for found, t in rows if start <= t <= t0 and ego in found]
    planned = plan.ego.speed_kmh / 3.6 * (t0 - start)
    actual = sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(driven, driven[1:]))
    before = [found[ego] for found, t in rows if t <= start and ego in found]
    early = sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(before, before[1:]))
    parts = [f"ego chạy {actual:.1f} m từ lúc bắt đầu tới T0, kế hoạch {planned:.1f} m; trước lúc bắt đầu (chưa đạt "
             f"{START_SHARE:.0%} tốc độ) đã chạy {early:.1f} m"]
    spawn = plan.start_poses.get(plan.ego.id)
    first_ego = next((found[ego] for found, _ in rows if ego in found), None)
    if spawn is not None and first_ego is not None:
        yaw = math.radians(spawn.yaw)
        dx, dy = first_ego[1] - spawn.x, first_ego[2] - spawn.y
        parts.append(f"ego xuất hiện lệch {dx * math.cos(yaw) + dy * math.sin(yaw):+.1f} m dọc, "
                     f"{-dx * math.sin(yaw) + dy * math.cos(yaw):+.1f} m ngang so với vị trí xuất phát kế hoạch")
    pose = next((item.pose for item in plan.actors if item.id == plan.critical_actor), None)
    first = next((found[critical] for found, _ in rows if critical in found), None)
    if pose is not None and first is not None and driven:
        yaw = math.radians(driven[-1][3])
        dx, dy = first[1] - pose.x, first[2] - pose.y
        parts.append(f"{plan.critical_actor} xuất hiện lệch {dx * math.cos(yaw) + dy * math.sin(yaw):+.1f} m dọc, "
                     f"{-dx * math.sin(yaw) + dy * math.cos(yaw):+.1f} m ngang hướng ego so với vị trí kế hoạch")
    return " (" + "; ".join(parts) + ")"


def _along_ego_path(poses: list[list[float]], x: float, y: float) -> tuple[float, float]:
    """(distance the ego drives from poses[0] until (x, y) is abreast of it, i.e. no longer ahead along its heading;
    the ego's yaw there). When the trace ends first, the rest is measured straight ahead from the last pose."""
    driven = 0.0
    for index, (_, ex, ey, eyaw, _) in enumerate(poses):
        ahead = (x - ex) * math.cos(math.radians(eyaw)) + (y - ey) * math.sin(math.radians(eyaw))
        if ahead <= 0 or index == len(poses) - 1:
            return driven + ahead, eyaw
        driven += math.hypot(poses[index + 1][1] - ex, poses[index + 1][2] - ey)
    return 0.0, 0.0
