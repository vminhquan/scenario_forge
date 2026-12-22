"""Controller của ScenarioRunner, bọc hệ thống lái đang được test (ADS) của ego trong một lần chạy xuất phát từ đứng yên.

ScenarioRunner nạp file này giống scenario_forge_vehicle_control.py (class ScenarioForgeAdsGate), nên nó chạy trong
Python của runner. Bridge không bao giờ import nó. Bản thân ADS là một controller khác (`inner_module`, tham số
`inner_*`), controller này điều khiển nó mà không thay đổi gì.

ScenarioRunner chỉ AND các điều kiện của một ConditionGroup theo nghĩa "mỗi điều kiện đã đúng một lần" (mọi điều kiện
đều là oneshot). Vì vậy "tại gate VÀ đúng tốc độ của prompt" không thể là trigger của storyboard. Thay vào đó,
controller này theo dõi ego và công bố các tham số OpenSCENARIO toàn cục để storyboard đọc (ParameterCondition):

- sf_t0_elapsed: số giây kể từ khi ego đi qua gate (đường cắt ngang làn tại pose của gate) với tốc độ của prompt
  ± dung sai. Trước đó là T0_NOT_YET. Giữ T0_NOT_YET mãi nếu ego đi qua với tốc độ khác (lần chạy khi đó không hợp lệ:
  Bridge giải thích lý do từ trace).
- sf_ego_to_gate_m và sf_ego_speed_mps: gate còn cách ego bao xa phía trước và tốc độ của ego, cho các xe chạy theo
  nhịp ego (scenario_forge_vehicle_control.py, tham số sync_*).

Khoảng cách được đo dọc route của ego (scenario_forge_route.py) từ khi ScenarioRunner giao route.
"""

import math
import os
import sys

from srunner.scenariomanager.actorcontrols.actor_control import ActorControl
from srunner.scenariomanager.actorcontrols.basic_control import BasicControl
from srunner.scenariomanager.carla_data_provider import CarlaDataProvider
from srunner.scenariomanager.timer import GameTime

ELAPSED = "sf_t0_elapsed"
TO_GATE = "sf_ego_to_gate_m"
EGO_SPEED = "sf_ego_speed_mps"
T0_NOT_YET = -1e6

# ScenarioRunner nạp file này theo đường dẫn: file anh em scenario_forge_route.py được import từ cùng thư mục.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scenario_forge_route import Ruler  # noqa: E402


def ahead_of(location, gate_x, gate_y, gate_yaw_rad):
    """Đường gate nằm phía trước `location` bao xa theo hướng của gate (âm khi đã qua).

    Chỉ dùng tới khi có route (update_waypoints); route đo dọc theo làn.
    """
    return (gate_x - location.x) * math.cos(gate_yaw_rad) + (gate_y - location.y) * math.sin(gate_yaw_rad)


def ruler_of(waypoints, mark_x, mark_y):
    """Ruler dọc route của ScenarioRunner (danh sách carla.Transform) tới mốc. None nếu route có ít hơn hai điểm."""
    points = [(item.location.x, item.location.y) for item in waypoints or []]
    return Ruler(points, (mark_x, mark_y)) if len(points) >= 2 else None


class ScenarioForgeAdsGate(BasicControl):

    def __init__(self, actor, args=None):
        super().__init__(actor)
        args = dict(args or {})
        self._gate = (float(args["gate_x"]), float(args["gate_y"]), math.radians(float(args["gate_yaw"])))
        self._speed = float(args["gate_speed"])
        self._tolerance = float(args["gate_tolerance"])
        inner = {key[len("inner_"):]: value for key, value in args.items() if key.startswith("inner_") and key != "inner_module"}
        self._inner = ActorControl(actor, args["inner_module"], inner, None)
        self._passed_at = None
        self._missed = False
        self._ruler = None
        # Đặt ngay, dạng float: storyboard so sánh chúng từ tick đầu tiên, trước mọi run_step.
        CarlaDataProvider.update_osc_global_params({
            ELAPSED: T0_NOT_YET, TO_GATE: ahead_of(actor.get_location(), *self._gate), EGO_SPEED: 0.0})

    def update_target_speed(self, speed):
        self._inner.update_target_speed(speed)

    def update_waypoints(self, waypoints, times=None):
        self._ruler = ruler_of(waypoints, self._gate[0], self._gate[1])
        self._inner.update_waypoints(waypoints, times)

    def update_offset(self, offset, start_time=None):
        self._inner.update_offset(offset)

    def set_init_speed(self):
        self._inner.set_init_speed()

    def check_reached_waypoint_goal(self):
        return self._inner.check_reached_waypoint_goal()

    def reset(self):
        self._inner.reset()

    def run_step(self):
        if self._actor and self._actor.is_alive:
            self._watch()
        self._inner.run_step()

    def _watch(self):
        velocity = self._actor.get_velocity()
        speed = math.hypot(velocity.x, velocity.y)
        location = self._actor.get_location()
        ahead = self._ruler.to_mark(location.x, location.y) if self._ruler else ahead_of(location, *self._gate)
        now = GameTime.get_time()
        if self._passed_at is None and not self._missed and ahead <= 0:
            if abs(speed - self._speed) <= self._tolerance:
                # Đi qua giữa hai tick: lùi về đúng lúc cắt qua đường gate.
                self._passed_at = now + ahead / max(speed, 0.1)
            else:
                self._missed = True
        values = {TO_GATE: ahead, EGO_SPEED: speed}
        if self._passed_at is not None:
            values[ELAPSED] = now - self._passed_at
        CarlaDataProvider.update_osc_global_params(values)
