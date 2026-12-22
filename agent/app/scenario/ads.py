"""Điểm xuất phát của một lần chạy có hệ thống lái cần kiểm thử (ADS), để lần chạy vẫn khớp prompt tại T0.

Lần chạy kiểm chứng no-brain cho mọi xe xuất phát khi đã có sẵn tốc độ (lead-in). ADS thì xuất phát từ trạng thái
đứng yên và tự lái. Vì vậy trên CARLA (Bridge, prepare_xosc có ADS), XOSC được phát theo cách khác:

- Ego xuất phát ở chỗ lùi run_up_m(speed) so với vị trí của nó tại thời điểm đồng bộ, đứng yên, có route dọc lane
  của nó. Như vậy ego có đủ quãng để tăng lên tốc độ của prompt (với ADS_ACCEL_MPS2) và chạy đều ADS_STEADY_S ở tốc
  độ đó trước điểm đồng bộ.
- Thời điểm đồng bộ là action sớm nhất của plan hoặc hazard (T0), lấy cái nào đến trước. Trước thời điểm này mọi xe
  đều chạy đều, nên cả cảnh chỉ phụ thuộc vào vị trí của ego. Điểm tương ứng trên lane của ego gọi là gate.
- Khi ego tới gate ở tốc độ của prompt (± dung sai), timeline của kịch bản bắt đầu: mọi action chạy sau mốc đó đúng
  số giây như trong plan. Nếu ego tới gate ở tốc độ khác (quá chậm, hoặc đã giảm tốc trước đó) thì lần chạy không
  hợp lệ: tình huống của prompt đã không xảy ra.
- Mọi xe khác trên lane giữ nhịp với ego cho đến lúc đó: nó xuất phát lùi `ratio` × quãng run-up của ego so với vị
  trí của nó tại thời điểm đồng bộ, và chạy ở `ratio` × tốc độ của ego (ratio = tốc độ của nó / tốc độ của ego). Nhờ
  vậy nó ở đúng vị trí và tốc độ đã plan khi ego tới gate. Người đi bộ, xe đỗ và background đứng yên tại chỗ.

Vị trí là toạ độ world của CARLA, trên các lane path mà simulation chạy.
"""

from __future__ import annotations

from app.catalog.models import Pose
from app.scenario.lanes import LaneGraph, Path
from app.scenario.spec import AdsActorStart, AdsStart, ResolvedAction, ResolvedActor

# Gia tốc giả định của ADS khi xuất phát từ đứng yên (nhẹ nhàng, như một hệ thống lái thường làm), và thời gian sau
# đó nó chạy đều ở tốc độ của prompt trước điểm đồng bộ (giống lead-in của lần chạy no-brain).
ADS_ACCEL_MPS2 = 1.5
ADS_STEADY_S = 4.0
# Route đưa cho ADS: cứ ROUTE_STEP_M lại có một điểm, kéo dài qua điểm kết thúc kịch bản thêm ROUTE_TAIL_M.
ROUTE_STEP_M = 5.0
ROUTE_TAIL_M = 30.0


def run_up_m(speed_mps: float) -> float:
    return speed_mps * speed_mps / (2 * ADS_ACCEL_MPS2) + speed_mps * ADS_STEADY_S


def sync_s(hazard: float, actions: list[ResolvedAction]) -> float:
    return min([hazard, *(action.at_time_s for action in actions)])


def ads_start(graph: LaneGraph, ego: ResolvedActor, actors: list[ResolvedActor], actions: list[ResolvedAction],
              hazard: float, lead_in_s: float, duration_s: float, tolerance_kmh: float) -> AdsStart | None:
    """None khi phía sau trên một lane nào đó không đủ dài cho quãng run-up (hoặc ego không di chuyển)."""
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
    """(pose xuất phát lùi `back` mét trước `at`, pose tại `at`, route từ điểm xuất phát tới `ahead` mét sau `at`)
    dọc lane của body, tính từ điểm xuất phát đã plan. None khi các lane phía sau quá ngắn."""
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
