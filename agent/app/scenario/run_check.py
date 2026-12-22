"""Lần chạy CARLA có phát đúng kịch bản đã kiểm tra như plan không? Đo trên trace.v1 của lần chạy tại hazard moment (T0).

Giống Euro NCAP, một lần chạy chỉ được tính khi các xe giữ đúng tốc độ và khoảng cách đã plan cho tới T0: tốc độ trung
bình của ego trong một giây trước T0, và tại T0 là tốc độ của critical actor theo hướng của ego cùng khoảng cách từ đầu
ego tới đuôi critical actor, đo dọc con đường ego chạy sau đó (đường thẳng theo hướng ego sẽ cắt ngắn khúc cua). Lệch
quá dung sai thì lần chạy không chứng minh được gì về kịch bản này, theo chiều nào cũng vậy.

Người đi bộ băng ngang đường đi của ego từ T0 trở đi: tính tốc độ của chính nó, lấy giá trị cao nhất trong một giây
sau T0 (walker cần vài frame để tăng tốc).

Thời gian trong trace bắt đầu ở mẫu đầu tiên của recorder, sớm hơn tick đầu tiên của ScenarioRunner một chút: kịch bản
bắt đầu ở mẫu đầu tiên mà ego chạy được ít nhất START_SHARE tốc độ đã plan (controller của nó đặt tốc độ ngay lập tức).
Khi recorder bắt đầu muộn, lúc mẫu đó ego đã chạy rồi, thì mốc bắt đầu được lùi lại đúng bằng thời gian ego cần để
tới đó từ điểm spawn đã plan.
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
# Người đi bộ phải bị đầu xe ego chạm vào: tâm của nó nằm sau cản trước của ego không quá chừng này.
FRONT_HIT_M = 1.0


def unpack(packed_b64: str | None) -> dict[str, Any] | None:
    if not packed_b64:
        return None
    try:
        return json.loads(gzip.decompress(base64.b64decode(packed_b64)))
    except (ValueError, OSError):
        return None


def deviations(plan: ScenarioPlan, trace: dict[str, Any]) -> list[str] | None:
    """Những gì lần chạy làm khác plan cho tới T0 ([] khi không có gì); None khi trace không đủ để kết luận."""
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
        # Như plan: tốc độ của nó dọc đường đi của ego tại chỗ nó đứng (lane change làm một phần tốc độ quay sang ngang).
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
    """Ego đã chạy ở tốc độ của nó được bao lâu khi recorder lấy mẫu đầu tiên: quãng từ điểm spawn đã plan theo hướng
    của nó tại mẫu đó, chia cho tốc độ (0 khi nó vẫn còn đứng đó). Quan sát trên CARLA ở 100 Hz: 1.0-4.3 m, nên T0 đến
    muộn 0.06-0.26 s và ego trông như gần actor chậm hơn tới 1.4 m."""
    spawn = plan.start_poses.get(plan.ego.id)
    first = next(((found[ego], t) for found, t in rows if ego in found), None)
    if spawn is None or first is None or first[1] != start or plan.ego.speed_kmh <= 0:
        return 0.0
    yaw = math.radians(spawn.yaw)
    along = (first[0][1] - spawn.x) * math.cos(yaw) + (first[0][2] - spawn.y) * math.sin(yaw)
    return max(along, 0.0) / (plan.ego.speed_kmh / 3.6)


def _front_hit(trace: dict[str, Any], rows, ego: str, critical: str, ego_length: float, t0: float,
               plan: ScenarioPlan) -> list[str]:
    """Người đi bộ bị chạm ở bất cứ đâu ngoài đầu xe ego (ego đã ở ngang nó khi nó bước vào) thì không phải corner case:
    trả về vị trí của nó dọc thân ego lúc ego chạm nó lần đầu, và quãng nó đã đi trong một giây sau T0."""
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
    # Như plan: từ đứng yên tại T0, tăng lên tốc độ của nó với WALKER_ACCEL_MPS2.
    run = (plan.metrics.get("hazard_critical_kmh") or 0) / 3.6
    ramp = min(run / WALKER_ACCEL_MPS2, EGO_WINDOW_S)
    planned = WALKER_ACCEL_MPS2 * ramp ** 2 / 2 + run * (EGO_WINDOW_S - ramp)
    detail = f"; trong {EGO_WINDOW_S:g} s sau T0 đi được {walked:.1f} m, kế hoạch {planned:.1f} m" if walked is not None else ""
    return [f"{plan.critical_actor} chạm ego cách đầu xe {behind:.1f} m (hông hoặc đuôi xe), không phải đầu xe{detail}"]


def _gap_parts(plan: ScenarioPlan, rows, ego: str, critical: str, start: float, t0: float) -> str:
    """Khoảng cách bị lệch đến từ đâu: ego đã chạy bao xa từ lúc kịch bản bắt đầu tới T0 so với plan, và với actor đặt
    theo pose world (ở mép đường) thì nó xuất hiện lần đầu ở đâu so với pose đó, theo chiều dọc và chiều ngang hướng
    của ego."""
    driven = [found[ego] for found, t in rows if start <= t <= t0 and ego in found]
    planned = plan.ego.speed_kmh / 3.6 * (t0 - start)
    actual = _length(driven)
    early = _length([found[ego] for found, t in rows if t <= start and ego in found])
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


def _length(poses: list) -> float:
    """Tổng quãng đường nối các pose liên tiếp (m)."""
    return sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(poses, poses[1:]))


def _along_ego_path(poses: list[list[float]], x: float, y: float) -> tuple[float, float]:
    """(quãng ego chạy từ poses[0] cho tới khi (x, y) ngang hàng với nó, tức là không còn ở phía trước theo hướng của
    nó; yaw của ego tại đó). Khi trace kết thúc trước, phần còn lại được đo thẳng về phía trước từ pose cuối."""
    driven = 0.0
    for index, (_, ex, ey, eyaw, _) in enumerate(poses):
        ahead = (x - ex) * math.cos(math.radians(eyaw)) + (y - ey) * math.sin(math.radians(eyaw))
        if ahead <= 0 or index == len(poses) - 1:
            return driven + ahead, eyaw
        driven += math.hypot(poses[index + 1][1] - ex, poses[index + 1][2] - ey)
    return 0.0, 0.0
