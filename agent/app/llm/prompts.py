"""Chỉ dẫn cho node LLM soạn scenario: dựng case đã lên kế hoạch trên bản đồ. Dữ kiện CARLA đến từ catalog trong
message đầu và từ các tool lane-graph. Dựng CÁI GÌ thì do case plan quyết định."""

from __future__ import annotations

import json
from typing import Any

from app.contracts import GenerationRequest
from app.scenario import check
from app.scenario.physics import LANE_WIDTH_M, LIMITS, blueprints, kind_of, size
from app.scenario.plan import BEHAVIOURS
from app.scenario.simulate import SOLID_OVERLAP_SHARE

SYSTEM = """You build ONE test case for the ego (the vehicle under test) in CARLA, exactly as `case_plan` says; the system
then checks it by simulation and writes the XOSC. case_plan fixes the critical actor kind, the behaviour (how to build
it: behaviour_recipe), the supporting actors, the road, the side, the planned ego speed, the weather, the lighting,
the details to keep and, when set, the gap and the critical actor's speed at the hazard moment (hazard_gap_m,
critical_speed_kmh; incident_rules says how they are measured). Your job: choose WHERE on the map and the NUMBERS so that the incident really happens as
case_plan says, then call submit_scenario. Never change what case_plan fixes.

## Data
- catalog: the map's vehicles and pedestrians of the kinds the plan uses, with sizes (take blueprint_id from here),
  and the ego car.
- actor_limits: each actor kind's limits. They are maxima, not targets.
- incident_rules: what the simulation checks the incident against.
- You know nothing else about the map: take road_id/lane_id/s only from tool results, never invent them.

## Tools
- find_locations: start positions for the ego. Filter only for what case_plan needs (road tags; adjacent_lane on
  case_plan.side, or "either", when the behaviour needs an adjacent lane; how far that lane continues; a junction
  ahead; for a pedestrian, tag outer_lane_<side>, plus roadside_parking_<side> when it steps out from behind a parked
  vehicle, side = case_plan.side or right). With 0 results drop an optional filter, never one case_plan fixes.
- describe_location: the ego's way around a position along ds_m: where lanes exist on each side, junctions.
- submit_scenario: submit. Several read calls may share a turn; do not re-read what you know; submit early so there
  are turns left to fix.

## Steps
1. From behaviour, road and side work out the location needed, call find_locations and copy one result's
   road_id/lane_id/s exactly.
2. Place actors relative to the ego: lane_offset (0 same lane, +1 left, -1 right; only a same-direction lane that
   exists at the actor's ds_m) and ds_m (+ ahead, - behind, between vehicle centres), road_edge null. A pedestrian,
   and a vehicle parked at the roadside, stand beyond the edge of the driving lanes instead: road_edge left/right
   (case_plan.side when set), ds_m along the ego's way, lane_offset 0. Supporting actors must not create a conflict
   with the ego themselves. People and parked vehicles in the background are added by the system: never add them.
3. Give the actions behaviour_recipe asks for, each with at_time_s. A lane_change never changes speed: add a speed
   action for that.
4. Your main task is the STRUCTURE: right location, vehicles, lanes and the kind and order of actions. Numbers only
   need to be plausible: the system searches the ego start along the lane, ds_m, speeds, times, accelerations and
   lane-change durations by simulation, and tries other locations of the same road kind. The ego keeps its lane and
   speed and does not react; gap(t) = ds_m + (v_actor - v_ego)*t - (length_ego + length_actor)/2.

## Feedback
After each submission the system simulates. If only numbers were off it tunes them and says so (auto_tuned). An
error means no numbers worked with this structure: change the STRUCTURE (lanes, actions, vehicles, location), not
only the numbers. For a location error pick another location with find_locations instead of resubmitting the same
place with another lane_offset. Never propose coordinates or XML."""


def actor_limits() -> dict[str, dict[str, float]]:
    return {kind: {"max_speed_kmh": item.max_speed_kmh, "max_accel_mps2": item.max_accel_mps2,
                   "max_decel_mps2": item.max_decel_mps2,
                   "min_lane_change_s": round(LANE_WIDTH_M / item.max_lateral_mps, 1)} for kind, item in LIMITS.items()}


def incident_rules() -> dict[str, Any]:
    """Các phép kiểm tra sự cố của app.scenario.check, dưới dạng con số mà LLM soạn scenario có thể nhắm tới."""
    return {"critical_enters_ego_path_within_m": check.MAX_VIEW_M,
            "min_ttc_at_most_s": check.TTC_CRITICAL_S,
            "incident_ends_before_scenario_end_by_s": check.MIN_OBSERVE_S,
            "cut_in_entry_gap_at_most_m": f"max({check.CUT_IN_MIN_GAP_M:g}, {check.CUT_IN_HEADWAY_S:g} s × ego speed), "
                                          "with the actor ahead of the ego and then slower than it",
            "no_incident_from_behind_the_ego": True,
            "hazard_moment": f"cut-in family: the critical actor has moved {check.CUT_IN_LATERAL_M:g} m sideways into the "
                             "ego's lane; sudden_brake: it starts braking; cut_out_reveal: the lane change that reveals it; "
                             f"a pedestrian: it starts running (at most {check.MAX_VIEW_M:g} m ahead); otherwise: it comes "
                             "into view",
            "hazard_gap_m": f"ego front to critical actor rear along the ego's lane at the hazard moment, "
                            f"±{check.HAZARD_GAP_TOLERANCE_M:g} m; critical_speed_kmh ±{check.HAZARD_SPEED_TOLERANCE_KMH:g}",
            "non_reacting_ego_must_hit_critical": f"sideways overlap >= {SOLID_OVERLAP_SHARE:.0%} of the narrower width, "
                                                  f"from the hazard moment on and at least {check.COLLISION_SPARE_S:g} s "
                                                  f"before the end, also with the ego ±{check.ROBUST_EGO_KMH:g} km/h and every "
                                                  f"action ±{check.ROBUST_TIME_S:g} s"}


def catalog(request: GenerationRequest) -> dict[str, Any]:
    """Bản đồ của plan: các xe và người đi bộ thuộc loại mà plan dùng (kèm kích thước) và ego, theo thứ tự trung
    lập."""
    plan = request.case_plan
    snapshot = next(item for item in request.selected_snapshots if item.ref.map_name == plan.map_name)
    wanted = {plan.critical_actor_kind, *plan.supporting_actor_kinds}
    vehicles, pedestrians, egos = [], [], []
    for blueprint in sorted(blueprints(snapshot.catalog).values(), key=lambda item: item.id):
        kind = kind_of(blueprint)
        if kind is None:
            continue
        length, width, _ = size(blueprint, kind)
        entry = {"id": blueprint.id, "kind": kind, "length_m": round(length, 1), "width_m": round(width, 1)}
        if kind in wanted:
            (pedestrians if kind == "pedestrian" else vehicles).append(entry)
        if kind == "car" and (request.ego_blueprint_id in (None, blueprint.id)):
            egos.append(entry)
    return {"vehicles": vehicles, **({"pedestrians": pedestrians} if pedestrians else {}), "ego": egos}


def initial_messages(request: GenerationRequest, seed: int) -> list[dict[str, Any]]:
    plan = request.case_plan
    facts: dict[str, Any] = {
        "prompt": request.prompt,
        "case_plan": plan.model_dump(mode="json"),
        "behaviour_recipe": BEHAVIOURS[plan.behaviour].recipe,
        "map": plan.map_name,
        "ego_blueprint_id": request.ego_blueprint_id,
        "variant_seed": seed,
        "actor_limits": actor_limits(),
        "incident_rules": incident_rules(),
        "catalog": catalog(request),
    }
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(facts, ensure_ascii=False)}]
