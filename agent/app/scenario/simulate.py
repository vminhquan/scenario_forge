"""Mô phỏng động học một kịch bản đã soạn, giả định ego không phản ứng.

Ego giữ lane và tốc độ (hoặc, để đo độ khó, phanh hết lực từ một thời điểm cho trước). Mỗi actor khác đi theo lane
của nó và các action hẹn giờ (đổi tốc độ với một gia tốc, đổi lane bằng cách dịch tuyến tính sang lane bên cạnh).
Actor nằm ngoài lane (người đi bộ, xe đỗ) đi thẳng theo hướng nó quay mặt. Người đi bộ tăng hoặc giảm tốc với
WALKER_ACCEL_MPS2, giống walker của CARLA dù action yêu cầu gì. Mỗi bước đo từng actor so với đường đi của ego:
có nằm trên đường đi của ego không, khoảng cách dọc đường đi, time-to-collision (TTC) và va chạm. Câu hỏi
"sự cố có xảy ra không" khi đó chỉ là một câu hỏi đơn giản trên các số này, cho mọi loại actor hay thao tác.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.catalog.models import LaneWaypoint
from app.scenario.lanes import LaneGraph, Path
from app.scenario.physics import LIMITS, WALKER_ACCEL_MPS2
from app.scenario.spec import ActionSpec, ResolvedActor

DT_S = 0.1
PATH_MARGIN_M = 0.1  # khoảng hở ngang thêm vẫn tính là "trên đường đi của ego"
# Va chạm được tính cho corner case: hai thân xe chồng lên nhau theo chiều ngang ít nhất bằng tỉ lệ này của bề rộng
# thân hẹp hơn (một cú quệt ở mép có thể không xảy ra trên CARLA).
SOLID_OVERLAP_SHARE = 0.3
# Người đi bộ chỉ tính là bị đâm (chắc chắn) bởi đầu xe ego: tâm của họ nằm sau cản trước tối đa chừng này.
FRONT_HIT_M = 1.0
# Actor trên đường đi của ego được coi là "trong tầm nhìn" từ khoảng cách cản-cản này trở xuống.
VIEW_M = 60.0


class SimulationError(ValueError):
    def __init__(self, code: str, message: str, field: str | None = None):
        self.code, self.field = code, field
        super().__init__(message)


@dataclass
class Body:
    actor: ResolvedActor
    path: Path
    d: float  # quãng đường dọc theo `path`
    v: float  # m/s dọc theo lane
    target_v: float | None = None
    rate: float = 0.0
    # Lane change đang diễn ra: (path đích, quãng đường trên path đích lúc bắt đầu, thời điểm bắt đầu, thời lượng,
    # quãng đường lúc bắt đầu).
    change: tuple[Path, float, float, float, float] | None = None

    def position(self, t: float) -> tuple[float, float]:
        if self.change is None:
            return self.path.at(self.d)
        target, start_on_target, t0, duration, start_d = self.change
        w = min(1.0, (t - t0) / duration)
        ax, ay = self.path.at(self.d)
        bx, by = target.at(start_on_target + self.d - start_d)
        return ax + (bx - ax) * w, ay + (by - ay) * w

    def advance(self, t: float) -> None:
        if self.target_v is not None:
            step = self.rate * DT_S
            self.v = self.target_v if abs(self.target_v - self.v) <= step else self.v + math.copysign(step, self.target_v - self.v)
            if self.v == self.target_v:
                self.target_v = None
        self.d += self.v * DT_S
        if self.change is not None:
            target, start_on_target, t0, duration, start_d = self.change
            if t - t0 >= duration:
                self.path, self.d, self.change = target, start_on_target + self.d - start_d, None


@dataclass
class Interaction:
    """Số đo của một actor so với ego trong suốt lần chạy."""

    in_path_first_s: float | None = None
    in_view_s: float | None = None  # lần đầu ở trên đường đi phía trước ego, cách tối đa VIEW_M
    entry_ttc_s: float | None = None  # TTC hữu hạn đầu tiên khi đã vào đường đi của ego
    min_ttc_s: float = math.inf
    min_ttc_at_s: float | None = None
    gap_at_min_m: float | None = None
    closing_at_min_kmh: float | None = None
    distance_at_min_m: float | None = None
    collision_at_s: float | None = None
    solid_collision_at_s: float | None = None  # va chạm đầu tiên có chồng ngang ít nhất SOLID_OVERLAP_SHARE
    min_lateral_m: float = math.inf
    # Mỗi bước, dù actor ở đâu: (t, khoảng cách từ đầu ego đến đuôi actor dọc đường đi của ego (m, âm khi đã ngang
    # hàng hoặc ở phía sau), tốc độ của actor dọc đường đi đó (m/s)).
    # (Với người đi bộ thì dùng tốc độ của chính họ: họ đi ngang qua đường.)
    track: list[tuple[float, float, float]] = field(default_factory=list)
    ahead_at_entry: bool | None = None  # ở phía trước ego khi lần đầu vào đường đi của ego
    # Tại thời điểm đó: khoảng cách tâm-tâm dọc đường đi của ego (+ là phía trước), tốc độ của cả hai dọc theo nó (m/s).
    entry_offset_m: float | None = None
    entry_actor_mps: float | None = None
    entry_ego_mps: float | None = None
    entry_gap_m: float | None = None  # khoảng cách cản-cản dọc đường đi của ego khi lần đầu vào đường đi
    # Tại min TTC: actor có ở phía trước ego không, và ego đã đi được bao xa từ điểm xuất phát.
    ahead_at_min: bool | None = None
    ego_travel_at_min_m: float | None = None

    def as_metrics(self) -> dict[str, float | bool | None]:
        finite = math.isfinite(self.min_ttc_s)
        return {
            "min_ttc_s": round(self.min_ttc_s, 2) if finite else None,
            "min_ttc_at_s": self.min_ttc_at_s, "gap_at_min_m": self.gap_at_min_m,
            "closing_at_min_kmh": self.closing_at_min_kmh, "distance_at_min_m": self.distance_at_min_m,
            "entry_ttc_s": self.entry_ttc_s, "in_path_first_s": self.in_path_first_s,
            "collision_at_s": self.collision_at_s, "collision": self.collision_at_s is not None,
            "solid_collision_at_s": self.solid_collision_at_s,
        }

    def at(self, t: float) -> tuple[float, float] | None:
        """(khoảng cách phía trước m, tốc độ actor m/s) ở bước cuối cùng tại hoặc trước `t`; None nếu trước bước đầu."""
        found = None
        for step in self.track:
            if step[0] > t + 1e-9:
                break
            found = step[1], step[2]
        return found


@dataclass
class Outcome:
    interactions: dict[str, Interaction]
    speed_at_action: list[float]  # km/h của actor khi mỗi action bắt đầu, theo thứ tự action
    direction_at_action: list[str | None]  # phía mà mỗi lane change đã đi, theo thứ tự action
    ego_path_length_m: float
    initial_overlaps: list[tuple[str, str]] = field(default_factory=list)


def _into_ego_lane(body: Body, graph: LaneGraph, ego_path: Path, t: float) -> str:
    """Phía của actor mà lane của ego nằm ở đó, tại vị trí hiện tại."""
    here = body.path.point_at(body.d)
    if ego_path.project(here.x, here.y)[1] < 1.0:
        raise SimulationError("ALREADY_IN_EGO_LANE", f"{body.actor.id} lúc {t:g} s đã ở trong làn ego: không cần đổi làn vào.",
                              "actions")
    for side in ("left", "right"):
        lane = graph.neighbor(here, side)
        if lane is not None and ego_path.project(lane.x, lane.y)[1] < 1.0:
            return side
    raise SimulationError("EGO_LANE_NOT_ADJACENT", f"{body.actor.id} lúc {t:g} s không ở làn sát làn ego nên không đổi thẳng "
                          "vào làn ego được: đặt lane_offset là ±1.", "actions")


def _start_action(body: Body, action: ActionSpec, t: float, graph: LaneGraph, ego_path: Path) -> str | None:
    """Bắt đầu `action`; trả về phía của lane change."""
    limits = LIMITS[body.actor.kind]
    if action.type == "lane_change":
        here = body.path.point_at(body.d)
        side = _into_ego_lane(body, graph, ego_path, t) if action.direction == "into_ego_lane" else action.direction or "left"
        target = graph.neighbor(here, side)
        if target is None:
            raise SimulationError("NO_TARGET_LANE", f"{body.actor.id} lúc {t:g} s không có làn cùng chiều bên "
                                  f"{'trái' if side == 'left' else 'phải'} của nó để đổi sang.", "actions")
        path = graph.path(target.road_id, target.lane_id, target.s, ahead=body.path.length - body.d + 50)
        if path is None:
            raise SimulationError("NO_TARGET_LANE", f"Không dựng được làn đích cho {body.actor.id}.", "actions")
        body.change = (path, 0.0, t, float(action.duration_s or 0.0), body.d)
        return side
    target = 0.0 if action.type == "brake_to_stop" else float(action.target_speed_kmh or 0.0) / 3.6
    if body.actor.kind == "pedestrian":
        body.target_v, body.rate = target, WALKER_ACCEL_MPS2
        return None
    default = limits.max_decel_mps2 if target < body.v else limits.max_accel_mps2
    body.target_v, body.rate = target, abs(float(action.acceleration_mps2 or default))
    return None


def _ego_motion(v0: float, brake: tuple[float, float], t: float) -> tuple[float, float]:
    """(quãng đường đã đi, tốc độ) tại `t` của ego chạy `v0`, phanh đến dừng theo `brake` = (thời điểm bắt đầu, gia tốc giảm)."""
    start, decel = brake
    if t <= start:
        return v0 * t, v0
    braking = min(t - start, v0 / decel)
    return v0 * start + v0 * braking - decel * braking ** 2 / 2, v0 - decel * braking


def simulate(ego: ResolvedActor, actors: list[ResolvedActor], actions: list[ActionSpec], duration_s: float,
             graph: LaneGraph, ego_brake: tuple[float, float] | None = None) -> Outcome:
    """`ego_brake`: (thời điểm, gia tốc giảm m/s²) ego bắt đầu phanh đến dừng; None = ego không bao giờ phản ứng."""
    # Đường đi của ego kéo dài ra phía sau (cho actor xuất phát phía sau) và xa về phía trước (actor đặt xa phía trước
    # vẫn được đo); nó chỉ bị cắt ngắn ở nơi đường thật sự hết.
    travel = max(ego.speed_kmh, *(actor.speed_kmh for actor in actors), 0.0) / 3.6 * duration_s
    ego_path = graph.path(ego.road_id, ego.lane_id, ego.s, ahead=travel + 400.0, behind=80.0)
    if ego_path is None:
        raise SimulationError("EGO_LANE_NOT_FOUND", "Không tìm thấy làn xe chạy của ego tại vị trí đã chọn.", "ego.start")
    bodies = {"ego": Body(ego, ego_path, ego_path.origin, ego.speed_kmh / 3.6)}
    for actor in actors:
        path = _straight(actor, travel + 120.0) if actor.pose else graph.path(actor.road_id, actor.lane_id, actor.s,
                                                                              ahead=travel + 120.0)
        if path is None:
            raise SimulationError("ACTOR_LANE_NOT_FOUND", f"Không tìm thấy làn của {actor.id}.", "actors")
        bodies[actor.id] = Body(actor, path, 0.0, actor.speed_kmh / 3.6)

    outcome = Outcome({actor.id: Interaction() for actor in actors}, [0.0] * len(actions), [None] * len(actions),
                      ego_path.length)
    names = list(bodies)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if _overlap(bodies[a], bodies[b], ego_path):
                outcome.initial_overlaps.append((a, b))

    previous_along: dict[str, float] = {}
    pending = sorted(enumerate(actions), key=lambda item: item[1].at_time_s)
    steps = int(round(duration_s / DT_S))
    for step in range(steps + 1):
        t = round(step * DT_S, 3)
        while pending and pending[0][1].at_time_s <= t + 1e-9:
            index, action = pending.pop(0)
            body = bodies[action.actor]
            outcome.speed_at_action[index] = round(body.v * 3.6, 2)
            outcome.direction_at_action[index] = _start_action(body, action, t, graph, ego_path)
        ego_body = bodies["ego"]
        if ego_body.d > ego_path.length:
            raise SimulationError("EGO_RUNS_OUT_OF_ROAD", f"Ego đi hết đoạn đường đã biết ({ego_path.length - ego_path.origin:.0f} m "
                                  f"phía trước) lúc {t:g} s: giảm tốc độ/thời lượng hoặc chọn vị trí khác.", "ego.start")
        ex, ey = ego_body.position(t)
        for actor in actors:
            body = bodies[actor.id]
            if body.d > body.path.length:
                raise SimulationError("ACTOR_RUNS_OUT_OF_ROAD", f"{actor.id} đi hết đoạn đường đã biết lúc {t:g} s.", "actors")
            _measure(outcome.interactions[actor.id], body, ego_body, ego_path, t, ex, ey, previous_along)
        for body in bodies.values():
            body.advance(t)
        if ego_brake is not None:
            # Tính chính xác giữa các bước, để thời điểm phanh không bị làm tròn theo bước.
            driven, ego_body.v = _ego_motion(ego.speed_kmh / 3.6, ego_brake, t + DT_S)
            ego_body.d = ego_path.origin + driven
    return outcome


def _straight(actor: ResolvedActor, length: float) -> Path:
    """Hướng mà actor ngoài lane quay mặt, lấy từ pose của nó."""
    pose, yaw = actor.pose, math.radians(actor.pose.yaw)
    ends = [(pose.x, pose.y), (pose.x + math.cos(yaw) * length, pose.y + math.sin(yaw) * length)]
    return Path([LaneWaypoint(x=x, y=y, z=pose.z, yaw=pose.yaw, road_id=actor.road_id, lane_id=actor.lane_id, s=actor.s,
                              lane_type="None") for x, y in ends])


def _overlap(a: Body, b: Body, ego_path: Path) -> bool:
    ax, ay = a.position(0.0)
    bx, by = b.position(0.0)
    along_a, _ = ego_path.project(ax, ay)
    along_b, _ = ego_path.project(bx, by)
    along = abs(along_a - along_b)
    lateral = math.sqrt(max(0.0, math.hypot(ax - bx, ay - by) ** 2 - along ** 2))
    return along < (a.actor.length_m + b.actor.length_m) / 2 + 0.5 and lateral < (a.actor.width_m + b.actor.width_m) / 2


def _measure(record: Interaction, body: Body, ego: Body, ego_path: Path, t: float, ex: float, ey: float,
             previous_along: dict[str, float]) -> None:
    x, y = body.position(t)
    along, lateral = ego_path.project(x, y)
    actor, me = body.actor, ego.actor
    record.min_lateral_m = min(record.min_lateral_m, lateral)
    v_along = (along - previous_along[actor.id]) / DT_S if actor.id in previous_along else body.v
    previous_along[actor.id] = along
    record.track.append((t, round(along - actor.length_m / 2 - (ego.d + me.length_m / 2), 2),
                         body.v if actor.kind == "pedestrian" else v_along))
    in_range = 0.5 < along < ego_path.length - 0.5
    in_path = in_range and lateral < (me.width_m + actor.width_m) / 2 + PATH_MARGIN_M
    if not in_path:
        return
    if along >= ego.d:
        gap, closing = along - actor.length_m / 2 - (ego.d + me.length_m / 2), ego.v - v_along
    else:
        gap, closing = ego.d - me.length_m / 2 - (along + actor.length_m / 2), v_along - ego.v
    if record.in_view_s is None and along >= ego.d and gap <= VIEW_M:
        record.in_view_s = t
    if record.in_path_first_s is None:
        record.in_path_first_s, record.ahead_at_entry = t, along >= ego.d
        record.entry_offset_m, record.entry_actor_mps, record.entry_ego_mps = along - ego.d, v_along, ego.v
        record.entry_gap_m = round(gap, 1)
    if gap <= 0:
        if record.collision_at_s is None:
            record.collision_at_s = t
        overlap = (me.width_m + actor.width_m) / 2 - lateral
        front = actor.kind != "pedestrian" or along - ego.d >= me.length_m / 2 - FRONT_HIT_M
        if record.solid_collision_at_s is None and front and overlap >= SOLID_OVERLAP_SHARE * min(me.width_m, actor.width_m):
            record.solid_collision_at_s = t
        return
    ttc = gap / closing if closing > 0.05 else math.inf
    if math.isfinite(ttc) and record.entry_ttc_s is None:
        record.entry_ttc_s = round(ttc, 2)
    if ttc < record.min_ttc_s:
        record.min_ttc_s, record.min_ttc_at_s = ttc, t
        record.gap_at_min_m, record.closing_at_min_kmh = round(gap, 1), round(closing * 3.6, 1)
        record.distance_at_min_m = round(math.hypot(x - ex, y - ey), 1)
        record.ahead_at_min, record.ego_travel_at_min_m = along >= ego.d, round(ego.d - ego_path.origin, 1)
