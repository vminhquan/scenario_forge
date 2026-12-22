"""ScenarioRunner controller for every vehicle that must not react: the no-brain ego and the scenario's other vehicles.

Loaded by ScenarioRunner (actor_control.py imports a `module` ending in .py from its path, class
ScenarioForgeVehicleControl), so it runs in the runner's Python with carla and srunner: the Bridge never imports it.

The vehicle drives with CARLA physics: ScenarioRunner's NpcVehicleControl steers, throttles and brakes it along its
lane (LocalPlanner). simple_vehicle_control is not used: it sets the velocity with no vertical part and the turn rate
every tick, so vehicles float above the road and slide through bends.

NpcVehicleControl only puts the speed back once it is more than 3 m/s off, and its PID otherwise runs 5-10 km/h
slow. This controller also puts the horizontal velocity back once it is more than HOLD_MPS off the planned speed,
keeping the vertical part (gravity, suspension). The planned speed slows down to a new target at the rate the XOSC's
SpeedActions give (max_deceleration, m/s²) and speeds up at once: a limit there would also hold back the start speed,
which ScenarioRunner sets as a target after the first ticks. With max_acceleration it speeds up at that rate instead,
from the speed it has (the "cruise" driver of a run from standstill: it gets going like a driving system and never
reacts).

In a run with a driving system under test that starts from standstill (scenario_forge_ads_gate.py), a vehicle with
sync_* arguments keeps pace with the ego until the ego passes the gate: it drives sync_ratio × the ego's speed and
closes on sync_ratio × the ego's distance to the gate (its own place then is sync_x, sync_y), so it reaches
its planned place and speed together with the ego. Distances run along its route once ScenarioRunner hands it over. After that it follows its SpeedActions.
"""

import math
import os
import sys

import carla
from srunner.scenariomanager.actorcontrols.npc_vehicle_control import NpcVehicleControl
from srunner.scenariomanager.carla_data_provider import CarlaDataProvider
from srunner.scenariomanager.timer import GameTime

# Off by up to this much, a vehicle drifts under 1 m from the plan over the 4 s of steady driving before the hazard.
HOLD_MPS = 0.2
# Keeping pace: speed added per metre behind its place (1/s).
SYNC_GAIN = 0.5
# Global parameters published by scenario_forge_ads_gate.py.
ELAPSED, TO_GATE, EGO_SPEED = "sf_t0_elapsed", "sf_ego_to_gate_m", "sf_ego_speed_mps"

# Loaded by its path: its sibling scenario_forge_route.py is imported from the same folder.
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
        """Its route: keeping pace measures along it (a straight line misjudges a bend)."""
        points = [(item.location.x, item.location.y) for item in waypoints or []]
        if self._sync is not None and len(points) >= 2:
            self._ruler = Ruler(points, self._sync[1:3])
        super().update_waypoints(waypoints, *args)

    def _pace(self):
        """The speed keeping pace with the ego; None once the ego has passed the gate, or without sync_*."""
        if self._sync is None:
            return None
        elapsed = CarlaDataProvider.get_osc_global_param_value(ELAPSED)
        if elapsed is None or float(elapsed) >= 0:
            self._sync = None
            return None
        ratio = self._sync[0]
        ego_speed = float(CarlaDataProvider.get_osc_global_param_value(EGO_SPEED) or 0.0)
        if self._ruler is None:
            return max(0.0, ratio * ego_speed)  # no route yet (the first tick): no distance to trust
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
