"""Find the numbers of a composed scenario by simulation: one search for every behaviour, road and check.

The structure is given (by the LLM, or by the case plan's default composition): which actors, on which lane, doing
which manoeuvres in which order. Every number of that structure is a dimension of the search: where the ego starts
along its own lane, its speed (within the plan's tolerance), each actor's start offset and speed, each action's time,
target speed, rate and lane-change duration, and the scenario's duration. A seeded local search moves them until
`check` accepts the scenario, guided by how far the measured quantities are from what the checks ask. The checks stay
the only judge of validity: the search never relaxes them, and it knows no behaviour by name.

Once valid, the search prefers what the CARLA run will confirm: the non-reacting ego really collides with time to
spare, still does when the actions start a little earlier or later or the speeds differ a little, and nobody spawns
inside a junction or bumper to bumper. When the place itself cannot host the structure, other places with the same
road tags are tried.
"""

from __future__ import annotations

import hashlib
import math
import random
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

from app.catalog.models import SelectedSnapshot
from app.contracts import GenerationRequest
from app.scenario import check as checks
from app.scenario.explore import find_starts
from app.scenario.lanes import LaneGraph, Path
from app.scenario.physics import LANE_WIDTH_M, LIMITS, kind_of
from app.scenario.plan import BEHAVIOURS, CUT_IN_FAMILY, CasePlan
from app.scenario.simulate import SimulationError, simulate
from app.scenario.spec import ScenarioPlan, ScenarioSpec, StartLane, ValidationResult

# Search effort at one place, and the whole call's time.
MAX_EVALUATIONS = 400
STALL_EVALUATIONS = 60  # without progress: restart from the best point with wide steps
POLISH_EVALUATIONS = 60  # once sound, steps spent only on moving the numbers back towards the given ones
TIME_LIMIT_S = 15.0
MAX_SITES = 6
# How far the ego start may move along its own lane (m), and where actors may start relative to it.
SHIFT_RANGE_M = 150.0
DS_RANGE_M = (-80.0, 100.0)
# Perturbations the CARLA run meets: actions a little earlier or later, speeds a little off.
ROBUST_TIME_S = 0.3
ROBUST_SPEED = 0.05
# The passive collision must happen this long before the end to be recorded by ScenarioRunner.
COLLISION_SPARE_S = 1.5
# Bumper gap between any two vehicles at spawn, so CARLA can place them.
SPAWN_GAP_M = 2.0
# Cost of a broken scenario, by how far the check got: facts < placement < physics < simulation < measured issues.
FACTS_COST, PLACE_COST, PHYSICS_COST, SIMULATION_COST, ISSUE_COST = 10_000.0, 3_000.0, 2_500.0, 2_000.0, 100.0


@dataclass(frozen=True)
class Dim:
    key: tuple
    lo: float
    hi: float
    step: float

    def clamp(self, value: float) -> float:
        value = min(max(value, self.lo), self.hi)
        return round(round(value / self.step) * self.step, 3)


@dataclass(order=True)
class Score:
    cost: float  # 0 when `check` accepts the scenario
    fragility: float = 0.0  # 0 when CARLA should agree (only measured once valid)
    deviation: float = 0.0  # how far the numbers moved from the given ones: the smallest change wins a tie
    spec: ScenarioSpec | None = field(default=None, compare=False)


@dataclass
class Context:
    request: GenerationRequest
    snapshot: SelectedSnapshot
    graph: LaneGraph
    deadline: float
    evaluations: int = 0

    @property
    def plan(self) -> CasePlan:
        return self.request.case_plan

    def out_of_time(self) -> bool:
        return time.perf_counter() > self.deadline


# ---------------------------------------------------------------- evaluation


def _run(spec: ScenarioSpec, ctx: Context, difficulty: bool = True):
    """(cost, outcome, placed): cost 0 means `check` accepts it (without its difficulty when `difficulty` is False)."""
    ctx.evaluations += 1
    issues = checks._facts(spec, ctx.request, ctx.snapshot)
    if issues:
        return FACTS_COST + len(issues), None, None
    placed = checks._place(spec, ctx.request, ctx.snapshot, ctx.graph)
    if isinstance(placed, ValidationResult):
        return PLACE_COST + ISSUE_COST * len(placed.issues), None, None
    ego, actors = placed
    if checks._physics(spec, actors):
        return PHYSICS_COST, None, placed
    try:
        outcome = simulate(ego, actors, spec.actions, spec.duration_s, ctx.graph)
    except SimulationError:
        return SIMULATION_COST, None, placed
    issues = [pair for pair in outcome.initial_overlaps]
    issues += checks._incident(spec, outcome, plan=ctx.plan)
    issues += checks._plan_checks(spec, ctx.plan, actors, ctx.graph, ego, outcome)
    if issues:
        return ISSUE_COST * len(issues) + _shortfall(spec, ctx, outcome, ego), outcome, placed
    if not difficulty:
        return 0.0, outcome, placed
    found = checks.measure_difficulty(spec, ctx.request, ctx.snapshot, ctx.graph, ego, actors, outcome)
    if found.issues:
        return ISSUE_COST + 10.0 * found.shortfall_s, outcome, placed
    return 0.0, outcome, placed


def _shortfall(spec: ScenarioSpec, ctx: Context, outcome, ego) -> float:
    """How far the measured incident is from what the checks ask, in metres and seconds: the search's slope between
    two scenarios with the same number of issues."""
    plan = ctx.plan
    record = outcome.interactions[spec.critical_actor]
    if record.in_path_first_s is None:
        return 50.0 + 5.0 * record.min_lateral_m
    total = 0.0
    latest = spec.duration_s - checks.MIN_OBSERVE_S
    cut_in = plan.behaviour in CUT_IN_FAMILY
    if cut_in:
        total += max(0.0, 3.0 - (record.entry_offset_m or 0.0)) * (3.0 if record.ahead_at_entry is False else 1.0)
        if record.ahead_at_entry and record.entry_gap_m is not None:
            limit = max(checks.CUT_IN_MIN_GAP_M, checks.CUT_IN_HEADWAY_S * (record.entry_ego_mps or 0.0))
            total += max(0.0, record.entry_gap_m - limit)
    if plan.expected == "collision":
        if record.collision_at_s is None or record.collision_at_s > latest:
            total += 5.0 + (record.gap_at_min_m if record.gap_at_min_m is not None else 20.0)
    elif record.min_ttc_at_s is None:
        total += 20.0 + max(0.0, record.entry_offset_m or 0.0) / 2
    else:
        total += 3.0 * max(0.0, record.min_ttc_s - checks.TTC_CRITICAL_S) + 3.0 * max(0.0, record.min_ttc_at_s - latest)
    total += max(0.0, (record.distance_at_min_m or 0.0) - checks.MAX_VIEW_M)
    if plan.road in ("junction_approach", "intersection_4way_approach") and record.ego_travel_at_min_m is not None:
        way = ctx.graph.path(ego.road_id, ego.lane_id, ego.s, ahead=400.0)
        ahead = way.junction_ahead(0.0, way.length) if way is not None else None
        if ahead is not None:
            front = record.ego_travel_at_min_m + ego.length_m / 2
            low, high = ahead[0] - checks.JUNCTION_BEFORE_M, ahead[0] + checks.JUNCTION_INSIDE_M
            total += max(0.0, low - front, front - high) / 2
    for name, other in outcome.interactions.items():
        if name != spec.critical_actor and (other.collision_at_s is not None or other.min_ttc_s < checks.SIDE_TTC_S):
            total += 5.0 + max(0.0, checks.SIDE_TTC_S - other.min_ttc_s)
    return total


def _collides(spec: ScenarioSpec, outcome) -> bool:
    record = outcome.interactions[spec.critical_actor]
    return record.collision_at_s is not None and record.collision_at_s <= spec.duration_s - COLLISION_SPARE_S


def collides_passively(plan: ScenarioPlan) -> bool:
    """Does the checked plan's non-reacting ego collide early enough for the CARLA run to confirm it?"""
    at = plan.metrics.get("collision_at_s")
    return isinstance(at, (int, float)) and at <= plan.duration_s - COLLISION_SPARE_S


def _perturbed(spec: ScenarioSpec) -> list[ScenarioSpec]:
    """The same scenario as CARLA may play it: actions a little earlier or later, speeds a little off."""
    def shifted(delta: float) -> ScenarioSpec:
        top = spec.duration_s - 0.1
        return spec.model_copy(update={"actions": [
            action.model_copy(update={"at_time_s": round(min(max(action.at_time_s + delta, 0.0), top), 1)})
            for action in spec.actions]})

    def scaled(ego: float, actors: float) -> ScenarioSpec:
        return spec.model_copy(update={
            "ego": spec.ego.model_copy(update={"speed_kmh": round(spec.ego.speed_kmh * ego, 1)}),
            "actors": [actor.model_copy(update={"speed_kmh": round(actor.speed_kmh * actors, 1)}) for actor in spec.actors]})

    return [shifted(ROBUST_TIME_S), shifted(-ROBUST_TIME_S), scaled(1 + ROBUST_SPEED, 1.0), scaled(1.0, 1 - ROBUST_SPEED)]


def _spawn_problems(ego, actors) -> int:
    """Vehicles CARLA may fail to place: inside a junction, or bumper to bumper with another one in the same lane."""
    bodies = [ego, *actors]
    count = 0
    for i, a in enumerate(bodies):
        for b in bodies[i + 1:]:
            if (a.road_id, a.lane_id) == (b.road_id, b.lane_id) and abs(a.s - b.s) < (a.length_m + b.length_m) / 2 + SPAWN_GAP_M:
                count += 1
    return count


def evaluate(spec: ScenarioSpec, ctx: Context, deviation: float = 0.0) -> Score:
    cost, outcome, placed = _run(spec, ctx)
    if cost > 0:
        return Score(cost, 0.0, deviation, spec)
    fragility = 0.0 if _collides(spec, outcome) else 3.0
    ego, actors = placed
    fragility += _spawn_problems(ego, actors) + sum(_in_junction(ctx.graph, body) for body in (ego, *actors))
    for variant in _perturbed(spec):
        # The level's margin (checks.LEVEL_MARGIN_S) covers these small changes; only the collision is checked again.
        varied, varied_outcome, _ = _run(variant, ctx, difficulty=False)
        fragility += 0.0 if varied == 0 and _collides(variant, varied_outcome) else 1.0
    return Score(0.0, fragility, deviation, spec)


def structural_problems(spec: ScenarioSpec, plan: CasePlan, kinds: dict[str, str]) -> list[str]:
    """What no number can fix in this structure for the plan's behaviour (`kinds`: actor id -> kind)."""
    critical = next((item for item in spec.actors if item.id == spec.critical_actor), None)
    if critical is None:
        return ["critical_actor không phải tác nhân"]
    own = [action for action in spec.actions if action.actor == critical.id]
    changes = [action for action in own if action.type == "lane_change"]
    towards = "right" if critical.lane_offset > 0 else "left"
    problems = []
    if critical.lane_offset and not any(item.direction in ("into_ego_lane", towards) for item in changes):
        problems.append(f"{critical.id} ở làn khác và không có lane_change vào làn ego")
    if kinds.get(critical.id) != plan.critical_actor_kind:
        problems.append(f"{critical.id} không phải loại {plan.critical_actor_kind}")
    others = [kinds.get(item.id) for item in spec.actors if item.id != critical.id]
    if any(others.count(kind) < plan.supporting_actor_kinds.count(kind) for kind in set(plan.supporting_actor_kinds)):
        problems.append("thiếu xe phụ case_plan yêu cầu")
    behaviour = plan.behaviour
    if behaviour in CUT_IN_FAMILY:
        if critical.lane_offset == 0:
            problems.append(f"{critical.id} phải xuất phát ở làn kề")
        if behaviour == "weaving" and len(changes) < 2:
            problems.append("weaving cần ít nhất 2 lane_change")
        if behaviour == "occluded_cut_in" and not any(
                item.lane_offset == critical.lane_offset and kinds.get(item.id) in ("truck", "bus", "van")
                for item in spec.actors if item.id != critical.id):
            problems.append("occluded_cut_in cần xe lớn cùng làn kề với critical")
    else:
        if critical.lane_offset != 0 or changes:
            problems.append(f"{critical.id} phải ở làn ego và không đổi làn")
        if behaviour in ("sudden_brake",) and not any(item.type in ("brake_to_stop", "speed") for item in own):
            problems.append("sudden_brake cần hành động giảm tốc")
        if behaviour == "cut_out_reveal" and not any(
                item.lane_offset == 0 and any(a.actor == item.id and a.type == "lane_change" for a in spec.actions)
                for item in spec.actors if item.id != critical.id):
            problems.append("cut_out_reveal cần xe phụ cùng làn ego có lane_change")
    if behaviour == "cut_in_brake" and not any(item.type in ("brake_to_stop", "speed") for item in own):
        problems.append("cut_in_brake cần hành động phanh sau khi vào làn")
    return problems


def _in_junction(graph: LaneGraph, body) -> bool:
    found = graph.locate(body.road_id, body.lane_id, body.s)
    return bool(found and found.point.is_junction)


# ---------------------------------------------------------------- dimensions


def _limits_of(spec: ScenarioSpec, ctx: Context, actor_id: str):
    vehicles = {item.id: item for item in ctx.snapshot.catalog.vehicles}
    actor = next(item for item in spec.actors if item.id == actor_id)
    return LIMITS[kind_of(vehicles[actor.blueprint_id]) or "car"]


def _dims(spec: ScenarioSpec, ctx: Context, way: Path | None) -> list[Dim]:
    dims: list[Dim] = []
    if way is not None:
        dims.append(Dim(("shift",), -min(SHIFT_RANGE_M, way.origin), min(SHIFT_RANGE_M, max(way.length - way.origin, 0.0)), 2.0))
    target = ctx.plan.ego_speed_kmh
    tolerance = checks.PLAN_SPEED_TOLERANCE_KMH
    dims.append(Dim(("ego_speed",), max(5.0, target - tolerance), min(LIMITS["car"].max_speed_kmh, target + tolerance), 1.0))
    for index, actor in enumerate(spec.actors):
        limits = _limits_of(spec, ctx, actor.id)
        dims.append(Dim(("ds", index), *DS_RANGE_M, 0.5))
        dims.append(Dim(("speed", index), 0.0, limits.max_speed_kmh, 1.0))
    for index, action in enumerate(spec.actions):
        if action.actor not in {item.id for item in spec.actors}:
            continue
        limits = _limits_of(spec, ctx, action.actor)
        dims.append(Dim(("at", index), 0.0, checks.MAX_DURATION_S - 1.0, 0.1))
        if action.type == "lane_change":
            shortest = math.ceil(LANE_WIDTH_M / limits.max_lateral_mps * 10 - 1e-9) / 10
            dims.append(Dim(("lane_change", index), shortest, max(3 * shortest, 6.0), 0.1))
        else:
            top = limits.max_decel_mps2 if action.type == "brake_to_stop" else max(limits.max_accel_mps2, limits.max_decel_mps2)
            dims.append(Dim(("rate", index), 0.5, top, 0.1))
            if action.type == "speed":
                dims.append(Dim(("target", index), 0.0, limits.max_speed_kmh, 1.0))
    dims.append(Dim(("duration",), checks.MIN_DURATION_S, checks.MAX_DURATION_S, 0.5))
    return dims


def _values(spec: ScenarioSpec, ctx: Context, dims: list[Dim]) -> list[float]:
    values = []
    for dim in dims:
        kind, *rest = dim.key
        index = rest[0] if rest else None
        if kind == "shift":
            value = 0.0
        elif kind == "ego_speed":
            value = spec.ego.speed_kmh
        elif kind == "ds":
            value = spec.actors[index].ds_m
        elif kind == "speed":
            value = spec.actors[index].speed_kmh
        elif kind == "at":
            value = spec.actions[index].at_time_s
        elif kind == "lane_change":
            value = spec.actions[index].duration_s or dim.lo
        elif kind == "rate":
            value = abs(spec.actions[index].acceleration_mps2 or dim.hi)
        elif kind == "target":
            value = spec.actions[index].target_speed_kmh or 0.0
        else:
            value = spec.duration_s
        values.append(dim.clamp(value))
    return values


def _apply(base: ScenarioSpec, dims: list[Dim], values: list[float], way: Path | None) -> ScenarioSpec:
    """The base structure with these numbers; each actor's actions keep their order and never overlap a lane change."""
    data = base.model_dump()
    for dim, value in zip(dims, values, strict=True):
        kind, *rest = dim.key
        index = rest[0] if rest else None
        if kind == "shift" and value and way is not None:
            point = way.point_at(way.origin + value)
            data["ego"]["start"] = {"road_id": point.road_id, "lane_id": point.lane_id, "s": point.s}
        elif kind == "ego_speed":
            data["ego"]["speed_kmh"] = value
        elif kind == "ds":
            data["actors"][index]["ds_m"] = value
        elif kind == "speed":
            data["actors"][index]["speed_kmh"] = value
        elif kind == "at":
            data["actions"][index]["at_time_s"] = value
        elif kind == "lane_change":
            data["actions"][index]["duration_s"] = value
        elif kind == "rate":
            data["actions"][index]["acceleration_mps2"] = value
        elif kind == "target":
            data["actions"][index]["target_speed_kmh"] = value
        elif kind == "duration":
            data["duration_s"] = value
    earliest: dict[str, float] = {}
    for action in data["actions"]:
        at = max(action["at_time_s"], earliest.get(action["actor"], 0.0))
        action["at_time_s"] = round(min(at, checks.MAX_DURATION_S - 1.5), 1)
        after = action["at_time_s"] + (action["duration_s"] + 0.2 if action["type"] == "lane_change" else 0.0)
        earliest[action["actor"]] = after
    last = max((action["at_time_s"] for action in data["actions"]), default=0.0)
    data["duration_s"] = min(max(data["duration_s"], last + 1.5, checks.MIN_DURATION_S), checks.MAX_DURATION_S)
    return ScenarioSpec.model_validate(data)


# ---------------------------------------------------------------- search


def _ego_way(spec: ScenarioSpec, graph: LaneGraph) -> Path | None:
    start = spec.ego.start
    return graph.path(start.road_id, start.lane_id, start.s, ahead=SHIFT_RANGE_M + 2.0, behind=SHIFT_RANGE_M)


def search(spec: ScenarioSpec, ctx: Context, rng: random.Random, budget: int = MAX_EVALUATIONS) -> Score:
    """The best scenario found from `spec`'s structure and place (its cost 0 when valid)."""
    way = _ego_way(spec, ctx.graph)
    dims = _dims(spec, ctx, way)
    current = _values(spec, ctx, dims)
    origin = list(current)

    def deviation(values: list[float]) -> float:
        return sum(abs(a - b) / (dim.hi - dim.lo) for a, b, dim in zip(values, origin, dims, strict=True) if dim.hi > dim.lo)

    best = evaluate(_apply(spec, dims, current, way), ctx)
    best_values, steps = current, [0.25] * len(dims)
    stalled, polish = 0, POLISH_EVALUATIONS
    for _ in range(budget):
        if best.cost == 0 and best.fragility == 0:
            # Sound already: a few more steps only to bring the numbers back towards the given ones.
            polish -= 1
        if polish < 0 or ctx.out_of_time():
            break
        if stalled >= STALL_EVALUATIONS:
            current, steps, stalled = list(best_values), [0.5] * len(dims), 0
        moved = rng.sample(range(len(dims)), k=min(len(dims), rng.choice((1, 1, 2, 3))))
        trial = list(current)
        for i in moved:
            dim = dims[i]
            trial[i] = dim.clamp(trial[i] + rng.gauss(0.0, steps[i]) * (dim.hi - dim.lo))
        if trial == current:
            continue
        score = evaluate(_apply(spec, dims, trial, way), ctx, deviation(trial))
        improved = (score.cost, score.fragility) < (best.cost, best.fragility) or (
            score.cost == best.cost == 0 and score.fragility == best.fragility and score.deviation < best.deviation)
        # An invalid scenario also moves on equal cost: the issue count is flat over wide ranges of numbers.
        if improved or (score.cost == best.cost > 0 and score.fragility == best.fragility):
            current, best_values, best = trial, trial, score
            for i in moved:
                steps[i] = min(steps[i] * (1.4 if improved else 1.0), 0.6)
            stalled = 0 if improved else stalled + 1
        else:
            for i in moved:
                steps[i] = max(steps[i] * 0.85, 0.01)
            stalled += 1
    return best


def _seed(spec: ScenarioSpec, request: GenerationRequest) -> int:
    text = f"{request.seed}:{request.case_plan.case_no}:{spec.model_dump_json()}"
    return int(hashlib.sha256(text.encode()).hexdigest()[:12], 16)


def sites(plan: CasePlan, graph: LaneGraph, seed: int | None, lane_sides: set[int] | None = None) -> Iterator[StartLane]:
    """Places on the map with what the plan needs: its road tags and, for a manoeuvre from a next lane, that lane on
    the planned side (or on the side of `lane_sides`, the offsets the structure uses) long enough ahead."""
    tags = sorted(plan.needed_tags())
    side = None
    if BEHAVIOURS[plan.behaviour].adjacent_lane:
        wanted = plan.side or ({1: "left", -1: "right"}.get(next(iter(lane_sides))) if lane_sides and len(lane_sides) == 1 else None)
        side = wanted or "either"
    found = find_starts(graph, tags=tags, min_path_m=150.0, adjacent_lane=side, min_adjacent_m=60.0 if side else None,
                        seed=seed, limit=50)["starts"]
    if plan.road in ("junction_approach", "intersection_4way_approach"):
        # The incident happens near the junction: starts some way before it leave room for the manoeuvre.
        found.sort(key=lambda item: abs((item["junction_ahead_m"] or 0.0) - 60.0))
    for item in found:
        yield StartLane(road_id=item["road_id"], lane_id=item["lane_id"], s=item["s"])


def solve(spec: ScenarioSpec, request: GenerationRequest, snapshot: SelectedSnapshot, graph: LaneGraph, *,
          time_limit_s: float = TIME_LIMIT_S, other_sites: bool = True) -> tuple[ScenarioSpec, list[str]] | None:
    """Numbers (and, failing that, another place with the same tags) for which `check` accepts this structure."""
    vehicles = {item.id: kind_of(item) for item in snapshot.catalog.vehicles}
    if structural_problems(spec, request.case_plan, {item.id: vehicles.get(item.blueprint_id) for item in spec.actors}):
        return None
    ctx = Context(request, snapshot, graph, time.perf_counter() + time_limit_s)
    rng = random.Random(_seed(spec, request))
    best = search(spec, ctx, rng)
    if best.cost == 0:
        return best.spec, describe_changes(spec, best.spec)
    if not other_sites:
        return None
    offsets = {actor.lane_offset for actor in spec.actors if actor.lane_offset}
    here = (spec.ego.start.road_id, spec.ego.start.lane_id)
    tried = 0
    for start in sites(request.case_plan, graph, request.seed, offsets):
        if ctx.out_of_time() or tried >= MAX_SITES:
            break
        if (start.road_id, start.lane_id) == here:
            continue
        tried += 1
        moved = spec.model_copy(update={"ego": spec.ego.model_copy(update={"start": start})})
        found = search(moved, ctx, rng, budget=MAX_EVALUATIONS // 2)
        if found.cost == 0:
            return found.spec, [f"vị trí ban đầu không dựng được: ego xuất phát ở road {start.road_id}, lane {start.lane_id}"
                                f", s {start.s:g} (cùng loại đường)", *describe_changes(moved, found.spec)]
    return None


def describe_changes(before: ScenarioSpec, after: ScenarioSpec) -> list[str]:
    notes = []
    if before.ego.start != after.ego.start:
        start = after.ego.start
        notes.append(f"ego xuất phát ở road {start.road_id}, lane {start.lane_id}, s {start.s:g}")
    if before.ego.speed_kmh != after.ego.speed_kmh:
        notes.append(f"ego {after.ego.speed_kmh:g} km/h")
    for old, new in zip(before.actors, after.actors, strict=True):
        if (old.ds_m, old.speed_kmh) != (new.ds_m, new.speed_kmh):
            notes.append(f"{new.id} xuất phát ds_m={new.ds_m:g}, {new.speed_kmh:g} km/h")
    for old, new in zip(before.actions, after.actions, strict=True):
        if old != new:
            values = [f"lúc {new.at_time_s:g} s"]
            if new.type == "lane_change":
                values.append(f"trong {new.duration_s:g} s")
            if new.type == "speed":
                values.append(f"tới {new.target_speed_kmh:g} km/h")
            if new.acceleration_mps2 is not None:
                values.append(f"{new.acceleration_mps2:g} m/s²")
            notes.append(f"{new.actor} {new.type} " + ", ".join(values))
    if before.duration_s != after.duration_s:
        notes.append(f"thời lượng {after.duration_s:g} s")
    return notes
