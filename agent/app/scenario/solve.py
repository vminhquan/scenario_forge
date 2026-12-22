"""Tìm các con số của một kịch bản đã soạn bằng mô phỏng: một phép tìm kiếm chung cho mọi behaviour, loại đường và check.

Cấu trúc đã cho sẵn (do LLM, hoặc do cách soạn mặc định của case plan): những actor nào, ở lane nào, làm những thao
tác nào theo thứ tự nào. Mỗi con số của cấu trúc đó là một chiều của phép tìm kiếm: ego xuất phát ở đâu dọc lane của
nó, tốc độ ego (trong dung sai của plan), độ lệch xuất phát và tốc độ của từng actor, thời điểm, tốc độ đích, gia tốc
và thời lượng lane change của từng action, và thời lượng kịch bản. Một phép tìm kiếm cục bộ có seed dịch chuyển các
số này cho đến khi `check` chấp nhận kịch bản, dẫn hướng bởi độ chênh giữa các đại lượng đo được và yêu cầu của các
check. Các check vẫn là trọng tài duy nhất về tính hợp lệ: phép tìm kiếm không bao giờ nới lỏng chúng, và nó không
biết behaviour nào theo tên.

Hợp lệ bao gồm cả những gì lần chạy CARLA phải xác nhận (check.passive_collision_problems): ego không phản ứng thật sự
va chạm, chắc chắn và còn dư thời gian, kể cả khi các action bắt đầu sớm hoặc muộn hơn một chút hay ego nhanh hoặc
chậm hơn một chút; và lane phía sau đủ dài để mọi xe chạy ổn định trước hazard (check.lead_in).
Trong các kịch bản hợp lệ, phép tìm kiếm ưu tiên không ai spawn trong junction hay sát cản nhau.
Khi chính vị trí đó không chứa được cấu trúc, các vị trí khác có cùng road tag sẽ được thử.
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
from app.scenario import scene
from app.scenario.explore import find_starts
from app.scenario.lanes import LaneGraph, Path
from app.scenario.physics import LANE_WIDTH_M, LIMITS, WALKER_ACCEL_MPS2, blueprints, kind_of, size
from app.scenario.plan import BEHAVIOURS, CUT_IN_FAMILY, PEDESTRIAN_BEHAVIOURS, PEDESTRIAN_RUN_KMH, CasePlan
from app.scenario.simulate import SimulationError, simulate
from app.scenario.spec import ScenarioPlan, ScenarioSpec, StartLane, ValidationResult

# Công sức tìm kiếm tại một vị trí, và thời gian của cả lần gọi.
MAX_EVALUATIONS = 400
STALL_EVALUATIONS = 60  # không tiến triển: khởi động lại từ điểm tốt nhất với bước rộng
POLISH_EVALUATIONS = 60  # khi đã ổn, số bước chỉ dùng để kéo các con số về gần giá trị đã cho
TIME_LIMIT_S = 15.0
MAX_SITES = 6
# Điểm xuất phát của ego được dời bao xa dọc lane của nó (m), và actor được xuất phát ở đâu so với ego.
SHIFT_RANGE_M = 150.0
DS_RANGE_M = (-80.0, 100.0)
# Khoảng cách cản-cản giữa hai xe bất kỳ lúc spawn, để CARLA đặt được chúng.
SPAWN_GAP_M = 2.0
# Chi phí của kịch bản hỏng, theo mức check đi được tới đâu: facts < placement < physics < simulation < issue đo được.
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
    cost: float  # 0 khi `check` chấp nhận kịch bản
    fragility: float = 0.0  # 0 khi CARLA hẳn sẽ đồng ý (chỉ đo khi đã hợp lệ)
    deviation: float = 0.0  # các con số đã dời bao xa so với giá trị đã cho: khi hòa, thay đổi nhỏ nhất thắng
    spec: ScenarioSpec | None = field(default=None, compare=False)


@dataclass
class Context:
    request: GenerationRequest
    snapshot: SelectedSnapshot
    graph: LaneGraph
    deadline: float
    evaluations: int = 0
    # t_avail đo được ở lần đánh giá gần nhất, nếu đi được tới đó (mọi check trước đã qua); nếu không thì None.
    measured: float | None = None

    @property
    def plan(self) -> CasePlan:
        return self.request.case_plan

    def out_of_time(self) -> bool:
        return time.perf_counter() > self.deadline


# ---------------------------------------------------------------- đánh giá


def _run(spec: ScenarioSpec, ctx: Context):
    """(cost, outcome, placed): cost 0 nghĩa là `check` chấp nhận."""
    ctx.evaluations += 1
    ctx.measured = None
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
    issues = list(outcome.initial_overlaps)
    issues += checks._incident(spec, outcome, plan=ctx.plan)
    issues += checks._plan_checks(spec, ctx.plan, actors, ctx.graph, ego, outcome)
    if issues:
        return ISSUE_COST * len(issues) + _shortfall(spec, ctx, outcome, ego), outcome, placed
    found = checks.measure_difficulty(spec, ctx.request, ctx.snapshot, ctx.graph, ego, actors, outcome)
    ctx.measured = found.t_avail_s
    # Đúng sự cố nhưng chỉ quá dễ hoặc quá khó thì gần hợp lệ hơn mọi kịch bản có issue ở trên (ví dụ một cut-in chậm
    # chỉ phanh sau cú va): đặt dưới ISSUE_COST, để phép tìm kiếm không đổi cái này lấy cái kia.
    if found.issues:
        return ISSUE_COST / 2 + 10.0 * found.shortfall_s, outcome, placed
    problems = checks.passive_collision_problems(spec, ctx.request, ctx.snapshot, ctx.graph, found.hazard_s, outcome)
    if problems:
        return ISSUE_COST / 4 + 2.0 * len(problems), outcome, placed
    if checks.lead_in(ctx.graph, ego, actors, found.hazard_s) is None:
        return ISSUE_COST / 4, outcome, placed
    return 0.0, outcome, placed


def _shortfall(spec: ScenarioSpec, ctx: Context, outcome, ego) -> float:
    """Sự cố đo được cách yêu cầu của các check bao xa, tính bằng mét và giây: độ dốc cho phép tìm kiếm giữa hai
    kịch bản có cùng số issue."""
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
    if record.min_ttc_at_s is None:
        total += 20.0 + max(0.0, record.entry_offset_m or 0.0) / 2
    else:
        total += 3.0 * max(0.0, record.min_ttc_s - checks.TTC_CRITICAL_S) + 3.0 * max(0.0, record.min_ttc_at_s - latest)
    total += max(0.0, (record.distance_at_min_m or 0.0) - checks.MAX_VIEW_M)
    hazard = checks.hazard_s(spec, plan.behaviour, outcome)
    found = checks.at_hazard(record, hazard, plan.behaviour) if hazard is not None else None
    if found is not None and plan.hazard_gap_m is not None:
        total += abs(found[0] - plan.hazard_gap_m)
    if found is not None and plan.critical_speed_kmh is not None:
        total += abs(found[1] * 3.6 - plan.critical_speed_kmh) / 3.6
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


def collides_passively(plan: ScenarioPlan) -> bool:
    """Ego không phản ứng của plan đã check có va chạm chắc chắn đủ sớm để lần chạy CARLA xác nhận không?"""
    at = plan.metrics.get("solid_collision_at_s")
    return isinstance(at, (int, float)) and at <= plan.duration_s - checks.COLLISION_SPARE_S


def _spawn_problems(ego, actors) -> int:
    """Những xe CARLA có thể không đặt được: trong junction, hoặc sát cản với xe khác cùng lane (actor ngoài lane
    được kiểm tra qua initial overlaps của mô phỏng)."""
    bodies = [ego, *(actor for actor in actors if actor.pose is None)]
    count = 0
    for i, a in enumerate(bodies):
        for b in bodies[i + 1:]:
            if (a.road_id, a.lane_id) == (b.road_id, b.lane_id) and abs(a.s - b.s) < (a.length_m + b.length_m) / 2 + SPAWN_GAP_M:
                count += 1
    return count


def evaluate(spec: ScenarioSpec, ctx: Context, deviation: float = 0.0) -> Score:
    cost, _, placed = _run(spec, ctx)
    if cost > 0:
        return Score(cost, 0.0, deviation, spec)
    # Độ bền của va chạm đã nằm trong cost (checks.passive_collision_problems); phần còn lại là vị trí đặt.
    ego, actors = placed
    fragility = _spawn_problems(ego, actors) + sum(_in_junction(ctx.graph, body) for body in (ego, *actors))
    return Score(0.0, float(fragility), deviation, spec)


def structural_problems(spec: ScenarioSpec, plan: CasePlan, kinds: dict[str, str]) -> list[str]:
    """Những gì không con số nào sửa được trong cấu trúc này cho behaviour của plan (`kinds`: actor id -> kind)."""
    critical = next((item for item in spec.actors if item.id == spec.critical_actor), None)
    if critical is None:
        return ["critical_actor không phải tác nhân"]
    own = [action for action in spec.actions if action.actor == critical.id]
    changes = [action for action in own if action.type == "lane_change"]
    towards = "right" if critical.lane_offset > 0 else "left"
    problems = []
    if critical.road_edge is None and critical.lane_offset and not any(
            item.direction in ("into_ego_lane", towards) for item in changes):
        problems.append(f"{critical.id} ở làn khác và không có lane_change vào làn ego")
    if kinds.get(critical.id) != plan.critical_actor_kind:
        problems.append(f"{critical.id} không phải loại {plan.critical_actor_kind}")
    others = [kinds.get(item.id) for item in spec.actors if item.id != critical.id]
    if any(others.count(kind) < plan.supporting_actor_kinds.count(kind) for kind in set(plan.supporting_actor_kinds)):
        problems.append("thiếu xe phụ case_plan yêu cầu")
    behaviour = plan.behaviour
    if behaviour in PEDESTRIAN_BEHAVIOURS:
        if critical.road_edge is None or not any(item.type == "speed" for item in own):
            problems.append(f"{critical.id} phải đứng ở mép đường (road_edge) và có hành động speed để đi ngang qua đường")
        if behaviour == "occluded_pedestrian" and not any(
                item.road_edge == critical.road_edge and kinds.get(item.id) != "pedestrian"
                for item in spec.actors if item.id != critical.id):
            problems.append("occluded_pedestrian cần xe đỗ cùng mép đường với người đi bộ")
    elif behaviour in CUT_IN_FAMILY:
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
        if behaviour == "sudden_brake" and not any(item.type in ("brake_to_stop", "speed") for item in own):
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


# ---------------------------------------------------------------- các chiều tìm kiếm


def _limits_of(spec: ScenarioSpec, ctx: Context, actor_id: str):
    known = blueprints(ctx.snapshot.catalog)
    actor = next(item for item in spec.actors if item.id == actor_id)
    blueprint = known.get(actor.blueprint_id)
    return LIMITS[(kind_of(blueprint) if blueprint is not None else None) or "car"]


# Xe đỗ để che người đi bộ đứng sau người đó chừng này (tính từ tâm xe: nửa chiều dài cộng các giá trị này). Mức gần
# nhất vẫn lớn hơn khoảng hở lúc bắt đầu của mô phỏng (nửa tổng hai chiều dài cộng 0.5 m) với người đi bộ.
SCREEN_GAP_M = (1.0, 3.0)


def _screens(spec: ScenarioSpec, ctx: Context) -> dict[int, float]:
    """Các xe đỗ che người đi bộ critical (cùng mép đường, phía sau người đó): actor index -> đứng sau người đi bộ
    bao xa. Vị trí của chúng đi theo người đi bộ thay vì là một chiều tìm kiếm riêng."""
    critical = next((item for item in spec.actors if item.id == spec.critical_actor), None)
    if critical is None or critical.road_edge is None or ctx.plan.behaviour != "occluded_pedestrian":
        return {}
    known = blueprints(ctx.snapshot.catalog)
    found = {}
    for index, actor in enumerate(spec.actors):
        blueprint = known.get(actor.blueprint_id)
        kind = kind_of(blueprint) if blueprint is not None else None
        if actor.id == critical.id or actor.road_edge != critical.road_edge or kind in (None, "pedestrian"):
            continue
        half = size(blueprint, kind)[0] / 2
        found[index] = min(max(critical.ds_m - actor.ds_m, half + SCREEN_GAP_M[0]), half + SCREEN_GAP_M[1])
    return found


def _dims(spec: ScenarioSpec, ctx: Context, way: Path | None) -> list[Dim]:
    dims: list[Dim] = []
    screens = _screens(spec, ctx)
    if way is not None:
        dims.append(Dim(("shift",), -min(SHIFT_RANGE_M, way.origin), min(SHIFT_RANGE_M, max(way.length - way.origin, 0.0)), 2.0))
    low, high = ctx.plan.speed_bounds()
    dims.append(Dim(("ego_speed",), max(5.0, low), min(LIMITS["car"].max_speed_kmh, high), 1.0))
    for index, actor in enumerate(spec.actors):
        limits = _limits_of(spec, ctx, actor.id)
        if index not in screens:
            dims.append(Dim(("ds", index), *DS_RANGE_M, 0.5))
        # Ở lề đường, actor đứng yên (hoặc đỗ) cho đến các action của nó: tốc độ ban đầu giữ là 0. Xe đứng trong lane
        # mà không có việc gì (xe dừng hoặc hỏng) cũng vậy: nếu chạy, nó sẽ thành một sự cố khác.
        idle = actor.speed_kmh == 0 and not any(action.actor == actor.id for action in spec.actions)
        dims.append(Dim(("speed", index), 0.0, 0.0 if actor.road_edge or idle else limits.max_speed_kmh, 1.0))
        if actor.road_edge and limits is LIMITS["pedestrian"]:
            dims.append(Dim(("run_up", index), *scene.RUN_UP_RANGE_M, 0.1))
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
                # Tốc độ đi bộ theo bước 1 km/h chênh nhau 15-25 %: tốc độ người đi bộ đặt theo bước 0.1 km/h.
                walker = limits is LIMITS["pedestrian"]
                step = WALK_STEP_KMH if walker else 1.0
                # Người đi bộ lao ra, trừ khi mô tả nêu tốc độ (plan.PEDESTRIAN_RUN_KMH).
                low = PEDESTRIAN_RUN_KMH[0] if walker and ctx.plan.critical_speed_kmh is None else 0.0
                dims.append(Dim(("target", index), low, limits.max_speed_kmh, step))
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
        elif kind == "run_up":
            value = spec.actors[index].run_up_m if spec.actors[index].run_up_m is not None else scene.RUN_UP_M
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


def _apply(base: ScenarioSpec, dims: list[Dim], values: list[float], way: Path | None,
           screens: dict[int, float] | None = None) -> ScenarioSpec:
    """Cấu trúc gốc với các con số này; action của mỗi actor giữ thứ tự và không bao giờ chồng lên một lane change;
    xe che người đi bộ (`screens`) giữ khoảng cách của nó phía sau người đó."""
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
        elif kind == "run_up":
            data["actors"][index]["run_up_m"] = value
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
    critical = next((index for index, item in enumerate(data["actors"]) if item["id"] == data["critical_actor"]), None)
    for index, behind in (screens or {}).items():
        data["actors"][index]["ds_m"] = round(data["actors"][critical]["ds_m"] - behind, 2)
    earliest: dict[str, float] = {}
    for action in data["actions"]:
        at = max(action["at_time_s"], earliest.get(action["actor"], 0.0))
        action["at_time_s"] = round(min(at, checks.MAX_DURATION_S - 1.5), 1)
        after = action["at_time_s"] + (action["duration_s"] + 0.2 if action["type"] == "lane_change" else 0.0)
        earliest[action["actor"]] = after
    last = max((action["at_time_s"] for action in data["actions"]), default=0.0)
    data["duration_s"] = min(max(data["duration_s"], last + 1.5, checks.MIN_DURATION_S), checks.MAX_DURATION_S)
    return ScenarioSpec.model_validate(data)


# ---------------------------------------------------------------- tìm kiếm


def _ego_way(spec: ScenarioSpec, graph: LaneGraph) -> Path | None:
    start = spec.ego.start
    return graph.path(start.road_id, start.lane_id, start.s, ahead=SHIFT_RANGE_M + 2.0, behind=SHIFT_RANGE_M)


# Tính trực tiếp cú lao ra của người đi bộ: số bước secant trên run-up (m), và tốc độ chạy mặc định (km/h).
MEET_STEPS = 6
RUN_KMH = 10.0
WALK_STEP_KMH = 0.1


def _crossing_s(across: float, run: float) -> float:
    """Số giây người đi bộ cần để chạy `across` mét từ đứng yên, tăng tốc lên `run` m/s với WALKER_ACCEL_MPS2."""
    ramp = run / WALKER_ACCEL_MPS2
    if across <= run * ramp / 2:
        return math.sqrt(2 * across / WALKER_ACCEL_MPS2)
    return across / run + ramp / 2


def _walk_to_meet(spec: ScenarioSpec, ctx: Context) -> ScenarioSpec | None:
    """Các con số của behaviour người đi bộ được tính trực tiếp thay vì tìm kiếm. Người đi bộ chạy với tốc độ đã nêu
    (nếu không thì RUN_KMH) và bắt đầu (T0) khi đầu ego còn cách họ `gap` mét: gap / v_ego = thời gian họ chạy hết
    quãng ngang (tăng tốc với WALKER_ACCEL_MPS2, như trên CARLA), nên họ tới giữa đầu xe ego đúng lúc ego tới.
    Nếu gap được nêu thì gap quyết định tốc độ. Nếu không nêu cả hai, run-up (xuất phát cách mép đường bao xa) được
    tìm bằng các bước secant để t_avail nằm giữa mức độ khó mong muốn: run-up dài hơn cho ego nhiều thời gian hơn.
    None khi không có yêu cầu gì hoặc không đặt được."""
    plan = ctx.plan
    if plan.behaviour not in PEDESTRIAN_BEHAVIOURS:
        return None
    walk = next((index for index, item in enumerate(spec.actions) if item.actor == spec.critical_actor
                 and item.type == "speed" and (item.target_speed_kmh or 0) > 0), None)
    placed = checks._place(spec, ctx.request, ctx.snapshot, ctx.graph)
    if walk is None or isinstance(placed, ValidationResult):
        return None
    ego, actors = placed
    walker = next(item for item in actors if item.id == spec.critical_actor)
    index = next(i for i, item in enumerate(spec.actors) if item.id == spec.critical_actor)
    base = ctx.graph.locate(walker.road_id, walker.lane_id, walker.s)
    if walker.pose is None or base is None:
        return None
    yaw = math.radians(base.point.yaw)
    run_up0 = spec.actors[index].run_up_m if spec.actors[index].run_up_m is not None else scene.RUN_UP_M
    # Khoảng ngang từ tim lane ego đến điểm xuất phát, trừ run-up: tức đúng mép đường.
    edge = abs(-(walker.pose.x - base.point.x) * math.sin(yaw) + (walker.pose.y - base.point.y) * math.cos(yaw)) - run_up0
    v = spec.ego.speed_kmh / 3.6
    at = spec.actions[walk].at_time_s
    if checks.lead_in(ctx.graph, ego, actors, at) is None:
        # Phía sau ego không đủ chỗ để chạy ổn định trước hazard: người đi bộ bắt đầu sau đoạn đó.
        at = max(at, checks.MIN_LEAD_S)
    screens = _screens(spec, ctx)
    low_kmh, top = PEDESTRIAN_RUN_KMH if plan.critical_speed_kmh is None else (1.0, LIMITS["pedestrian"].max_speed_kmh)
    lo_run, hi_run = scene.RUN_UP_RANGE_M

    def build(run_up: float, kmh: float | None = None, gap: float | None = None) -> ScenarioSpec:
        across = edge + run_up
        if kmh is None:
            # Tốc độ u để đi hết `across` trong gap / v giây: across / u + u / (2 a) = gap / v.
            need, a = gap / v, WALKER_ACCEL_MPS2
            kmh = a * (need - math.sqrt(max(need * need - 2 * across / a, 0.0))) * 3.6
        kmh = round(min(max(kmh, low_kmh), top), 1)
        gap = gap if gap is not None else v * _crossing_s(across, kmh / 3.6)
        ds = round((gap + v * at + (ego.length_m + walker.length_m) / 2) * 2) / 2
        moved = [item.model_copy(update={"ds_m": ds, "run_up_m": round(run_up, 1)}) if item.id == walker.id else item
                 for item in spec.actors]
        for i, behind in screens.items():
            moved[i] = moved[i].model_copy(update={"ds_m": round(ds - behind, 2)})
        actions = [item.model_copy(update={"target_speed_kmh": kmh, "at_time_s": at}) if i == walk else item
                   for i, item in enumerate(spec.actions)]
        return spec.model_copy(update={"actors": moved, "actions": actions})

    kmh = plan.critical_speed_kmh or RUN_KMH
    if plan.hazard_gap_m is not None:
        return build(run_up0, plan.critical_speed_kmh, plan.hazard_gap_m)
    if ctx.request.difficulty is None:
        return build(run_up0, kmh)
    low, high = next((lo, hi) for name, lo, hi in checks.LEVELS if name == ctx.request.difficulty)
    target = (low + high) / 2

    def measure(candidate: ScenarioSpec) -> float | None:
        found = checks._place(candidate, ctx.request, ctx.snapshot, ctx.graph)
        if isinstance(found, ValidationResult):
            return None
        try:
            outcome = simulate(found[0], found[1], candidate.actions, candidate.duration_s, ctx.graph)
        except SimulationError:
            return None
        if checks.hazard_s(candidate, plan.behaviour, outcome) is None:
            return None
        return checks.measure_difficulty(candidate, ctx.request, ctx.snapshot, ctx.graph, *found, outcome).t_avail_s

    run_up, tried = run_up0, []
    for _ in range(MEET_STEPS):
        if ctx.out_of_time():
            break
        candidate = build(run_up, kmh)
        seconds = measure(candidate)
        if seconds is None:
            break
        tried.append((run_up, seconds, candidate))
        if round(low + checks.LEVEL_MARGIN_S, 2) <= seconds <= round(high - checks.LEVEL_MARGIN_S, 2):
            break
        # Chạy phần run-up thêm mất khoảng run_up / v_run giây nữa, toàn bộ là thời gian thêm cho ego.
        slope = 1.0 / (kmh / 3.6)
        if len(tried) > 1 and tried[-1][0] != tried[-2][0] and tried[-1][1] != tried[-2][1]:
            slope = max((tried[-1][1] - tried[-2][1]) / (tried[-1][0] - tried[-2][0]), 0.1)
        moved = min(max(run_up + (target - seconds) / slope, lo_run), hi_run)
        if abs(moved - run_up) < 0.05:
            break
        run_up = moved
    # Xa mép đường thì ngay cả run-up ngắn nhất cũng cho ego quá nhiều thời gian: người đi bộ chạy nhanh hơn, mỗi lần 1 km/h.
    while (plan.critical_speed_kmh is None and tried and tried[-1][0] <= lo_run + 1e-6 and kmh < top
           and tried[-1][1] > high - checks.LEVEL_MARGIN_S and not ctx.out_of_time()):
        kmh = min(kmh + 1.0, top)
        candidate = build(lo_run, kmh)
        seconds = measure(candidate)
        if seconds is None:
            break
        tried.append((lo_run, seconds, candidate))
    return min(tried, key=lambda item: abs(item[1] - target))[2] if tried else None


def search(spec: ScenarioSpec, ctx: Context, rng: random.Random, budget: int = MAX_EVALUATIONS) -> Score:
    """Kịch bản tốt nhất tìm được từ cấu trúc và vị trí của `spec` (cost 0 khi hợp lệ)."""
    spec = _walk_to_meet(spec, ctx) or spec
    way = _ego_way(spec, ctx.graph)
    dims = _dims(spec, ctx, way)
    screens = _screens(spec, ctx)
    current = _values(spec, ctx, dims)
    origin = list(current)

    def deviation(values: list[float]) -> float:
        return sum(abs(a - b) / (dim.hi - dim.lo) for a, b, dim in zip(values, origin, dims, strict=True) if dim.hi > dim.lo)

    best = evaluate(_apply(spec, dims, current, way, screens), ctx)
    best_values, steps = current, [0.25] * len(dims)
    stalled, polish = 0, POLISH_EVALUATIONS
    for _ in range(budget):
        if best.cost == 0 and best.fragility == 0:
            # Đã ổn: chỉ thêm vài bước để kéo các con số về gần giá trị đã cho.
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
        score = evaluate(_apply(spec, dims, trial, way, screens), ctx, deviation(trial))
        improved = (score.cost, score.fragility) < (best.cost, best.fragility) or (
            score.cost == best.cost == 0 and score.fragility == best.fragility and score.deviation < best.deviation)
        # Kịch bản chưa hợp lệ cũng di chuyển khi cost bằng nhau: số issue phẳng trên những khoảng số rộng.
        if improved or (score.cost == best.cost > 0 and score.fragility == best.fragility):
            current, best_values, best = trial, trial, score
            for i in moved:
                steps[i] = min(steps[i] * (1.4 if improved else 1.0), 0.6)
            stalled = 0 if improved else stalled + 1
        else:
            for i in moved:
                steps[i] = max(steps[i] * 0.85, 0.01)
            stalled += 1
    if best.cost > 0 and not ctx.out_of_time():
        refined = _refine_difficulty(spec, ctx, dims, best_values, way, screens)
        if refined is not None and refined.cost == 0:
            return refined
    if best.cost > 0 and not ctx.out_of_time():
        # Tính lại các con số của người đi bộ tại nơi phép tìm kiếm đã dời tới (vị trí đầu có thể không vừa).
        met = _walk_to_meet(best.spec, ctx)
        if met is not None:
            score = evaluate(met, ctx)
            if score.cost == 0:
                return score
    return best


# Tinh chỉnh độ khó: số điểm quét dọc một con số, rồi số lần chia đôi khoảng bao quanh t_avail mong muốn.
REFINE_POINTS = 24
REFINE_HALVINGS = 8


def _wanted_t_avail(ctx: Context) -> tuple[float, float]:
    names = [ctx.request.difficulty] if ctx.request.difficulty else [name for name, _, _ in checks.LEVELS]
    found = [(low, high) for name, low, high in checks.LEVELS if name in names]
    return round(min(low for low, _ in found) + checks.LEVEL_MARGIN_S, 2), round(max(high for _, high in found) - checks.LEVEL_MARGIN_S, 2)


def _refine_difficulty(spec: ScenarioSpec, ctx: Context, dims: list[Dim], values: list[float], way: Path | None,
                       screens: dict[int, float]) -> Score | None:
    """Kịch bản hợp lệ tìm được bằng cách dời từng con số một (actor xuất phát ở đâu, action bắt đầu lúc nào, run-up
    của người đi bộ) cho đến khi t_avail nằm trong khoảng mong muốn; nếu không được thì None.

    Phép tìm kiếm ngẫu nhiên bước theo tỉ lệ của cả khoảng giá trị của mỗi con số, trong khi t_avail mong muốn thường
    chỉ đúng trong khoảng một mét hay một phần mười giây (xe dừng cách 26-28 m phía trước ở 50 km/h): nó có thể trượt
    dù đến gần bao nhiêu. Dọc một con số, t_avail thay đổi đều, nên phép quét tìm ra chỗ nó cắt khoảng mong muốn và phép
    chia đôi thu hẹp dần. Vị trí xuất phát của actor dời theo bước điểm lane (2 m: 0.24 s ở 30 km/h, rộng hơn khoảng
    của một mức), nên mỗi con số bắt đầu từ kịch bản gần nhất tìm được tới lúc đó, và con số sau (action bắt đầu lúc
    nào) thu hẹp phần còn lại."""
    low, high = _wanted_t_avail(ctx)
    middle = (low + high) / 2
    critical = next((index for index, item in enumerate(spec.actors) if item.id == spec.critical_actor), None)

    kinds = ("ds", "at", "run_up")

    def order(i: int) -> tuple[int, int, int]:
        kind, *rest = dims[i].key
        mine = (kind in ("ds", "run_up") and rest[0] == critical) or (
            kind == "at" and spec.actions[rest[0]].actor == spec.critical_actor)
        return (0 if mine else 1, kinds.index(kind), i)

    candidates = sorted((i for i, dim in enumerate(dims) if dim.key[0] in kinds and dim.hi > dim.lo), key=order)

    values = list(values)
    closest: list = [None, None]  # (rank, values) của kịch bản gần hợp lệ nhất: nơi con số tiếp theo bắt đầu

    def measure(i: int, value: float) -> tuple[float | None, Score]:
        trial = list(values)
        trial[i] = dims[i].clamp(value)
        score = evaluate(_apply(spec, dims, trial, way, screens), ctx)
        # Kịch bản chỉ còn vấn đề về độ khó được xếp trước: các con số sau con số này chỉ chỉnh đúng điều đó.
        rank = (ctx.measured is None, score.cost)
        if closest[0] is None or rank < closest[0]:
            closest[:] = [rank, trial]
        return ctx.measured, score

    for i in candidates:
        dim = dims[i]
        points = []
        for k in range(REFINE_POINTS + 1):
            if ctx.out_of_time():
                return None
            value = dim.clamp(dim.lo + (dim.hi - dim.lo) * k / REFINE_POINTS)
            seconds, score = measure(i, value)
            if score.cost == 0:
                return score
            points.append((value, seconds))
        # Chỗ t_avail cắt giá trị giữa mong muốn giữa hai điểm, và chỗ nó thôi đo được (mất sự cố): nó có thể cắt
        # trên đường đi, gần hơn bước quét.
        pairs = [(a, b) for a, b in zip(points, points[1:]) if a[1] is not None and b[1] is not None
                 and (a[1] - middle) * (b[1] - middle) <= 0]
        pairs += [(a, b) if a[1] is not None else (b, a) for a, b in zip(points, points[1:])
                  if (a[1] is None) != (b[1] is None)]
        for (a, ta), (b, tb) in pairs:
            for _ in range(REFINE_HALVINGS):
                if ctx.out_of_time() or abs(b - a) <= dim.step:
                    break
                c = dim.clamp((a + b) / 2)
                seconds, score = measure(i, c)
                if score.cost == 0:
                    return score
                if seconds is None:
                    if tb is not None:
                        break
                    b = c
                elif (ta - middle) * (seconds - middle) <= 0:
                    b, tb = c, seconds
                else:
                    a, ta = c, seconds
        if closest[1] is not None:
            values = closest[1]
    return None


def _seed(spec: ScenarioSpec, request: GenerationRequest) -> int:
    # Bỏ qua các trường để mặc định (road_edge của xe trong lane): spec cũ giữ nguyên seed.
    text = f"{request.seed}:{request.case_plan.case_no}:{spec.model_dump_json(exclude_defaults=True)}"
    return int(hashlib.sha256(text.encode()).hexdigest()[:12], 16)


# Thứ `sites` xếp trước khi plan không nêu junction: còn chừng này lane trước junction kế tiếp.
ROOM_AHEAD_M = 40.0


def sites(plan: CasePlan, graph: LaneGraph, seed: int | None, lane_sides: set[int] | None = None) -> Iterator[StartLane]:
    """Các vị trí trên map có thứ plan cần: road tag của nó và, với thao tác từ lane bên cạnh, lane đó ở phía đã
    định (hoặc ở phía của `lane_sides`, các offset cấu trúc dùng) đủ dài về phía trước."""
    tags = sorted(plan.needed_tags())
    side = None
    if BEHAVIOURS[plan.behaviour].adjacent_lane:
        wanted = plan.side or ({1: "left", -1: "right"}.get(next(iter(lane_sides))) if lane_sides and len(lane_sides) == 1 else None)
        side = wanted or "either"
    found = find_starts(graph, tags=tags, min_path_m=150.0, adjacent_lane=side, min_adjacent_m=60.0 if side else None,
                        seed=seed, limit=50)["starts"]
    if plan.road in ("junction_approach", "intersection_4way_approach"):
        # Sự cố xảy ra gần junction: xuất phát cách đó một đoạn để còn chỗ cho thao tác.
        found.sort(key=lambda item: abs((item["junction_ahead_m"] or 0.0) - 60.0))
    elif not side:
        # Ưu tiên còn chỗ trước junction kế tiếp: actor đứng hoặc hành động cách vài chục mét phía trước (actor ở lề
        # đường không bao giờ nằm trong junction), sau đoạn warm-up khi phía sau không đủ chỗ cho nó.
        found.sort(key=lambda item: item["junction_ahead_m"] is not None and item["junction_ahead_m"] < ROOM_AHEAD_M)
    for item in found:
        yield StartLane(road_id=item["road_id"], lane_id=item["lane_id"], s=item["s"])


def solve(spec: ScenarioSpec, request: GenerationRequest, snapshot: SelectedSnapshot, graph: LaneGraph, *,
          time_limit_s: float = TIME_LIMIT_S, other_sites: bool = True) -> tuple[ScenarioSpec, list[str]] | None:
    """Các con số (và nếu không được thì một vị trí khác cùng tag) để `check` chấp nhận cấu trúc này."""
    vehicles = {item.id: kind_of(item) for item in blueprints(snapshot.catalog).values()}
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
