"""Turn a composed ScenarioSpec into a checked ScenarioPlan, or the issues to send back to the LLM.

Every check is generic: facts exist in the catalog, actors sit on real lanes, nothing exceeds what its kind can do,
the simulation (non-reacting ego) shows the incident really happens, in view and in time, and the scenario is the
one the case plan describes (actor kinds, behaviour, side, road, ego speed). Weather and light come from the plan. Messages carry the numbers the LLM needs to correct itself.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from app.catalog.models import Blueprint, Pose, SelectedSnapshot
from app.contracts import GenerationRequest
from app.scenario.ads import ads_start
from app.scenario.environment import environment
from app.scenario.lanes import LaneGraph
from app.scenario import scene
from app.scenario.physics import LANE_WIDTH_M, LIMITS, blueprints, kind_of, size
from app.scenario.plan import BEHAVIOURS, CUT_IN_FAMILY, PEDESTRIAN_BEHAVIOURS, PEDESTRIAN_RUN_KMH, CasePlan
from app.scenario.simulate import SOLID_OVERLAP_SHARE, VIEW_M, SimulationError, simulate
from app.scenario.spec import (
    ActionSpec, ResolvedAction, ResolvedActor, ScenarioPlan, ScenarioSpec, StartLane, ValidationIssue, ValidationResult,
)

MIN_DURATION_S, MAX_DURATION_S = 5.0, 30.0
# The incident: the critical actor in the ego's path with TTC at most this, seen within this distance, and early
# enough to watch the outcome.
TTC_CRITICAL_S = 3.0
MAX_VIEW_M = VIEW_M
MIN_OBSERVE_S = 1.0
# Other actors must not cause their own incident.
SIDE_TTC_S = 1.0
ACTOR_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")

# A cut-in merges close in front of the ego: bumper gap at the merge at most this time at the ego's speed (never below
# the floor). Further ahead it looks like an early, harmless lane change.
CUT_IN_HEADWAY_S = 1.0
# A cut-in's hazard starts once the actor has moved this far sideways towards the ego's lane: the normal lateral wander
# inside a lane (UN R157, cut-in perception).
CUT_IN_LATERAL_M = 0.375
# What the description states about the hazard moment is held within these (and the ego speed exactly).
HAZARD_GAP_TOLERANCE_M = 1.0
# A pedestrian crosses where the ego's last CROSSING_STRAIGHT_M metres before it turn at most this much.
CROSSING_STRAIGHT_M = 30.0
CROSSING_MAX_TURN_DEG = 10.0
HAZARD_SPEED_TOLERANCE_KMH = 2.0
# A corner case is valid only when the non-reacting ego surely hits the critical actor: also with the ego this much
# faster or slower and every action this much earlier or later (what a CARLA run may differ by), with a solid overlap
# (simulate.SOLID_OVERLAP_SHARE), from the hazard on and this long before the end so ScenarioRunner records it.
ROBUST_EGO_KMH = 2.0
ROBUST_TIME_S = 0.2
COLLISION_SPARE_S = 1.5
CUT_IN_MIN_GAP_M = 6.0
# The incident counts as "at the junction" from this far before its first waypoint to this far inside it.
JUNCTION_BEFORE_M, JUNCTION_INSIDE_M = 40.0, 15.0

# Difficulty: t_avail is the longest delay, after the hazard appears, before braking at full force still avoids the
# critical actor. Full force is the ego blueprint's measured braking, at most a dry-road tyre limit.
MAX_BRAKE_MPS2 = 8.8
# Levels kept, by t_avail (s), under the DangerLevel names: LOW = Trung bình, MEDIUM = Khó, HIGH = Rất khó,
# CRITICAL = Vượt người lái. Above EASY_S the case is too easy; below 0 not even braking at once avoids it.
LEVELS = (("LOW", 1.25, 1.75), ("MEDIUM", 0.95, 1.25), ("HIGH", 0.75, 0.95), ("CRITICAL", 0.0, 0.75))
EASY_S = 1.75
# A kept case sits this far inside its level, so small differences on CARLA keep it there.
LEVEL_MARGIN_S = 0.05
# The ego and every vehicle drive steadily at least this long before the hazard appears in the XOSC, so a driving
# system under test has finished its cold start (perception has seen the scene over many frames, tracked the target and
# told moving from standing) before it must act; with 2 s a late brake could be the scenario's fault, not the system's.
# A shorter lead is padded by starting every vehicle earlier on its lane (lead_in); lanes too short behind them for that,
# or running through a junction (on CARLA each vehicle picks its own way through it), make the place unfit (NO_WARM_UP).
MIN_LEAD_S = 4.0
T_AVAIL_STEP_S = 0.01


def _issue(code: str, message: str, field: str | None = None, fix=None) -> ValidationIssue:
    """`fix`: (changed spec, note) when only numbers are wrong and simulation found ones that pass."""
    spec, note = fix if fix else (None, None)
    return ValidationIssue(code=code, message=message, field=field, fix=spec, fix_note=note)


def lanes_around(graph: LaneGraph, road_id: int, lane_id: int, s: float, *, subject: str = "Ego") -> str:
    """Same-direction lane offsets at a precise point, rather than elsewhere along the ego's path."""
    found = graph.locate(road_id, lane_id, s)
    if found is None:
        return ""
    offsets = []
    for side, sign, name in (("left", 1, "trái"), ("right", -1, "phải")):
        point, step = found.point, 0
        while (point := graph.neighbor(point, side)) is not None and step < 6:
            step += 1
            offsets.append(f"{sign * step:+d} ({name})")
    if not offsets:
        return f"{subject} đang ở đường chỉ có 1 làn cùng chiều: chỉ dùng lane_offset 0, hoặc chọn vị trí khác."
    return f"Làn cùng chiều quanh {subject.lower()}: lane_offset 0 (làn ego), {', '.join(offsets)}; không có làn nào khác."


def _without_held_stops(spec: ScenarioSpec) -> ScenarioSpec:
    """Drop the speed-0 actions of an actor standing at the road edge that never moves (the LLM adds one to a parked
    vehicle): they change nothing."""
    def holds(action) -> bool:
        return action.type == "speed" and not action.target_speed_kmh
    still = {actor.id for actor in spec.actors if actor.road_edge is not None and actor.speed_kmh == 0
             and all(holds(action) for action in spec.actions if action.actor == actor.id)}
    if not any(action.actor in still for action in spec.actions):
        return spec
    return spec.model_copy(update={"actions": [action for action in spec.actions if action.actor not in still]})


def check(spec: ScenarioSpec, request: GenerationRequest, snapshots: list[SelectedSnapshot],
          graphs: dict[str, LaneGraph]) -> ScenarioPlan | ValidationResult:
    if request.case_plan is None:
        raise ValueError("check() needs the request's case_plan")
    spec = _without_held_stops(spec)
    if spec.map_name != request.case_plan.map_name:
        return ValidationResult(valid=False, issues=[_issue(
            "PLAN_MAP_MISMATCH", f"case_plan dựng trên map {request.case_plan.map_name}.", "map_name")])
    snapshot = next((item for item in snapshots if item.ref.map_name == spec.map_name), None)
    if snapshot is None:
        return ValidationResult(valid=False, issues=[_issue("MAP_NOT_SELECTED", "Map không nằm trong các map đã chọn.", "map_name")])
    issues = _facts(spec, request, snapshot)
    if issues:
        return ValidationResult(valid=False, issues=issues)
    graph = graphs[spec.map_name]
    placed = _place(spec, request, snapshot, graph)
    if isinstance(placed, ValidationResult):
        return placed
    ego, actors = placed
    issues = _physics(spec, actors)
    if issues:
        return ValidationResult(valid=False, issues=issues)
    try:
        outcome = simulate(ego, actors, spec.actions, spec.duration_s, graph)
    except SimulationError as exc:
        message = str(exc)
        if exc.code in ("NO_TARGET_LANE", "EGO_LANE_NOT_ADJACENT", "ALREADY_IN_EGO_LANE"):
            message += " " + lanes_around(graph, ego.road_id, ego.lane_id, ego.s) + " Dùng direction=into_ego_lane để đổi vào làn ego."
        if exc.code == "ALREADY_IN_EGO_LANE":
            message += (" lane_offset=0 là đã ở trong làn ego: đổi làn vào làn ego cần xuất phát ở làn kề (±1) tại vị trí "
                        "tác nhân, hoặc chọn vị trí ego khác.")
        elif exc.code == "EGO_LANE_NOT_ADJACENT":
            message += " Làn kề có thể đã kết thúc trước lúc đổi làn: đổi sớm hơn hoặc chọn vị trí ego khác."
        fix = _maneuver_fix(spec, request, snapshot, graph, exc.code)
        return ValidationResult(valid=False, issues=[_issue(exc.code, message, exc.field, fix)])
    issues = [_issue("INITIAL_OVERLAP", f"{a} và {b} chồng lên nhau lúc bắt đầu: tách xa hơn (ds_m/lane_offset).", "actors")
              for a, b in outcome.initial_overlaps]
    plan = request.case_plan
    probe = lambda changed: _passes(changed, request, snapshot, graph)
    issues += _incident(spec, outcome, probe=probe, plan=plan)
    issues += _plan_checks(spec, plan, actors, graph, ego, outcome, probe=probe)
    if issues:
        return ValidationResult(valid=False, issues=issues)
    difficulty = measure_difficulty(spec, request, snapshot, graph, ego, actors, outcome)
    if difficulty.issues:
        return ValidationResult(valid=False, issues=difficulty.issues)
    problems = passive_collision_problems(spec, request, snapshot, graph, difficulty.hazard_s, outcome)
    if problems:
        name = spec.critical_actor
        return ValidationResult(valid=False, issues=[_issue("NO_PASSIVE_COLLISION", (
            f"Ego không phản ứng (giữ làn, giữ tốc độ) phải đâm vào {name}, chồng ngang ít nhất "
            f"{SOLID_OVERLAP_SHARE:.0%} bề rộng xe hẹp hơn, từ lúc nguy hiểm xuất hiện ({difficulty.hazard_s:g} s) đến "
            f"trước khi kịch bản kết thúc {COLLISION_SPARE_S:g} s, kể cả khi ego nhanh/chậm {ROBUST_EGO_KMH:g} km/h "
            f"hoặc mọi hành động sớm/muộn {ROBUST_TIME_S:g} s. Chưa đạt: " + "; ".join(problems)
            + f". Gợi ý: {name} phải vào hẳn làn ego trước khi ego tới và chậm hơn ego rõ rệt."), "actions")])
    lead = lead_in(graph, ego, actors, difficulty.hazard_s)
    if lead is None:
        return ValidationResult(valid=False, issues=[warm_up_issue(difficulty.hazard_s)])
    resolved_actions = [ResolvedAction(**action.model_dump(), speed_at_start_kmh=speed, resolved_direction=side)
                        for action, speed, side in zip(spec.actions, outcome.speed_at_action, outcome.direction_at_action,
                                                       strict=True)]
    # None when the lanes behind are too short for an ADS to get up to speed: the Bridge then refuses ADS runs of it.
    ads = ads_start(graph, ego, actors, resolved_actions, difficulty.hazard_s, lead.get("lead_in_s", 0.0),
                    spec.duration_s, HAZARD_SPEED_TOLERANCE_KMH)
    hazard_facts = at_hazard(outcome.interactions[spec.critical_actor], difficulty.hazard_s, plan.behaviour) or (None, None)
    around = scene.background(plan, graph, snapshot.catalog, ego, actors, spec.duration_s, request.seed)
    return ScenarioPlan(
        title=spec.title, ego=ego, actors=actors,
        actions=resolved_actions, critical_actor=spec.critical_actor, duration_s=spec.duration_s,
        environment=environment(plan.weather_preset, None, plan.lighting),
        metrics={**outcome.interactions[spec.critical_actor].as_metrics(), "hazard_s": difficulty.hazard_s,
                 "t_avail_s": difficulty.t_avail_s, "brake_mps2": difficulty.brake_mps2,
                 "hazard_gap_m": hazard_facts[0],
                 "hazard_critical_kmh": None if hazard_facts[1] is None else round(hazard_facts[1] * 3.6, 1)},
        danger_level=difficulty.level, danger_reason=difficulty.reason, spec=spec, background=around, **lead,
        start_poses=start_poses(graph, ego, actors, lead.get("lead_in_s", 0.0)), ads_start=ads,
    )


def _facts(spec: ScenarioSpec, request: GenerationRequest, snapshot: SelectedSnapshot) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    vehicles = blueprints(snapshot.catalog)
    if request.ego_blueprint_id and spec.ego.blueprint_id not in (None, request.ego_blueprint_id):
        issues.append(_issue("EGO_LOCKED", f"Ô tô ego đã khóa là {request.ego_blueprint_id}; để ego.blueprint_id null.", "ego.blueprint_id"))
    ego = vehicles.get(request.ego_blueprint_id or spec.ego.blueprint_id or "")
    if ego is None or kind_of(ego) != "car":
        issues.append(_issue("EGO_NOT_CAR", "Ô tô ego không có trong catalog hoặc không phải ô tô.", "ego.blueprint_id"))
    ids = [actor.id for actor in spec.actors]
    if not spec.actors:
        issues.append(_issue("NO_ACTOR", "Cần ít nhất một tác nhân gây ra sự cố.", "actors"))
    if len(set(ids)) != len(ids) or any(not ACTOR_ID.match(item) or item.lower() in ("ego", "hero") for item in ids):
        issues.append(_issue("BAD_ACTOR_ID", "id tác nhân phải duy nhất, dạng chữ/số/gạch dưới, khác 'ego'/'hero'.", "actors"))
    for actor in spec.actors:
        blueprint = vehicles.get(actor.blueprint_id)
        kind = kind_of(blueprint) if blueprint is not None else None
        if kind is None:
            issues.append(_issue("UNKNOWN_BLUEPRINT", f"{actor.id}: blueprint {actor.blueprint_id} không có trong catalog.",
                                 "actors"))
        elif kind == "pedestrian" and actor.road_edge is None:
            issues.append(_issue("PEDESTRIAN_OFF_EDGE", f"{actor.id} là người đi bộ: đứng ở mép đường, đặt road_edge "
                                 "(left/right) và lane_offset 0.", "actors"))
        elif kind != "pedestrian" and actor.road_edge is not None and (
                actor.speed_kmh > 0 or any(action.actor == actor.id for action in spec.actions)):
            issues.append(_issue("PARKED_MOVES", f"{actor.id} đỗ ở mép đường (road_edge): speed_kmh = 0 và không có hành "
                                 "động; xe chạy thì để road_edge null.", "actors"))
        elif kind == "pedestrian" and any(action.actor == actor.id and action.type == "lane_change" for action in spec.actions):
            issues.append(_issue("PEDESTRIAN_LANE_CHANGE", f"{actor.id} là người đi bộ: không đổi làn, chỉ dùng hành động "
                                 "speed để đi ngang qua đường.", "actions"))
    if spec.critical_actor not in ids:
        issues.append(_issue("CRITICAL_NOT_AN_ACTOR", "critical_actor phải là id của một tác nhân.", "critical_actor"))
    for action in spec.actions:
        if action.actor not in ids:
            issues.append(_issue("ACTION_UNKNOWN_ACTOR", f"Hành động cho '{action.actor}' không phải tác nhân.", "actions"))
        elif action.type == "lane_change" and (action.direction is None or not action.duration_s):
            issues.append(_issue("LANE_CHANGE_INCOMPLETE", "lane_change cần direction và duration_s.", "actions"))
        elif action.type == "speed" and action.target_speed_kmh is None:
            issues.append(_issue("SPEED_INCOMPLETE", "speed cần target_speed_kmh.", "actions"))
        if not 0 <= action.at_time_s < spec.duration_s:
            issues.append(_issue("ACTION_OUT_OF_TIME", f"at_time_s của {action.actor} phải trong [0, duration_s).", "actions"))
    if not MIN_DURATION_S <= spec.duration_s <= MAX_DURATION_S:
        issues.append(_issue("BAD_DURATION", f"duration_s phải trong [{MIN_DURATION_S:g}, {MAX_DURATION_S:g}].", "duration_s"))
    return issues


def _place(spec: ScenarioSpec, request: GenerationRequest, snapshot: SelectedSnapshot,
           graph: LaneGraph) -> tuple[ResolvedActor, list[ResolvedActor]] | ValidationResult:
    vehicles = blueprints(snapshot.catalog)
    start = graph.locate(spec.ego.start.road_id, spec.ego.start.lane_id, spec.ego.start.s)
    if start is None:
        return ValidationResult(valid=False, issues=[_issue(
            "EGO_LANE_NOT_FOUND", "Không có làn xe chạy tại ego.start; lấy vị trí từ find_locations.",
            "ego.start")])
    ego_blueprint = vehicles[request.ego_blueprint_id or spec.ego.blueprint_id]
    length, width, height = size(ego_blueprint, "car")
    ego = ResolvedActor(id="hero", blueprint_id=ego_blueprint.id, kind="car", length_m=length, width_m=width, height_m=height,
                        road_id=start.point.road_id, lane_id=start.point.lane_id, s=start.point.s, speed_kmh=spec.ego.speed_kmh)
    behind = max([0.0, *(-actor.ds_m for actor in spec.actors)]) + 10.0
    way = graph.path(start.point.road_id, start.point.lane_id, start.point.s,
                     ahead=max([0.0, *(actor.ds_m for actor in spec.actors)]) + 10.0, behind=behind)
    actors, issues = [], []
    for actor in spec.actors:
        along = way.origin + actor.ds_m
        if not 0 <= along <= way.length:
            issues.append(_issue("ACTOR_OFF_ROAD", f"{actor.id}: ds_m={actor.ds_m:g} vượt ra ngoài đoạn đường liền mạch của ego "
                                 f"(từ -{way.origin:.0f} đến +{way.length - way.origin:.0f} m).", "actors"))
            continue
        base = way.point_at(along)
        if actor.road_edge is not None:
            placed = _at_edge(actor, base, vehicles[actor.blueprint_id], graph, way, along)
            if isinstance(placed, ValidationIssue):
                issues.append(placed)
            else:
                actors.append(placed)
            continue
        point = graph.offset_lane(base, actor.lane_offset)
        if point is None:
            mirrored = graph.offset_lane(base, -actor.lane_offset) if actor.lane_offset else None
            nearby = next((candidate for candidate in (40, 30, 20, 10, -10, -20, -30, -40)
                           if 0 <= way.origin + candidate <= way.length
                           and graph.offset_lane(way.point_at(way.origin + candidate), actor.lane_offset) is not None), None)
            closer = (f" Ở ds_m={nearby:g} có lane_offset={actor.lane_offset:+d}; đưa tác nhân về gần ego hoặc chọn site khác."
                      if nearby is not None else "")
            issues.append(_issue("NO_SUCH_LANE", f"{actor.id}: không có làn cùng chiều ở lane_offset={actor.lane_offset}. "
                                 + lanes_around(graph, base.road_id, base.lane_id, base.s,
                                                subject=f"vị trí {actor.id} (ds_m={actor.ds_m:g})") + closer, "actors",
                                 _mirror(spec, actor.id) if mirrored is not None else None))
            continue
        blueprint = vehicles[actor.blueprint_id]
        kind = kind_of(blueprint)
        length, width, height = size(blueprint, kind)
        actors.append(ResolvedActor(id=actor.id, blueprint_id=blueprint.id, kind=kind, length_m=length, width_m=width,
                                    height_m=height, road_id=point.road_id, lane_id=point.lane_id, s=point.s,
                                    speed_kmh=actor.speed_kmh))
    if issues:
        return ValidationResult(valid=False, issues=issues)
    return ego, actors


def _at_edge(actor, base, blueprint: Blueprint, graph: LaneGraph, way, along: float) -> ResolvedActor | ValidationIssue:
    """A pedestrian (facing across, towards the road) or a parked vehicle (facing along) at the road edge abreast of
    `base`, the ego's lane at the actor's ds_m (`along` on the ego's `way`)."""
    kind = kind_of(blueprint)
    length, width, height = size(blueprint, kind)
    what = "pedestrian" if kind == "pedestrian" else "parked"
    offset = scene.lateral(graph, base, actor.road_edge, what, width, actor.run_up_m)
    side = "trái" if actor.road_edge == "left" else "phải"
    reach = length / 2 + scene.JUNCTION_CLEAR_M
    if way.first_junction(along - reach, along + reach) is not None:
        # Inside a junction other lanes cross the roadside: there is no road edge to stand or park at.
        return _issue("ROAD_EDGE_IN_JUNCTION", f"{actor.id}: ở ds_m={actor.ds_m:g} mép đường nằm trong hoặc cách giao lộ "
                      f"dưới {scene.JUNCTION_CLEAR_M:g} m: đặt tác nhân ở mép đường trước giao lộ (ds_m khác) hoặc chọn vị "
                      "trí ego khác.", "actors")
    if what == "pedestrian" and way.heading_change(max(along - CROSSING_STRAIGHT_M, 0.0), along + 5.0) > CROSSING_MAX_TURN_DEG:
        # On a bend the ego turns while the pedestrian runs straight: where they meet drifts (Euro NCAP's pedestrian
        # tests run on a straight road).
        return _issue("PEDESTRIAN_ON_CURVE", f"{actor.id}: ở ds_m={actor.ds_m:g}, {CROSSING_STRAIGHT_M:g} m đường ego chạy tới "
                      f"chỗ người đi bộ băng qua đổi hướng quá {CROSSING_MAX_TURN_DEG:g}°: chọn vị trí ego có tag straight "
                      "hoặc ds_m ở đoạn thẳng.", "actors")
    if what == "pedestrian" and not graph.outer_lane(base, actor.road_edge):
        return _issue("PEDESTRIAN_FAR_SIDE", f"{actor.id}: ở ds_m={actor.ds_m:g}, giữa làn ego và mép đường bên {side} còn "
                      "làn xe chạy khác: người đi bộ phải bước thẳng từ mép đường vào làn ego. Chọn vị trí có tag "
                      f"outer_lane_{actor.road_edge} (ego ở làn ngoài cùng bên đó) hoặc đổi road_edge.", "actors")
    if offset is None:
        need = "lề hoặc làn đỗ xe" if what == "parked" else "mép đường (vỉa hè, lề)"
        _, beyond, _ = graph.road_edge(base, actor.road_edge)
        return _issue("NO_ROAD_EDGE", f"{actor.id}: ở ds_m={actor.ds_m:g}, bên {side} đường không có {need} (bên ngoài làn "
                      f"xe chạy là {beyond or 'không có gì'}): đổi road_edge, ds_m hoặc chọn vị trí có tag "
                      f"roadside_parking_{actor.road_edge}.", "actors")
    # Abreast of ds_m itself, not of the nearest lane point (2 m apart): 1 m is 0.12 s at 30 km/h, more than a level.
    x, y = way.at(along)
    exact = base.model_copy(update={"x": x, "y": y})
    return ResolvedActor(id=actor.id, blueprint_id=blueprint.id, kind=kind, length_m=length, width_m=width, height_m=height,
                         road_id=base.road_id, lane_id=base.lane_id, s=base.s, speed_kmh=actor.speed_kmh,
                         pose=scene.pose(exact, actor.road_edge, offset, across=what == "pedestrian"),
                         road_edge=actor.road_edge)


def _physics(spec: ScenarioSpec, actors: list[ResolvedActor]) -> list[ValidationIssue]:
    kinds = {actor.id: actor.kind for actor in actors}
    issues: list[ValidationIssue] = []
    if not 0 < spec.ego.speed_kmh <= LIMITS["car"].max_speed_kmh:
        issues.append(_issue("SPEED_LIMIT", f"Tốc độ ego phải trong (0, {LIMITS['car'].max_speed_kmh:g}] km/h.", "ego.speed_kmh"))
    for actor in spec.actors:
        limits = LIMITS[kinds[actor.id]]
        if not 0 <= actor.speed_kmh <= limits.max_speed_kmh:
            issues.append(_issue("SPEED_LIMIT", f"{actor.id} ({kinds[actor.id]}) chạy tối đa {limits.max_speed_kmh:g} km/h.", "actors"))
    for action in spec.actions:
        limits = LIMITS[kinds[action.actor]]
        if action.type == "speed" and not 0 <= (action.target_speed_kmh or 0) <= limits.max_speed_kmh:
            issues.append(_issue("SPEED_LIMIT", f"{action.actor}: target_speed_kmh tối đa {limits.max_speed_kmh:g}.", "actions"))
        if action.acceleration_mps2 is not None and action.type != "lane_change":
            top = limits.max_decel_mps2 if action.type == "brake_to_stop" else max(limits.max_accel_mps2, limits.max_decel_mps2)
            if not 0 < abs(action.acceleration_mps2) <= top:
                # Numbers only: the strongest rate the kind allows, then the simulation decides if the incident holds.
                actions = [item.model_copy(update={"acceleration_mps2": top}) if item is action else item for item in spec.actions]
                issues.append(_issue("ACCELERATION_LIMIT", f"{action.actor} ({kinds[action.actor]}): gia/giảm tốc tối đa {top:g} m/s².",
                                     "actions", (spec.model_copy(update={"actions": actions}),
                                                 f"{action.actor} gia/giảm tốc {top:g} m/s² (tối đa của {kinds[action.actor]})")))
        if action.type == "lane_change" and action.duration_s:
            shortest = LANE_WIDTH_M / limits.max_lateral_mps
            if action.duration_s < shortest:
                duration = math.ceil(shortest * 10 - 1e-9) / 10
                actions = [item.model_copy(update={"duration_s": duration}) if item is action else item
                           for item in spec.actions]
                changed = spec.model_copy(update={"actions": actions})
                issues.append(_issue("LANE_CHANGE_TOO_FAST", f"{action.actor} ({kinds[action.actor]}) cần ít nhất {shortest:.1f} s "
                                     "để đổi một làn.", "actions", (changed, f"{action.actor} đổi làn trong {duration:g} s")))
    return issues


def _passes(spec: ScenarioSpec, request: GenerationRequest, snapshot: SelectedSnapshot, graph: LaneGraph) -> bool:
    """Would the complete scenario pass after a numeric change, without searching for another fix?"""
    placed = _place(spec, request, snapshot, graph)
    if isinstance(placed, ValidationResult) or _physics(spec, placed[1]):
        return False
    try:
        outcome = simulate(placed[0], placed[1], spec.actions, spec.duration_s, graph)
    except SimulationError:
        return False
    return not outcome.initial_overlaps and not _incident(spec, outcome, plan=request.case_plan) and not _plan_checks(
        spec, request.case_plan, placed[1], graph, placed[0], outcome) and not measure_difficulty(
        spec, request, snapshot, graph, placed[0], placed[1], outcome).issues


def _maneuver_fix(spec: ScenarioSpec, request: GenerationRequest, snapshot: SelectedSnapshot,
                  graph: LaneGraph, code: str) -> tuple | None:
    """Repair a cut-in only when its proposed lane change really enters the ego's path."""
    if request.case_plan.behaviour not in CUT_IN_FAMILY or code not in ("ALREADY_IN_EGO_LANE", "EGO_LANE_NOT_ADJACENT"):
        return None
    actor = next((item for item in spec.actors if item.id == spec.critical_actor), None)
    changes = [(index, action) for index, action in enumerate(spec.actions)
               if action.actor == spec.critical_actor and action.type == "lane_change"
               and action.direction == "into_ego_lane"]
    if actor is None or len(changes) != 1:
        return None
    index, action = changes[0]
    if code == "ALREADY_IN_EGO_LANE":
        if actor.lane_offset != 0:
            return None
        options = [(offset, actor.ds_m, action.at_time_s) for offset in (-1, 1)]
    else:
        if actor.lane_offset == 0:
            return None
        times = [round(action.at_time_s - delay, 1) for delay in (0.5, 1.0, 1.5, 2.0)]
        options = [(actor.lane_offset, ds, at) for ds in (actor.ds_m, actor.ds_m - 6, actor.ds_m - 12)
                   for at in times if at >= 0]
    fallback = None
    for offset, ds, at in options:
        new_actors = [item.model_copy(update={"lane_offset": offset, "ds_m": ds}) if item.id == actor.id else item
                      for item in spec.actors]
        new_actions = list(spec.actions)
        new_actions[index] = action.model_copy(update={"at_time_s": at})
        changed = spec.model_copy(update={"actors": new_actors, "actions": new_actions})
        placed = _place(changed, request, snapshot, graph)
        if isinstance(placed, ValidationResult) or _physics(changed, placed[1]):
            continue
        try:
            outcome = simulate(placed[0], placed[1], changed.actions, changed.duration_s, graph)
        except SimulationError:
            continue
        record = outcome.interactions[actor.id]
        if outcome.initial_overlaps or record.in_path_first_s is None or record.ahead_at_entry is not True:
            continue
        note = f"{actor.id} lane_offset={offset:+d}, ds_m={ds:g}, đổi làn lúc {at:g} s"
        candidate = changed, note
        if not _incident(changed, outcome, plan=request.case_plan) and not _plan_checks(
            changed, request.case_plan, placed[1], graph, placed[0], outcome):
            return candidate
        if fallback is None:
            fallback = candidate
    return fallback


def _incident(spec: ScenarioSpec, outcome, probe=None, *, plan: CasePlan) -> list[ValidationIssue]:
    """The incident must happen: the critical actor in the ego's path, close in time and space, before the end."""
    cut_in = plan.behaviour in CUT_IN_FAMILY
    record = outcome.interactions[spec.critical_actor]
    latest = spec.duration_s - MIN_OBSERVE_S
    name = spec.critical_actor
    issues: list[ValidationIssue] = []
    if record.in_path_first_s is None:
        changes = any(action.actor == name and action.type == "lane_change" for action in spec.actions)
        if plan.behaviour in PEDESTRIAN_BEHAVIOURS:
            hint = "người đi bộ phải có hành động speed (target_speed_kmh > 0) để đi ngang vào làn ego trước khi kết thúc"
        elif not BEHAVIOURS[plan.behaviour].adjacent_lane or plan.behaviour == "cut_out_reveal":
            hint = "behaviour này cần tác nhân xuất phát trong làn ego (lane_offset 0)"
        elif not changes:
            hint = "thêm hành động lane_change direction=into_ego_lane cho tác nhân này"
        else:
            hint = "lần đổi làn chưa đưa tác nhân vào làn ego: dùng direction=into_ego_lane"
        issues.append(_issue("NO_INCIDENT", f"{name} không bao giờ đi vào đường của ego (lệch ngang nhỏ nhất "
                             f"{record.min_lateral_m:.1f} m): {hint}.", "actions"))
    elif cut_in and record.ahead_at_entry and record.entry_gap_m is not None \
            and record.entry_gap_m > (limit := max(CUT_IN_MIN_GAP_M, CUT_IN_HEADWAY_S * record.entry_ego_mps)):
        hint, fix = _closer_hint(spec, probe, adjust_speed=True)
        issues.append(_issue("CUT_IN_TOO_FAR", f"{name} vào làn ego cách đầu ego {record.entry_gap_m:.0f} m: tạt đầu phải sát "
                             f"hơn, tối đa {limit:.0f} m ({CUT_IN_HEADWAY_S:g} s theo tốc độ ego). Gợi ý: " + hint, "actions", fix))
    elif (record.collision_at_s is None or record.collision_at_s > latest) and (
            record.min_ttc_at_s is None or record.min_ttc_s > TTC_CRITICAL_S or record.min_ttc_at_s > latest):
        # A collision at the very moment of entry has no TTC: it is no mild incident (the difficulty judges it).
        fix = None
        if record.min_ttc_at_s is None and record.ahead_at_entry is False and plan.behaviour in PEDESTRIAN_BEHAVIOURS:
            detail = f"{name} bước vào làn ego lúc {record.in_path_first_s:g} s nhưng khi đó ego đã đi qua chỗ nó"
            hint = _crossing_hint(spec, record)
        elif record.min_ttc_at_s is None and record.ahead_at_entry is False:
            detail = f"{name} vào làn ego lúc {record.in_path_first_s:g} s nhưng ở PHÍA SAU ego và không đuổi kịp ego"
            hint = _overtake_hint(spec, record, outcome)
        elif record.min_ttc_at_s is None:
            detail = (f"{name} vào làn ego lúc {record.in_path_first_s:g} s ở phía trước "
                      f"{record.entry_offset_m:.0f} m nhưng chạy {record.entry_actor_mps * 3.6:.0f} km/h, không chậm hơn ego "
                      f"({record.entry_ego_mps * 3.6:.0f} km/h), nên ego không bao giờ tiến lại gần")
            hint, fix = _slow_down_hint(spec, record, probe)
        else:
            gap, closing = record.gap_at_min_m or 0.0, (record.closing_at_min_kmh or 0.0) / 3.6
            detail = (f"TTC nhỏ nhất {record.min_ttc_s:.1f} s lúc {record.min_ttc_at_s:g} s (cách {gap:.0f} m, "
                      f"ego nhanh hơn {closing * 3.6:.0f} km/h)")
            hint = (f"để TTC <= {TTC_CRITICAL_S:g} s cần khoảng cách <= {TTC_CRITICAL_S * closing:.0f} m ở tốc độ đó, "
                    f"hoặc chênh lệch tốc độ >= {gap / TTC_CRITICAL_S * 3.6:.0f} km/h; sự cố phải xảy ra trước {latest:g} s")
        if fix is None and probe is not None:
            # Numbers only: a faster approach for a cut-in; otherwise a closer start or another timing of its action.
            tuned_hint, tuned_fix = _cut_in_speed_hint(spec, probe) if cut_in else _closer_hint(spec, probe)
            if tuned_fix is not None:
                hint, fix = tuned_hint, tuned_fix
        issues.append(_issue("INCIDENT_TOO_MILD", f"Sự cố chưa xảy ra: {detail}. Gợi ý: {hint}.", "actions", fix))
    elif (record.distance_at_min_m or 0) > MAX_VIEW_M:
        issues.append(_issue("INCIDENT_OUT_OF_VIEW", f"Sự cố xảy ra cách ego {record.distance_at_min_m:.0f} m (> {MAX_VIEW_M:g} m).",
                             "actors"))
    for actor, other in outcome.interactions.items():
        if actor != spec.critical_actor and (other.collision_at_s is not None or other.min_ttc_s < SIDE_TTC_S):
            issues.append(_issue("SIDE_INCIDENT", f"{actor} (không phải critical_actor) cũng gây xung đột với ego "
                                 f"(TTC nhỏ nhất {_ttc(other)}): đặt xa hơn.", "actors"))
    return issues


@dataclass
class Difficulty:
    hazard_s: float | None = None
    t_avail_s: float | None = None
    level: str | None = None  # a LEVELS name, EASY or UNAVOIDABLE
    brake_mps2: float = MAX_BRAKE_MPS2
    issues: list[ValidationIssue] = field(default_factory=list)
    shortfall_s: float = 0.0  # how far t_avail is from the wanted range (the solver's slope)

    @property
    def reason(self) -> str | None:
        if self.t_avail_s is None:
            return None
        return (f"Sau khi nguy hiểm xuất hiện (lúc {self.hazard_s:g} s), ego còn {self.t_avail_s:.2f} s để bắt đầu phanh "
                f"hết lực ({self.brake_mps2:g} m/s²) mà vẫn tránh được va chạm.")


def braking_mps2(blueprint: Blueprint | None) -> float:
    """Full braking of the ego: the blueprint's measured value (catalog `max_brake_mps2`), at most MAX_BRAKE_MPS2."""
    measured = blueprint.max_brake_mps2 if blueprint is not None else None
    return min(MAX_BRAKE_MPS2, measured) if measured else MAX_BRAKE_MPS2


def hazard_s(spec: ScenarioSpec, behaviour: str, outcome) -> float | None:
    """When the hazard appears: a cut-in has moved CUT_IN_LATERAL_M sideways into the ego's lane; a lead starts braking;
    a vehicle hidden by another one is uncovered; a slow or stopped vehicle comes into view; a pedestrian starts walking
    (within view ahead). Never before the critical actor is in view, except for a cut-in, which comes from the next lane,
    and a pedestrian, which comes from the roadside."""
    actions = sorted(spec.actions, key=lambda item: item.at_time_s)
    own = [action for action in actions if action.actor == spec.critical_actor]
    if behaviour in PEDESTRIAN_BEHAVIOURS:
        start = next((action.at_time_s for action in own if action.type == "speed" and (action.target_speed_kmh or 0) > 0), None)
        found = outcome.interactions[spec.critical_actor].at(start) if start is not None else None
        return start if found is not None and 0 < found[0] <= MAX_VIEW_M else None
    if behaviour in CUT_IN_FAMILY:
        # The simulation moves a lane change sideways at a steady rate over its duration.
        return next((round(action.at_time_s + float(action.duration_s or 0.0) * CUT_IN_LATERAL_M / LANE_WIDTH_M, 2)
                     for action in own if action.type == "lane_change"), None)
    view = outcome.interactions[spec.critical_actor].in_view_s
    if view is None:
        return None
    if behaviour == "sudden_brake":
        start = next((action.at_time_s for action in own if action.type in ("brake_to_stop", "speed")), None)
    elif behaviour == "cut_out_reveal":
        start = next((action.at_time_s for action in actions
                      if action.actor != spec.critical_actor and action.type == "lane_change"), None)
    else:
        start = view
    return None if start is None else max(start, view)


def t_avail(spec: ScenarioSpec, ego: ResolvedActor, actors: list[ResolvedActor], graph: LaneGraph, hazard: float,
            brake_mps2: float) -> float:
    """Longest delay after `hazard` before full braking that still avoids the critical actor, to T_AVAIL_STEP_S; EASY_S
    when that is EASY_S or more, below 0 when braking at once does not avoid it."""
    v0 = ego.speed_kmh / 3.6
    # Long enough for the braking ego to stop, so a late collision is not missed.
    duration = max(spec.duration_s, hazard + EASY_S + v0 / brake_mps2 + 0.5)

    def avoids(delay: float) -> bool:
        for length in dict.fromkeys((duration, spec.duration_s)):
            try:
                outcome = simulate(ego, actors, spec.actions, length, graph, ego_brake=(hazard + delay, brake_mps2))
            except SimulationError:
                continue
            return outcome.interactions[spec.critical_actor].collision_at_s is None
        return False

    if not avoids(0.0):
        return -T_AVAIL_STEP_S
    if avoids(EASY_S):
        return EASY_S
    low, high = 0.0, EASY_S
    while high - low > T_AVAIL_STEP_S:
        middle = (low + high) / 2
        low, high = (middle, high) if avoids(middle) else (low, middle)
    return round(low, 2)


def passive_collision_problems(spec: ScenarioSpec, request: GenerationRequest, snapshot: SelectedSnapshot,
                               graph: LaneGraph, hazard: float, outcome) -> list[str]:
    """Why the non-reacting ego might not hit the critical actor on CARLA; [] when it does in the scenario as given
    (`outcome`) and as CARLA may play it: the ego ±ROBUST_EGO_KMH, every action ±ROBUST_TIME_S."""
    top = spec.duration_s - 0.1

    def shifted(delta: float) -> ScenarioSpec:
        return spec.model_copy(update={"actions": [
            action.model_copy(update={"at_time_s": round(min(max(action.at_time_s + delta, 0.0), top), 2)})
            for action in spec.actions]})

    def ego_at(delta: float) -> ScenarioSpec:
        return spec.model_copy(update={"ego": spec.ego.model_copy(update={"speed_kmh": max(1.0, spec.ego.speed_kmh + delta)})})

    variants = [("như đã nộp", spec, outcome), (f"ego +{ROBUST_EGO_KMH:g} km/h", ego_at(ROBUST_EGO_KMH), None),
                (f"ego -{ROBUST_EGO_KMH:g} km/h", ego_at(-ROBUST_EGO_KMH), None),
                (f"hành động sớm {ROBUST_TIME_S:g} s", shifted(-ROBUST_TIME_S), None),
                (f"hành động muộn {ROBUST_TIME_S:g} s", shifted(ROBUST_TIME_S), None)]
    latest = spec.duration_s - COLLISION_SPARE_S
    problems = []
    for label, variant, found in variants:
        if found is None:
            placed = _place(variant, request, snapshot, graph)
            if isinstance(placed, ValidationResult):
                problems.append(f"{label}: không đặt được xe")
                continue
            try:
                found = simulate(placed[0], placed[1], variant.actions, variant.duration_s, graph)
            except SimulationError as exc:
                problems.append(f"{label}: {exc}")
                continue
        at = found.interactions[spec.critical_actor].solid_collision_at_s
        if at is None:
            problems.append(f"{label}: không va chạm (hoặc chỉ quệt mép)")
        elif at < hazard - ROBUST_TIME_S - 1e-9:
            problems.append(f"{label}: va chạm lúc {at:g} s, trước lúc nguy hiểm xuất hiện")
        elif at > latest + 1e-9:
            problems.append(f"{label}: va chạm lúc {at:g} s, quá muộn (sau {latest:g} s)")
    return problems


def level_of(seconds: float) -> str:
    if seconds < 0:
        return "UNAVOIDABLE"
    if seconds >= EASY_S:
        return "EASY"
    return next(name for name, low, high in LEVELS if low <= seconds < high)


def lead_in(graph: LaneGraph, ego: ResolvedActor, actors: list[ResolvedActor],
            hazard: float) -> dict[str, Any] | None:
    """The steady driving added before the scenario so that the hazard comes MIN_LEAD_S after the start, and where
    each moving vehicle then starts: it drives its start speed in its lane until the scenario's own t = 0.
    None when the lanes behind some moving vehicle are too short for that or run through a junction."""
    lead = max(0.0, math.ceil((MIN_LEAD_S - hazard) * 10 - 1e-9) / 10)
    if lead <= 0:
        return {}
    paths = {}
    for body in (ego, *actors):
        speed = body.speed_kmh / 3.6
        if speed <= 0:
            continue
        path = graph.path(body.road_id, body.lane_id, body.s, ahead=1.0, behind=speed * lead + 1.0)
        if (path is None or path.origin < speed * lead - 1e-6
                or path.first_junction(path.origin - speed * lead, path.origin - 0.1) is not None):
            return None
        paths[body.id] = (path, speed)
    starts = {}
    for name, (path, speed) in paths.items():
        road_id, lane_id, s = path.lane_position(path.origin - speed * lead)
        starts[name] = StartLane(road_id=road_id, lane_id=lane_id, s=s)
    return {"lead_in_s": lead, "lead_in_starts": starts}


def start_poses(graph: LaneGraph, ego: ResolvedActor, actors: list[ResolvedActor], lead: float) -> dict[str, Pose]:
    """Where the ego and each vehicle on a lane start in the XOSC (after `lead` seconds of lead-in at its speed), in
    CARLA world coordinates on the same lane path the simulation drives: the XOSC places them there exactly instead of
    leaving ScenarioRunner to turn a lane position into one."""
    poses = {}
    for body in (ego, *actors):
        if body.pose is not None:
            continue
        back = body.speed_kmh / 3.6 * lead
        path = graph.path(body.road_id, body.lane_id, body.s, ahead=1.0, behind=back + 1.0)
        if path is None:
            continue
        x, y = path.at(path.origin - back)
        point = path.point_at(path.origin - back)
        poses[body.id] = Pose(x=round(x, 2), y=round(y, 2), z=round(point.z, 2), yaw=round(point.yaw, 2))
    return poses


def warm_up_issue(hazard: float) -> ValidationIssue:
    return _issue("NO_WARM_UP", (
        f"Lúc nguy hiểm xuất hiện ({hazard:g} s), ego và các xe phải đã chạy ổn định ít nhất {MIN_LEAD_S:g} s để hệ thống "
        "lái đang thử khởi động xong (nhận diện, bám mục tiêu) trước khi phải phản ứng; làn phía sau ego hoặc một xe đang "
        "chạy quá ngắn để thêm đoạn chạy đó, hoặc đi qua giao lộ: chọn vị trí ego xa hơn dọc làn (đoạn đường phía sau dài hơn, "
        "không qua giao lộ)."), "ego.start")


def measure_difficulty(spec: ScenarioSpec, request: GenerationRequest, snapshot: SelectedSnapshot, graph: LaneGraph,
                       ego: ResolvedActor, actors: list[ResolvedActor], outcome) -> Difficulty:
    """t_avail of a scenario that passed every other check, its level, and the issue when the level is not wanted:
    request.difficulty, or any kept level when the request names none."""
    vehicles = {item.id: item for item in snapshot.catalog.vehicles}
    brake = braking_mps2(vehicles.get(ego.blueprint_id))
    name = spec.critical_actor
    hazard = hazard_s(spec, request.case_plan.behaviour, outcome)
    if hazard is None:
        return Difficulty(brake_mps2=brake, issues=[_issue(
            "NO_HAZARD_MOMENT", f"Không xác định được lúc nguy hiểm xuất hiện: {name} chưa vào tầm nhìn {MAX_VIEW_M:g} m "
            "của ego hoặc chưa có hành động gây sự cố.", "actions")], shortfall_s=EASY_S)
    seconds = t_avail(spec, ego, actors, graph, hazard, brake)
    level = level_of(seconds)
    wanted = [(low, high) for item, low, high in LEVELS if request.difficulty in (None, item)]
    # Rounded: 0.95 - 0.05 is 0.8999999999999999 in floating point, which refused a measured 0.9 s.
    low = round(min(item[0] for item in wanted) + LEVEL_MARGIN_S, 2)
    high = round(max(item[1] for item in wanted) - LEVEL_MARGIN_S, 2)
    found = Difficulty(hazard, seconds, level, brake, shortfall_s=max(0.0, low - seconds, seconds - high))
    if low <= seconds <= high:
        return found
    target = f"mức {request.difficulty} " if request.difficulty else ""
    if seconds < 0:
        problem = (f"ego phanh hết lực ({brake:g} m/s²) ngay lúc nguy hiểm xuất hiện ({hazard:g} s) vẫn va chạm với {name}: "
                   "không thể tránh")
    elif seconds >= EASY_S:
        problem = f"ego còn ít nhất {EASY_S:g} s để bắt đầu phanh sau lúc nguy hiểm xuất hiện ({hazard:g} s): quá dễ"
    else:
        problem = f"ego còn {seconds:.2f} s để bắt đầu phanh sau lúc nguy hiểm xuất hiện ({hazard:g} s)"
    more = seconds < low
    hint = (f"cho ego thêm thời gian: {name} bắt đầu hành động khi còn xa ego hơn (ds_m lớn hơn hoặc hành động sớm hơn)"
            if more else f"bớt thời gian của ego: {name} bắt đầu hành động gần ego hơn (ds_m nhỏ hơn hoặc hành động muộn hơn)")
    found.issues = [_issue("INCIDENT_UNAVOIDABLE" if seconds < 0 else "DIFFICULTY_MISMATCH",
                           f"{problem}. Cần {target}t_avail trong [{low:.2f}, {high:.2f}] s: {hint}.", "actions")]
    return found


def _slow_down_hint(spec: ScenarioSpec, record, probe) -> tuple[str, tuple | None]:
    """The highest speed the actor can drop to right after merging for the incident to pass, found by simulation."""
    at = round(record.in_path_first_s, 1)
    kind = next(item for item in spec.actors if item.id == spec.critical_actor)
    ego_kmh = int(spec.ego.speed_kmh)
    # A gentle slowdown first; harder ones when a gentle one leaves the ego too much time.
    for decel, target in ((decel, target) for decel in (4.0, 6.0, 8.0) for target in range(ego_kmh - ego_kmh % 5, 0, -5)):
        slow = ActionSpec(actor=kind.id, at_time_s=at, type="speed", target_speed_kmh=float(target),
                          acceleration_mps2=decel, direction=None, duration_s=None)
        changed = spec.model_copy(update={"actions": [*spec.actions, slow]})
        if probe is not None and probe(changed):
            return (f"ngay sau khi đổi làn, thêm hành động speed cho {kind.id}: at_time_s={at:g}, target_speed_kmh={target}, "
                    f"acceleration_mps2={decel:g} (đã thử bằng mô phỏng: đạt). Tác nhân có thể nhanh trước khi đổi làn nhưng "
                    "phải chậm hơn ego sau khi vào làn"), (changed, f"{kind.id} giảm xuống {target} km/h lúc {at:g} s")
    return f"tác nhân vào làn quá xa phía trước ({record.entry_offset_m:.0f} m): giảm ds_m hoặc vào làn sớm hơn", None


def _cut_in_speed_hint(spec: ScenarioSpec, probe) -> tuple[str, tuple | None]:
    """Try a faster approach to enter ahead, while preserving any slowdown after the merge."""
    if probe is None:
        return "", None
    actor = next(item for item in spec.actors if item.id == spec.critical_actor)
    ego_speed = spec.ego.speed_kmh
    speeds = [ego_speed - gap for gap in (5, 10, 15, 20, 25, 30) if ego_speed - gap > 0]
    distances = list(dict.fromkeys((actor.ds_m, 10.0, 14.0, 18.0, 22.0, 26.0, 30.0, 34.0, 38.0)))
    for ds in distances:
        for speed in speeds:
            changed_actor = actor.model_copy(update={"ds_m": ds, "speed_kmh": speed})
            actors = [changed_actor if item.id == actor.id else item for item in spec.actors]
            # An old action that merely maintained the old approach speed must not undo the candidate speed.
            actions = [item.model_copy(update={"target_speed_kmh": speed})
                       if item.actor == actor.id and item.type == "speed" and item.target_speed_kmh is not None
                       and item.target_speed_kmh >= actor.speed_kmh else item for item in spec.actions]
            changed = spec.model_copy(update={"actors": actors, "actions": actions})
            if probe(changed):
                note = f"{actor.id} xuất phát ds_m={ds:g}, chạy {speed:g} km/h"
                return f"đặt {actor.id} ds_m={ds:g}, speed_kmh={speed:g} (đã thử bằng mô phỏng: đạt)", (changed, note)
    return "", None


MAX_NEARBY_TRIES = 80


def _closer_hint(spec: ScenarioSpec, probe, *, adjust_speed: bool = False) -> tuple[str, tuple | None]:
    """Find nearby placement, then a slower actor if its current speed makes a close merge impossible."""
    actor = next(item for item in spec.actors if item.id == spec.critical_actor)
    # The manoeuvre whose timing makes the incident: its lane change, else its first action (braking...), else none.
    change = next((index for index, action in enumerate(spec.actions)
                   if action.actor == actor.id and action.type == "lane_change"),
                  next((index for index, action in enumerate(spec.actions) if action.actor == actor.id), None))
    if probe is None:
        return "chỉnh ds_m của tác nhân hoặc thời điểm hành động của nó.", None
    start_time = spec.actions[change].at_time_s if change is not None else 0.0
    what = f"{spec.actions[change].type} at_time_s" if change is not None else ""
    delays = (0.0, 0.5, -0.5, 1.0, -1.0, 1.5, 2.0, 3.0) if change is not None else (0.0,)
    # Smallest change first, in both directions (2 m on the start counts like 0.5 s on the lane change); then, for an
    # actor placed far away, starts near the ego.
    nearby = sorted(((abs(step) + abs(delay) * 2, actor.ds_m + step * 2.0, delay)
                     for step in range(-20, 21) for delay in delays if step or delay), key=lambda item: item[0])
    near_ego = sorted(((abs(ds - 10.0) / 2 + abs(delay) * 2, ds, delay)
                       for ds in (float(value) for value in range(-10, 42, 2)) for delay in delays), key=lambda item: item[0])
    tries = [item for item in nearby[:MAX_NEARBY_TRIES] + near_ego[:MAX_NEARBY_TRIES] if start_time + item[2] >= 0]
    for _, ds, delay in tries:
        actions = list(spec.actions)
        if change is not None:
            actions[change] = actions[change].model_copy(update={"at_time_s": start_time + delay})
        actors = [item.model_copy(update={"ds_m": ds}) if item.id == actor.id else item for item in spec.actors]
        changed = spec.model_copy(update={"actors": actors, "actions": actions})
        if probe(changed):
            when = start_time + delay
            if change is None:
                return (f"đặt {actor.id} ds_m={ds:g} (đã thử bằng mô phỏng: đạt).",
                        (changed, f"{actor.id} xuất phát ds_m={ds:g}"))
            return (f"đặt {actor.id} ds_m={ds:g} và {what}={when:g} (đã thử bằng mô phỏng: đạt).",
                    (changed, f"{actor.id} xuất phát ds_m={ds:g}, {spec.actions[change].type} lúc {when:g} s"))
    if adjust_speed and actor.speed_kmh >= spec.ego.speed_kmh:
        # Moving ds_m alone cannot make a fast actor close in front *and* give the ego a finite TTC. Keep the
        # manoeuvre and search slower starting speeds; a speed action that maintained the old speed follows it.
        targets = {id(action) for action in spec.actions if action.actor == actor.id and action.type == "speed"
                   and action.target_speed_kmh is not None and action.target_speed_kmh >= actor.speed_kmh}
        start_offsets = sorted((float(ds) for ds in range(-10, 42, 2)), key=lambda ds: abs(ds - actor.ds_m))
        for speed in (spec.ego.speed_kmh - 10, spec.ego.speed_kmh - 20, spec.ego.speed_kmh - 30):
            if speed <= 0:
                continue
            for ds in start_offsets:
                actors = [item.model_copy(update={"ds_m": ds, "speed_kmh": speed}) if item.id == actor.id else item
                          for item in spec.actors]
                actions = [item.model_copy(update={"target_speed_kmh": speed}) if id(item) in targets else item
                           for item in spec.actions]
                changed = spec.model_copy(update={"actors": actors, "actions": actions})
                if probe(changed):
                    return (f"đặt {actor.id} ds_m={ds:g}, speed_kmh={speed:g}"
                            " (đã thử bằng mô phỏng: đạt).",
                            (changed, f"{actor.id} xuất phát ds_m={ds:g}, chạy {speed:g} km/h"))
    return "mô phỏng chưa tìm được số đạt tại vị trí này: chọn ego.start khác bằng find_locations.", None


def _mirror(spec: ScenarioSpec, actor_id: str) -> tuple:
    """The actor on the other side of the ego (the side that has a lane), its explicit lane changes mirrored too."""
    swap = {"left": "right", "right": "left"}
    actors = [item.model_copy(update={"lane_offset": -item.lane_offset}) if item.id == actor_id else item for item in spec.actors]
    actions = [action.model_copy(update={"direction": swap.get(action.direction, action.direction)})
               if action.actor == actor_id and action.type == "lane_change" else action for action in spec.actions]
    lane = next(item.lane_offset for item in actors if item.id == actor_id)
    return spec.model_copy(update={"actors": actors, "actions": actions}), f"{actor_id} sang làn phía có thật (lane_offset {lane:+d})"


def _overtake_hint(spec: ScenarioSpec, record, outcome) -> str:
    """Speed (or start) that puts the actor ahead of the ego when it changes lanes."""
    entry = record.in_path_first_s or 1.0
    actor = next(item for item in spec.actors if item.id == spec.critical_actor)
    ego_kmh = spec.ego.speed_kmh
    # Ahead by a few metres when merging: start offset + (v_actor - v_ego) * t >= margin.
    margin = 8.0
    needed = ego_kmh + (margin - actor.ds_m) / entry * 3.6
    return (f"tạt đầu là vào làn ego ở PHÍA TRƯỚC ego: đặt ds_m >= {margin + (ego_kmh - actor.speed_kmh) / 3.6 * entry:.0f} m "
            f"với tốc độ hiện tại, hoặc giữ ds_m={actor.ds_m:g} nhưng tác nhân phải >= {needed:.0f} km/h để vượt lên trước "
            "khi đổi làn; sau khi vào làn thì giảm tốc xuống chậm hơn ego")


def _crossing_hint(spec: ScenarioSpec, record) -> str:
    """Where (or when) a pedestrian must start so that it steps into the ego's lane ahead of the ego."""
    entry = record.in_path_first_s or 1.0
    walk = min((action.at_time_s for action in spec.actions if action.actor == spec.critical_actor and action.type == "speed"
                and (action.target_speed_kmh or 0) > 0), default=0.0)
    actor = next(item for item in spec.actors if item.id == spec.critical_actor)
    margin = 8.0  # the ego's front still this far short of the pedestrian when it steps in
    return (f"người đi bộ phải bước vào làn ego khi ego còn ở phía trước nó: đặt ds_m >= "
            f"{spec.ego.speed_kmh / 3.6 * entry + margin:.0f} m (hiện {actor.ds_m:g} m), hoặc cho hành động speed bắt đầu "
            f"sớm hơn {walk:g} s, hoặc đi nhanh hơn; không đổi làn, không đổi road_edge")


def _ttc(record) -> str:
    return f"{record.min_ttc_s:.1f} s" if record.min_ttc_at_s is not None else "không có"


def _plan_checks(spec: ScenarioSpec, plan: CasePlan, actors: list[ResolvedActor], graph: LaneGraph, ego: ResolvedActor,
                 outcome, probe=None) -> list[ValidationIssue]:
    """What the case plan fixed must show in the scenario: actor kinds, behaviour, side, road, ego speed."""
    issues: list[ValidationIssue] = []
    critical = next(actor for actor in actors if actor.id == spec.critical_actor)
    record = outcome.interactions[spec.critical_actor]
    if critical.kind != plan.critical_actor_kind:
        issues.append(_issue("PLAN_ACTOR_MISMATCH", f"case_plan cần xe gây sự cố loại {plan.critical_actor_kind}; "
                             f"{critical.id} là {critical.kind}: chọn blueprint loại {plan.critical_actor_kind}.", "actors"))
    missing = Counter(plan.supporting_actor_kinds) - Counter(actor.kind for actor in actors if actor.id != critical.id)
    if missing:
        issues.append(_issue("PLAN_ACTOR_MISSING", "case_plan cần thêm xe phụ: " + ", ".join(
            f"{count} xe {kind}" for kind, count in missing.items()) + ".", "actors"))
    low, high = plan.speed_bounds()
    if not low - 1e-6 <= spec.ego.speed_kmh <= high + 1e-6:
        issues.append(_issue("PLAN_SPEED_MISMATCH", f"Ego chạy {spec.ego.speed_kmh:g} km/h, case_plan cho phép {low:g}-{high:g} "
                             "km/h.", "ego.speed_kmh"))
    issues += _behaviour(spec, plan, actors, critical, record)
    issues += _hazard_facts(spec, plan, record, outcome)
    way = graph.path(ego.road_id, ego.lane_id, ego.s, ahead=400.0)
    if way is not None and plan.road in ("curve", "straight"):
        turn = way.heading_change(0.0, 120.0)
        if turn < 15.0 if plan.road == "curve" else turn >= 15.0:
            issues.append(_issue("PLAN_ROAD_MISMATCH", f"case_plan.road={plan.road} nhưng 120 m phía trước ego đổi hướng "
                                 f"{turn:.0f}°: chọn vị trí có tag {plan.road} bằng find_locations.", "ego.start"))
    if way is not None and plan.road in ("junction_approach", "intersection_4way_approach"):
        issues += _at_junction(spec, plan, graph, way, ego, record, probe)
    return issues


def _hazard_facts(spec: ScenarioSpec, plan: CasePlan, record, outcome) -> list[ValidationIssue]:
    """The gap and the critical actor's speed the description states, measured when the hazard starts."""
    if plan.hazard_gap_m is None and plan.critical_speed_kmh is None:
        return []
    hazard = hazard_s(spec, plan.behaviour, outcome)
    found = at_hazard(record, hazard, plan.behaviour) if hazard is not None else None
    if found is None:
        return []  # no hazard moment: measure_difficulty reports it
    gap, speed_kmh = found[0], found[1] * 3.6
    name, issues = spec.critical_actor, []
    if plan.hazard_gap_m is not None and abs(gap - plan.hazard_gap_m) > HAZARD_GAP_TOLERANCE_M:
        issues.append(_issue("PLAN_GAP_MISMATCH", (
            f"Lúc nguy hiểm xuất hiện ({hazard:g} s) đuôi {name} cách đầu ego {gap:.1f} m (dọc làn ego); mô tả yêu cầu "
            f"{plan.hazard_gap_m:g} m (±{HAZARD_GAP_TOLERANCE_M:g} m): chỉnh ds_m, tốc độ hoặc thời điểm hành động của "
            f"{name}."), "actors"))
    if plan.critical_speed_kmh is not None and abs(speed_kmh - plan.critical_speed_kmh) > HAZARD_SPEED_TOLERANCE_KMH:
        issues.append(_issue("PLAN_ACTOR_SPEED_MISMATCH", (
            f"Lúc nguy hiểm xuất hiện ({hazard:g} s) {name} chạy {speed_kmh:.0f} km/h; mô tả yêu cầu "
            f"{plan.critical_speed_kmh:g} km/h (±{HAZARD_SPEED_TOLERANCE_KMH:g}): chỉnh speed_kmh hoặc hành động speed "
            f"trước lúc đó."), "actors"))
    return issues


def at_hazard(record, hazard: float, behaviour: str) -> tuple[float, float] | None:
    """(gap m, critical actor's speed m/s) at the hazard moment; a pedestrian's speed is the top one it reaches in the
    second after (it starts running at the hazard and gets up to speed at WALKER_ACCEL_MPS2), as run_check measures."""
    found = record.at(hazard)
    if found is None or behaviour not in PEDESTRIAN_BEHAVIOURS:
        return found
    return found[0], max((step[2] for step in record.track if hazard <= step[0] <= hazard + 1.0 + 1e-6), default=found[1])


def _behaviour(spec: ScenarioSpec, plan: CasePlan, actors: list[ResolvedActor], critical: ResolvedActor,
               record) -> list[ValidationIssue]:
    """The critical actor does what the plan's behaviour says, checked on its start, its actions and the simulation."""
    behaviour, info = plan.behaviour, BEHAVIOURS[plan.behaviour]
    start = next(item for item in spec.actors if item.id == critical.id)
    own = [action for action in spec.actions if action.actor == critical.id]
    changes = [action for action in own if action.type == "lane_change"]
    first_change = min((action.at_time_s for action in changes), default=0.0)
    # A brake after the collision is no part of the incident (a slow cut-in hit before it brakes is a plain cut-in).
    hit = record.collision_at_s
    braking = [action for action in own if action.at_time_s >= first_change and (hit is None or action.at_time_s < hit) and (
        action.type == "brake_to_stop" or (action.type == "speed" and (action.target_speed_kmh or 0) <= start.speed_kmh / 2))]
    others = [item for item in spec.actors if item.id != critical.id]
    problems: list[str] = []
    if behaviour in PEDESTRIAN_BEHAVIOURS:
        if start.road_edge is None or start.ds_m <= 0:
            problems.append("phải đứng ở mép đường (road_edge) phía trước ego (ds_m > 0)")
        elif plan.side and start.road_edge != plan.side:
            problems.append(f"case_plan.side={plan.side}: road_edge phải là {plan.side}")
        if start.speed_kmh > 0 or not any(action.type == "speed" and (action.target_speed_kmh or 0) > 0 for action in own):
            problems.append("phải đứng yên (speed_kmh 0) rồi có hành động speed (target_speed_kmh > 0) để đi ngang qua đường")
        run = next((action.target_speed_kmh for action in own if action.type == "speed" and (action.target_speed_kmh or 0) > 0),
                   None)
        low, high = PEDESTRIAN_RUN_KMH
        if plan.critical_speed_kmh is None and run is not None and not low <= run <= high:
            problems.append(f"phải chạy lao qua đường, không đi bộ chậm: target_speed_kmh của hành động speed từ {low:g} "
                            f"đến {high:g} km/h (hiện {run:g})")
        if behaviour == "occluded_pedestrian" and not any(
                item.road_edge == start.road_edge and item.speed_kmh == 0 and kind_of_actor(actors, item.id) != "pedestrian"
                and 0 < start.ds_m - item.ds_m <= next(a.length_m for a in actors if a.id == item.id) / 2 + 3.0
                for item in others):
            problems.append("cần một xe đỗ cùng mép đường (road_edge, speed_kmh 0), ngay phía sau người đi bộ theo hướng "
                            "ego (ds_m của người đi bộ lớn hơn của xe đỗ, tối đa nửa thân xe + 3 m) để che khuất")
    elif behaviour in CUT_IN_FAMILY:
        if start.lane_offset == 0:
            problems.append("phải xuất phát ở làn kề (lane_offset ±1)")
        elif plan.side and (start.lane_offset > 0) != (plan.side == "left"):
            problems.append(f"case_plan.side={plan.side}: lane_offset phải là {'+1 (trái)' if plan.side == 'left' else '-1 (phải)'}")
        if not changes or record.ahead_at_entry is not True or not record.in_path_first_s:
            problems.append("phải lane_change direction=into_ego_lane và vào làn ego ở PHÍA TRƯỚC ego (hiện tại: "
                            + ("không đổi làn" if not changes else "vào làn ego ở phía sau" if record.ahead_at_entry is False
                               else "không vào làn ego") + ")")
        if behaviour == "overtake_cut_in" and start.ds_m >= 0:
            problems.append("phải xuất phát phía sau ego (ds_m < 0) rồi vượt lên")
        if behaviour == "cut_in_brake" and not braking:
            problems.append("sau khi vào làn và trước va chạm phải brake_to_stop (hoặc speed giảm còn <= nửa tốc độ)")
        if behaviour == "weaving" and len(changes) < 2:
            problems.append("cần ít nhất 2 lane_change (vào làn ego rồi ra lại)")
        if behaviour == "occluded_cut_in" and not any(
                item.lane_offset == start.lane_offset and 0 < item.ds_m < start.ds_m
                and next(a.kind for a in actors if a.id == item.id) in ("truck", "bus", "van") for item in others):
            problems.append("cần một xe lớn (truck/bus/van) cùng làn kề với critical, nằm giữa ego và critical (0 < ds_m < "
                            f"{start.ds_m:g})")
    else:  # in the ego's lane, ahead
        if start.lane_offset != 0 or start.ds_m <= 0:
            problems.append("phải ở cùng làn ego (lane_offset 0), phía trước (ds_m > 0)")
        if changes:
            problems.append("critical không đổi làn")
        if behaviour == "sudden_brake" and not braking:
            problems.append("phải brake_to_stop (hoặc speed giảm còn <= nửa tốc độ) trước va chạm")
        if behaviour == "slow_vehicle" and start.speed_kmh > 0.7 * spec.ego.speed_kmh and not braking:
            problems.append(f"phải chạy chậm hơn ego rõ rệt (<= {0.7 * spec.ego.speed_kmh:.0f} km/h)")
        if behaviour == "stopped_vehicle" and (start.speed_kmh > 0 or own):
            problems.append("phải đứng yên: speed_kmh = 0 và không có hành động")
        if behaviour == "cut_out_reveal" and not any(
                item.lane_offset == 0 and 0 < item.ds_m < start.ds_m
                and any(action.actor == item.id and action.type == "lane_change" for action in spec.actions) for item in others):
            problems.append("cần một xe phụ cùng làn ego, giữa ego và critical, có lane_change sang làn kề để lộ critical")
    issues: list[ValidationIssue] = []
    if problems:
        issues.append(_issue("PLAN_BEHAVIOUR_MISMATCH", f"case_plan.behaviour={behaviour} ({info.label}): {critical.id} "
                             + "; ".join(problems) + f". Cách dựng: {info.recipe}", "actions"))
    if record.ahead_at_min is False:
        issues.append(_issue("REAR_INCIDENT", f"Sự cố xảy ra với {critical.id} ở PHÍA SAU ego (đâm vào đuôi ego) nhưng "
                             f"behaviour={behaviour}: đặt tác nhân gây sự cố phía trước ego.", "actors"))
    return issues


def kind_of_actor(actors: list[ResolvedActor], actor_id: str) -> str | None:
    return next((item.kind for item in actors if item.id == actor_id), None)


def _at_junction(spec: ScenarioSpec, plan: CasePlan, graph: LaneGraph, way, ego: ResolvedActor, record,
                 probe=None) -> list[ValidationIssue]:
    ahead = way.junction_ahead(0.0, way.length)
    if ahead is None:
        return [_issue("PLAN_ROAD_MISMATCH", f"case_plan.road={plan.road} nhưng đường đi của ego không qua giao lộ nào: dùng "
                       f"find_locations tags=['{plan.road}'].", "ego.start")]
    distance, junction_id = ahead
    issues = []
    if plan.road == "intersection_4way_approach" and not graph.is_four_way(junction_id):
        issues.append(_issue("PLAN_ROAD_MISMATCH", f"case_plan cần ngã tư nhưng giao lộ phía trước ego (cách {distance:.0f} m) "
                             "không phải ngã tư: dùng find_locations tags=['intersection_4way_approach'].", "ego.start"))
    if record.ego_travel_at_min_m is not None:
        front = record.ego_travel_at_min_m + ego.length_m / 2
        if not distance - JUNCTION_BEFORE_M <= front <= distance + JUNCTION_INSIDE_M:
            moved = _move_start(spec, graph, ego, (distance - 12.5) - front) if probe is not None else None
            if moved is not None and not probe(moved[0]):
                moved = None
            site_hint = (" Vị trí này không thể tự dời mà vẫn giữ sự cố hợp lệ; chọn điểm ego khác bằng "
                         "find_locations với max_junction_ahead_m." if moved is None else "")
            issues.append(_issue("INCIDENT_NOT_AT_JUNCTION", f"case_plan cần giao lộ nhưng sự cố xảy ra khi ego đã đi {front:.0f} m, "
                                 f"còn giao lộ cách vị trí xuất phát {distance:.0f} m: sự cố phải xảy ra trong khoảng "
                                 f"{max(distance - JUNCTION_BEFORE_M, 0):.0f}-{distance + JUNCTION_INSIDE_M:.0f} m (chỉnh vị trí "
                                 "xuất phát của ego, thời điểm hoặc tốc độ)." + site_hint, "ego.start",
                                 moved))
    return issues


def _move_start(spec: ScenarioSpec, graph: LaneGraph, ego: ResolvedActor, shift: float) -> tuple | None:
    """The spec with the ego (and every actor placed relative to it) starting `shift` metres further along its lane;
    where the road does not go that far, the actions run that much later (shift > 0) or earlier (shift < 0) instead."""
    path = graph.path(ego.road_id, ego.lane_id, ego.s, ahead=max(shift, 0.0) + 1.0, behind=max(-shift, 0.0))
    if path is not None and 0 <= path.origin + shift <= path.length:
        point = path.point_at(path.origin + shift)
        start = spec.ego.start.model_copy(update={"road_id": point.road_id, "lane_id": point.lane_id, "s": point.s})
        changed = spec.model_copy(update={"ego": spec.ego.model_copy(update={"start": start})})
        return changed, f"ego xuất phát dời {shift:+.0f} m (road {point.road_id}, lane {point.lane_id}, s {point.s:g})"
    delay = round(shift / max(spec.ego.speed_kmh / 3.6, 0.1), 1)
    if spec.duration_s + delay > MAX_DURATION_S or any(action.at_time_s + delay < 0 for action in spec.actions):
        return None
    actions = [action.model_copy(update={"at_time_s": round(action.at_time_s + delay, 1)}) for action in spec.actions]
    changed = spec.model_copy(update={"actions": actions, "duration_s": max(MIN_DURATION_S, spec.duration_s + max(delay, 0.0))})
    return changed, f"mọi hành động {'lùi' if delay > 0 else 'sớm'} {abs(delay):g} s để sự cố xảy ra ở giao lộ"


MAX_TUNING_ROUNDS = 4


def tune(spec: ScenarioSpec, request: GenerationRequest, snapshots: list[SelectedSnapshot],
         graphs: dict[str, LaneGraph]) -> ScenarioPlan | ValidationResult:
    """Apply a simulation-verified fix, then recheck all issues; one fix may resolve several related symptoms.

    The LLM decides who does what where; this only moves starts, times and speeds. A plan lists what was tuned; a
    failure keeps the issues of the last spec tried."""
    from app.scenario.solve import collides_passively, solve

    notes: list[str] = []
    result: ScenarioPlan | ValidationResult = ValidationResult(valid=False)
    for _ in range(MAX_TUNING_ROUNDS + 1):
        result = check(spec, request, snapshots, graphs)
        if isinstance(result, ScenarioPlan) or not result.issues or not any(issue.fix is not None for issue in result.issues):
            break
        issue = next(issue for issue in result.issues if issue.fix is not None)
        spec = issue.fix
        notes.append(f"{issue.code}: {issue.fix_note}")
    snapshot = next((item for item in snapshots if item.ref.map_name == spec.map_name), None)
    if isinstance(result, ScenarioPlan) and (snapshot is None or collides_passively(result)):
        return result.model_copy(update={"tuning": notes})
    if snapshot is not None and spec.map_name in graphs and not _facts(spec, request, snapshot):
        # Every number at once, by simulation: for a valid scenario that CARLA would reject (no collision of the
        # non-reacting ego), or when the targeted fixes above were not enough.
        solved = solve(spec, request, snapshot, graphs[spec.map_name])
        if solved is not None:
            tuned = check(solved[0], request, snapshots, graphs)
            if isinstance(tuned, ScenarioPlan):
                return tuned.model_copy(update={"tuning": [*notes, *(f"SOLVER: {note}" for note in solved[1])]})
    if isinstance(result, ScenarioPlan):
        return result.model_copy(update={"tuning": notes})
    if notes:
        result.issues.append(_issue("TUNING_TRIED", "Hệ thống đã tự chỉnh số liệu: " + "; ".join(notes)
                                    + ". Vẫn còn các lỗi trên: sửa phần cấu trúc (làn, hành động, vị trí)."))
    return result
