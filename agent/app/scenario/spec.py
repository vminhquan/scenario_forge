"""The scenario the LLM composes, and the checked plan built from it.

Nothing here names a scenario type: a cut-in, a braking lead vehicle or a slow truck are all a few actors placed
relative to the ego plus timed actions. Fields are all required with null meaning "not set": the API's strict
tool schema does not allow defaults.
"""

from __future__ import annotations

from typing import Any, Literal

from app.catalog.models import Pose
from app.scenario.environment import EnvironmentSelection
from pydantic import BaseModel, Field


class StartLane(BaseModel):
    road_id: int
    lane_id: int
    s: float


class EgoSpec(BaseModel):
    blueprint_id: str | None = Field(description="Null when the request locks the ego car.")
    start: StartLane = Field(description="The ego's position, copied exactly from a find_locations result.")
    speed_kmh: float


class ActorSpec(BaseModel):
    id: str = Field(description="Short unique name (letters, digits, underscore), e.g. moto1, truck1.")
    blueprint_id: str = Field(description="An id from catalog.vehicles (or catalog.pedestrians), of the kind case_plan "
                                          "asks for.")
    lane_offset: int = Field(description="Starting lane relative to the ego's lane: 0 same lane, +1 left, -1 right (in the "
                                         "driving direction). Only a same-direction lane that exists at ds_m (see "
                                         "describe_location). 0 when road_edge is set.")
    ds_m: float = Field(description="Longitudinal position relative to the ego, centre to centre (m): + ahead, - behind.")
    speed_kmh: float
    road_edge: Literal["left", "right"] | None = Field(default=None, description=(
        "A pedestrian, or a vehicle parked at the roadside (speed_kmh 0, no actions), stands just beyond the edge of the "
        "driving lanes on this side of the ego's travel, at ds_m; null for a vehicle driving in a lane."))
    run_up_m: float | None = Field(default=None, description=(
        "A pedestrian only: how far beyond the road edge it starts its dash into the road (m, 0.6-4); null: 2.5, and "
        "null for a vehicle. The system tunes it with the speeds."))


class ActionSpec(BaseModel):
    actor: str = Field(description="The actor's id (not the ego).")
    at_time_s: float = Field(description="When the action starts (simulation seconds).")
    type: Literal["speed", "lane_change", "brake_to_stop"]
    target_speed_kmh: float | None = Field(description="type=speed: target speed.")
    acceleration_mps2: float | None = Field(description="type=speed/brake_to_stop: magnitude of the acceleration or deceleration (m/s²).")
    direction: Literal["into_ego_lane", "left", "right"] | None = Field(
        description="type=lane_change: into_ego_lane (the system works out left/right to enter the ego's lane), or "
                    "left/right as seen by the actor.")
    duration_s: float | None = Field(description="type=lane_change: lane-change duration (s).")


class ScenarioSpec(BaseModel):
    """Submit the scenario that carries out case_plan; weather and lighting come from case_plan. The system checks it by
    simulation and writes the XOSC; otherwise it answers with the problems and their numbers (and tunes the numbers
    itself when only they are off)."""

    map_name: str
    title: str = Field(description="Short title of the scenario, in Vietnamese.")
    ego: EgoSpec
    actors: list[ActorSpec]
    actions: list[ActionSpec]
    critical_actor: str = Field(description="id of the actor that causes the incident (of kind case_plan.critical_actor_kind).")
    duration_s: float = Field(description="Scenario duration (s), 5-30.")


class ResolvedActor(BaseModel):
    """An actor placed on a real lane: what the exporter writes."""

    id: str
    blueprint_id: str
    kind: str
    length_m: float
    width_m: float
    height_m: float
    road_id: int
    lane_id: int
    s: float
    speed_kmh: float
    # Off the driving lanes (a pedestrian, a parked vehicle): CARLA world pose, the yaw being the way it faces (and walks);
    # road_id/lane_id/s are then the ego's lane abreast of it.
    pose: Pose | None = None
    road_edge: Literal["left", "right"] | None = None


class ResolvedAction(ActionSpec):
    # Speed when the action starts, from the simulation: the exporter turns rates into durations and distances with it.
    speed_at_start_kmh: float
    # The side a lane change actually goes ("into_ego_lane" resolved to left/right by the simulation).
    resolved_direction: Literal["left", "right"] | None = None


class AdsActorStart(BaseModel):
    """A vehicle keeping pace with the ego until the gate in a run with an ADS (app.scenario.ads)."""

    start: Pose
    gate: Pose  # where it is when the ego reaches the gate
    ratio: float  # its speed / the ego's before the gate
    route: list[list[float]]  # [x, y, z] along its lane, CARLA world coordinates


class AdsStart(BaseModel):
    """How a run with a driving system under test starts and when its timeline begins (app.scenario.ads)."""

    gate: Pose  # the ego's centre at the sync moment
    gate_time_s: float  # that moment on the XOSC's own timeline (lead-in included)
    speed_mps: float  # the prompt's ego speed, to be held when the gate is reached
    tolerance_mps: float
    ego: Pose  # standing start, the run-up back from the gate
    route: list[list[float]]
    actors: dict[str, AdsActorStart] = Field(default_factory=dict)


class ScenarioPlan(BaseModel):
    title: str
    ego: ResolvedActor
    actors: list[ResolvedActor]
    actions: list[ResolvedAction]
    critical_actor: str
    duration_s: float
    environment: EnvironmentSelection
    # Critical interaction measured by the simulation (non-reacting ego): min TTC, when, gap, distance...
    metrics: dict[str, float | str | bool | None] = Field(default_factory=dict)
    # Numbers the system tuned by simulation after the LLM's submission (structure stays the LLM's).
    tuning: list[str] = Field(default_factory=list)
    # How hard the incident is to avoid (LOW/MEDIUM/HIGH/CRITICAL), from its t_avail (app.scenario.check), and why.
    danger_level: str | None = None
    danger_reason: str | None = None
    # Seconds of steady driving the XOSC adds before the scenario so the ego drives steadily for a while before the
    # hazard; every moving vehicle then starts this much earlier on its lane (lead_in_starts, by actor id).
    lead_in_s: float = 0.0
    lead_in_starts: dict[str, StartLane] = Field(default_factory=dict)
    # Where the ego and every vehicle on a lane start in the XOSC (after the lead-in), in CARLA world coordinates.
    start_poses: dict[str, Pose] = Field(default_factory=dict)
    # How a run with a driving system under test starts from standstill and still meets the prompt at T0.
    ads_start: AdsStart | None = None
    # Parked vehicles and standing people the description asks for (app.scenario.scene): static, never in the incident.
    background: list[ResolvedActor] = Field(default_factory=list)
    # The checked spec this plan was built from: the structure a family's other cases are tuned from (not stored).
    spec: ScenarioSpec | None = Field(default=None, exclude=True)

    @property
    def start_id(self) -> str:
        return f"{self.ego.road_id}:{self.ego.lane_id}:{self.ego.s:g}"


class ValidationIssue(BaseModel):
    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    field: str | None = None
    # The same spec with only numbers changed so that this issue passes (found by simulation), and what changed.
    fix: Any = Field(default=None, exclude=True)
    fix_note: str | None = Field(default=None, exclude=True)


class ValidationResult(BaseModel):
    valid: bool
    issues: list[ValidationIssue] = Field(default_factory=list)
