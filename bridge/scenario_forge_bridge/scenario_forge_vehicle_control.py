"""Controller của ScenarioRunner cho mọi xe không được phản ứng: ego không có ADS và các xe khác trong kịch bản.

ScenarioRunner nạp file này (actor_control.py import một `module` có đuôi .py theo đường dẫn, class
ScenarioForgeVehicleControl), nên nó chạy trong Python của runner có carla và srunner. Bridge không bao giờ import nó.

Xe chạy bằng vật lý của CARLA: NpcVehicleControl của ScenarioRunner đánh lái, ga và phanh dọc làn (LocalPlanner).
Không dùng simple_vehicle_control: nó đặt vận tốc không có thành phần thẳng đứng và đặt tốc độ quay mỗi tick, nên xe
lơ lửng trên mặt đường và trượt qua khúc cua.

NpcVehicleControl chỉ đặt lại tốc độ khi lệch quá 3 m/s, còn lại PID của nó chạy chậm 5-10 km/h. Controller này đặt
lại thêm vận tốc ngang khi lệch tốc độ kế hoạch quá HOLD_MPS, giữ nguyên thành phần thẳng đứng (trọng lực, hệ thống
treo). Tốc độ kế hoạch giảm tới target mới theo mức SpeedAction của XOSC cho (max_deceleration, m/s²) và tăng ngay lập
tức: giới hạn ở chiều tăng sẽ kìm cả tốc độ xuất phát, mà ScenarioRunner đặt làm target sau vài tick đầu. Khi có
max_acceleration thì tăng theo mức đó, tính từ tốc độ đang có (tài xế "cruise" của lần chạy xuất phát từ đứng yên:
khởi hành giống một hệ thống lái và không bao giờ phản ứng).

Trong lần chạy có hệ thống lái đang test và xuất phát từ đứng yên (scenario_forge_ads_gate.py), xe có tham số sync_*
chạy theo nhịp ego cho tới khi ego qua gate. Xe chạy với sync_ratio × tốc độ ego và thu hẹp về sync_ratio × khoảng
cách từ ego tới gate (vị trí của chính xe lúc đó là sync_x, sync_y). Nhờ vậy xe tới vị trí và tốc độ kế hoạch cùng
lúc với ego. Khoảng cách đo dọc route của xe từ khi ScenarioRunner giao route. Sau đó xe chạy theo SpeedAction của nó.
"""

import math
import os
import sys

import carla
from srunner.scenariomanager.actorcontrols.npc_vehicle_control import NpcVehicleControl
from srunner.scenariomanager.carla_data_provider import CarlaDataProvider
from srunner.scenariomanager.timer import GameTime

# Lệch tối đa chừng này thì xe trôi dưới 1 m so với kế hoạch trong 4 s chạy ổn định trước tình huống nguy hiểm.
HOLD_MPS = 0.2
# Chạy theo nhịp: tốc độ cộng thêm cho mỗi mét chậm hơn vị trí cần có (1/s).
SYNC_GAIN = 0.5
# Các tham số toàn cục do scenario_forge_ads_gate.py công bố.
ELAPSED, TO_GATE, EGO_SPEED = "sf_t0_elapsed", "sf_ego_to_gate_m", "sf_ego_speed_mps"

# Nạp theo đường dẫn: file anh em scenario_forge_route.py được import từ cùng thư mục.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scenario_forge_route import Ruler  # noqa: E402


class ScenarioForgeVehicleControl(NpcVehicleControl):

    def __init__(self, actor, args=None):
        super().__init__(actor, args)
        args = args or {}
        self._max_deceleration = float(args.get("max_deceleration", "inf"))
        self._max_acceleration = float(args.get("max_acceleration", "inf"))
        self._sync = None
        if "sync_ratio" in args:
            self._sync = (float(args["sync_ratio"]), float(args["sync_x"]), float(args["sync_y"]))
        self._planned = None
        self._planned_at = None
        self._ruler = None

    def update_waypoints(self, waypoints, *args):
        """Route của xe: việc chạy theo nhịp đo dọc route này (đường thẳng đo sai ở khúc cua)."""
        points = [(item.location.x, item.location.y) for item in waypoints or []]
        if self._sync is not None and len(points) >= 2:
            self._ruler = Ruler(points, self._sync[1:3])
        super().update_waypoints(waypoints, *args)

    def _pace(self):
        """Tốc độ để chạy theo nhịp ego. None khi ego đã qua gate, hoặc khi không có sync_*."""
        if self._sync is None:
            return None
        elapsed = CarlaDataProvider.get_osc_global_param_value(ELAPSED)
        if elapsed is None or float(elapsed) >= 0:
            self._sync = None
            return None
        ratio = self._sync[0]
        ego_speed = float(CarlaDataProvider.get_osc_global_param_value(EGO_SPEED) or 0.0)
        if self._ruler is None:
            return max(0.0, ratio * ego_speed)  # chưa có route (tick đầu): không có khoảng cách đáng tin
        here = self._actor.get_location()
        mine = self._ruler.to_mark(here.x, here.y)
        to_gate = float(CarlaDataProvider.get_osc_global_param_value(TO_GATE) or 0.0)
        return max(0.0, ratio * ego_speed + SYNC_GAIN * (mine - ratio * to_gate))

    def _speeding_up(self, target, now):
        if math.isinf(self._max_acceleration):
            return target
        if self._planned is None:
            velocity = self._actor.get_velocity()
            return min(target, math.hypot(velocity.x, velocity.y))
        return min(target, self._planned + self._max_acceleration * max(now - self._planned_at, 0.0))

    def run_step(self):
        target = self._target_speed
        now = GameTime.get_time()
        pace = self._pace() if self._actor and self._actor.is_alive else None
        if pace is not None:
            self._planned = pace
        elif self._planned is None or target >= self._planned:
            self._planned = self._speeding_up(target, now)
        else:
            self._planned = max(target, self._planned - self._max_deceleration * max(now - self._planned_at, 0.0))
        self._planned_at = now
        self._target_speed = self._planned
        try:
            super().run_step()
        finally:
            self._target_speed = target
        if not self._actor or not self._actor.is_alive:
            return
        velocity = self._actor.get_velocity()
        if abs(math.hypot(velocity.x, velocity.y) - self._planned) > HOLD_MPS:
            yaw = math.radians(self._actor.get_transform().rotation.yaw)
            self._actor.set_target_velocity(carla.Vector3D(math.cos(yaw) * self._planned,
                                                           math.sin(yaw) * self._planned, velocity.z))
