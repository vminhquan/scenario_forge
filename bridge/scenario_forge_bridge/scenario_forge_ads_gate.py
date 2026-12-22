"""ScenarioRunner controller wrapping the ego's driving system under test (ADS) in a run that starts from standstill.

Loaded by ScenarioRunner like scenario_forge_vehicle_control.py (class ScenarioForgeAdsGate), so it runs in the
runner's Python: the Bridge never imports it. The ADS itself is another controller (`inner_module`, its arguments
`inner_*`) that this one drives unchanged.

ScenarioRunner AND-s the conditions of a ConditionGroup only as "each was true once" (every condition is a oneshot),
so "at the gate AND at the prompt's speed" cannot be a storyboard trigger. This controller watches the ego instead
and publishes, as global OpenSCENARIO parameters the storyboard reads (ParameterCondition):

- sf_t0_elapsed: seconds since the ego passed the gate (the line across its lane at the gate pose) at the prompt's
  speed ± tolerance; T0_NOT_YET before, and for good when it passed at another speed (the run is then invalid: the
  Bridge says why from the trace).
- sf_ego_to_gate_m and sf_ego_speed_mps: how far the gate still is ahead of the ego and its speed, for the vehicles
  keeping pace with it (scenario_forge_vehicle_control.py, sync_* arguments).

Distances run along the ego's route (scenario_forge_route.py) once ScenarioRunner hands it over.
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

# ScenarioRunner loads this file by its path: its sibling scenario_forge_route.py is imported from the same folder.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scenario_forge_route import Ruler  # noqa: E402


def ahead_of(location, gate_x, gate_y, gate_yaw_rad):
    """How far the gate line lies ahead of `location` along the gate's heading (negative once past it): only until
    the route arrives (update_waypoints), which measures along the lane."""
    return (gate_x - location.x) * math.cos(gate_yaw_rad) + (gate_y - location.y) * math.sin(gate_yaw_rad)


def ruler_of(waypoints, mark_x, mark_y):
    """Ruler along ScenarioRunner's route (carla.Transform list) to the mark; None for a route of under two points."""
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
        # Set now, as floats: the storyboard compares them from its first tick, before any run_step.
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
                # Passed between two ticks: back to when the line was crossed.
                self._passed_at = now + ahead / max(speed, 0.1)
            else:
                self._missed = True
        values = {TO_GATE: ahead, EGO_SPEED: speed}
        if self._passed_at is not None:
            values[ELAPSED] = now - self._passed_at
        CarlaDataProvider.update_osc_global_params(values)
