"""A pedestrian crossing into the ego's lane, a vehicle parked at the roadside, and the background the description asks
for (tests/world.py: a 2.5 m parking lane right of lane -2, a pavement beyond lane 1)."""

from __future__ import annotations

import math
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest
from app.llm.planner import AssessPrompt
from app.scenario import scene
from app.scenario.check import check
from app.scenario.render import render_xosc
from app.scenario.run_check import deviations
from app.scenario.plan import behaviour_tags
from app.scenario.spec import ActionSpec, ScenarioPlan, StartLane
from test_planner import NO_CONTEXT
from test_scenario import GRAPHS, SCHEMA, SNAPSHOT, action, actor, codes, plan, request, spec

WALKER = "walker.pedestrian.0001"
GRAPH = GRAPHS["Town01"]


def crossing(at: float = 0.9, ds: float = 30.0, edge: str = "right", **extra):
    """Ego 40 km/h in lane -2 (rightmost); a pedestrian 2.5 m beyond the right road edge 30 m ahead runs across at 10 km/h and is
    hit by the ego's front (t_avail 0.93 s: HIGH)."""
    walker = {**actor("ped1", WALKER, 0, ds, 0), "road_edge": edge}
    found = spec([walker, *extra.get("others", [])], [action("ped1", at, "speed", target_speed_kmh=10.0)], ego_kmh=40,
                 critical="ped1")
    return found.model_copy(update={"ego": found.ego.model_copy(update={"start": StartLane(road_id=1, lane_id=-2, s=20)})})


def case(behaviour: str = "pedestrian_crossing", **changes):
    return request(plan(behaviour, "pedestrian", ego_speed_kmh=40, **changes))


def test_the_road_edge_counts_every_driving_lane_out_to_the_roadside():
    lane_1 = GRAPH.locate(1, -1, 40).point
    lane_2 = GRAPH.locate(1, -2, 40).point
    assert GRAPH.road_edge(lane_1, "right") == (5.25, "Parking", 2.5)
    # Across the centre line the other direction's right is the ego's left.
    assert GRAPH.road_edge(lane_1, "left") == (5.25, "Sidewalk", 2.0)
    assert GRAPH.road_edge(lane_2, "right") == (1.75, "Parking", 2.5)
    assert GRAPH.can_park(lane_2, "right") and not GRAPH.can_park(lane_2, "left")
    assert scene.lateral(GRAPH, lane_2, "left", "parked", 1.9) is None
    # Parked in the middle of the parking lane; a pedestrian just off the road; bystanders on the pavement beyond.
    assert scene.lateral(GRAPH, lane_2, "right", "parked", 1.9) == pytest.approx(1.75 + 1.25)
    assert scene.lateral(GRAPH, lane_2, "right", "pedestrian") == pytest.approx(1.75 + scene.RUN_UP_M)
    assert scene.lateral(GRAPH, lane_2, "right", "bystander") == pytest.approx(1.75 + 2.5 + scene.SIDEWALK_M)
    assert scene.lateral(GRAPH, lane_2, "left", "bystander") == pytest.approx(8.75 + scene.SIDEWALK_M)


def test_a_pedestrian_stands_beyond_the_road_edge_facing_the_road_and_is_hit_when_it_crosses():
    result = check(crossing(), case(), [SNAPSHOT], GRAPHS)
    assert isinstance(result, ScenarioPlan), result
    [walker] = result.actors
    # Lane -2 runs along +x at y = 5.25; its right edge is at y = 7.0 (CARLA: right of yaw 0 is +y).
    assert (walker.kind, walker.pose.x, walker.pose.y, walker.pose.yaw) == ("pedestrian", 50.0, 9.5, -90.0)
    assert result.metrics["hazard_s"] == 0.9  # T0: it starts running
    assert result.metrics["hazard_critical_kmh"] == 10.0  # its own top speed in the second after, across the ego's way
    assert result.danger_level == "HIGH" and result.metrics["solid_collision_at_s"] == 2.5
    assert result.lead_in_s == 3.1 and "ped1" not in result.lead_in_starts  # it stands until its action
    left = scene.pose(GRAPH.locate(1, -2, 50).point, "left", 9.35, across=True)
    assert (left.y, left.yaw) == (pytest.approx(5.25 - 9.35), 90.0)


def test_a_pedestrian_must_stand_at_a_road_edge_and_a_parked_vehicle_must_not_move():
    lost = crossing()
    lost = lost.model_copy(update={"actors": [lost.actors[0].model_copy(update={"road_edge": None})]})
    assert "PEDESTRIAN_OFF_EDGE" in codes(check(lost, case(), [SNAPSHOT], GRAPHS))
    moving = crossing(others=[{**actor("car2", "vehicle.audi.a2", 0, 20, 10), "road_edge": "right"}])
    assert "PARKED_MOVES" in codes(check(moving, case(), [SNAPSHOT], GRAPHS))
    # Beyond the left edge of lane -2 is a pavement, no shoulder: nowhere to park.
    parked_left = crossing(others=[{**actor("car2", "vehicle.audi.a2", 0, 20, 0), "road_edge": "left"}])
    assert "NO_ROAD_EDGE" in codes(check(parked_left, case(), [SNAPSHOT], GRAPHS))


def test_an_occluded_pedestrian_needs_a_parked_vehicle_just_behind_it():
    occluded = case("occluded_pedestrian", supporting_actor_kinds=["car"])
    far = crossing(others=[{**actor("car2", "vehicle.audi.a2", 0, 10, 0), "road_edge": "right"}])
    assert "PLAN_BEHAVIOUR_MISMATCH" in codes(check(far, occluded, [SNAPSHOT], GRAPHS))
    near = crossing(others=[{**actor("car2", "vehicle.audi.a2", 0, 26.5, 0), "road_edge": "right"}])
    result = check(near, occluded, [SNAPSHOT], GRAPHS)
    assert isinstance(result, ScenarioPlan), result
    parked = next(item for item in result.actors if item.id == "car2")
    assert (parked.pose.y, parked.pose.yaw) == (pytest.approx(5.25 + 3.0), 0.0)


def test_a_pedestrian_does_not_cross_on_a_bend(monkeypatch):
    """On a bend the ego turns while the pedestrian runs straight: on CARLA they met at the ego's side."""
    from app.scenario import lanes

    turns = []
    monkeypatch.setattr(lanes.Path, "heading_change", lambda self, start, end: turns.append((start, end)) or 25.0)
    assert "PEDESTRIAN_ON_CURVE" in codes(check(crossing(), case(), [SNAPSHOT], GRAPHS))
    # The stretch it looks at: the ego's last 30 m up to the pedestrian, 30 m ahead of the ego (its way starts 10 m behind).
    assert (10.0, 45.0) in turns

def test_a_pedestrian_steps_out_on_the_near_side_straight_into_the_egos_lane():
    lane_1, lane_2 = GRAPH.locate(1, -1, 40).point, GRAPH.locate(1, -2, 40).point
    assert GRAPH.outer_lane(lane_2, "right") and not GRAPH.outer_lane(lane_1, "right")
    assert not GRAPH.outer_lane(lane_1, "left")  # the other direction's lanes lie beyond the centre line
    assert behaviour_tags("occluded_pedestrian", None) == {"outer_lane_right", "roadside_parking_right"}
    assert behaviour_tags("pedestrian_crossing", "left") == {"outer_lane_left"}
    # From lane -1 the pedestrian would first cross lane -2.
    far = crossing()
    far = far.model_copy(update={"ego": far.ego.model_copy(update={"start": StartLane(road_id=1, lane_id=-1, s=20)})})
    assert "PEDESTRIAN_FAR_SIDE" in codes(check(far, case(), [SNAPSHOT], GRAPHS))
    # Road 10 runs into junction 50 at x = 150: 2 m short of it there is no road edge to stand at.
    junction = crossing(ds=48)
    junction = junction.model_copy(update={"ego": junction.ego.model_copy(
        update={"start": StartLane(road_id=10, lane_id=-2, s=100)})})
    assert "ROAD_EDGE_IN_JUNCTION" in codes(check(junction, case(), [SNAPSHOT], GRAPHS))
    # It dashes out: a 6 km/h walk is no corner case unless the description states that speed.
    walk = crossing()
    walk = walk.model_copy(update={"actions": [walk.actions[0].model_copy(update={"target_speed_kmh": 6.0})]})
    [mismatch] = [item for item in check(walk, case(), [SNAPSHOT], GRAPHS).issues if item.code == "PLAN_BEHAVIOUR_MISMATCH"]
    assert "phải chạy lao qua đường" in mismatch.message
    assert "PLAN_BEHAVIOUR_MISMATCH" not in codes(check(walk, case(critical_speed_kmh=6.0), [SNAPSHOT], GRAPHS))


def test_a_parked_vehicle_may_hold_speed_0_and_a_late_pedestrian_is_told_to_start_sooner():
    held = crossing(others=[{**actor("car2", "vehicle.audi.a2", 0, 26.5, 0), "road_edge": "right"}])
    held = held.model_copy(update={"actions": [*held.actions, ActionSpec.model_validate(
        action("car2", 0, "speed", target_speed_kmh=0, acceleration_mps2=0.0))]})
    assert isinstance(check(held, case("occluded_pedestrian", supporting_actor_kinds=["car"]), [SNAPSHOT], GRAPHS),
                      ScenarioPlan)
    late = check(crossing(at=3.5), case(), [SNAPSHOT], GRAPHS)
    [mild] = [item for item in late.issues if item.code == "INCIDENT_TOO_MILD"]
    assert "ego đã đi qua" in mild.message and "tạt đầu" not in mild.message


def test_a_pedestrian_is_written_as_a_walker_at_its_world_pose_that_walks_at_once(tmp_path):
    result = check(crossing(), case(), [SNAPSHOT], GRAPHS)
    xml = render_xosc(result, "Town01")[0]
    root = ET.fromstring(xml.split("\n", 1)[1])
    walker = root.find("./Entities/ScenarioObject[@name='ped1']/Pedestrian")
    assert walker is not None and walker.get("model") == WALKER
    position = root.find("./Storyboard/Init/Actions/Private[@entityRef='ped1']//WorldPosition")
    # OpenSCENARIO is right-handed: y and the heading are CARLA's negated, the heading in radians.
    assert float(position.get("x")) == 50.0 and float(position.get("y")) == -9.5
    assert float(position.get("h")) == pytest.approx(math.pi / 2) and float(position.get("z")) == 1.0
    walk = root.find(".//ManeuverGroup[@name='ped1_maneuvers']//SpeedAction")
    assert walk.find("SpeedActionDynamics").get("dynamicsShape") == "step"
    assert float(walk.find(".//AbsoluteTargetSpeed").get("value")) == pytest.approx(10 / 3.6)
    # It starts running at T0 (lead-in 3.1 s + 0.9 s); CARLA's walker then gets up to speed at WALKER_ACCEL_MPS2.
    start = root.find(".//Event[@name='ped1_0_speed']/StartTrigger//SimulationTimeCondition")
    assert float(start.get("value")) == pytest.approx(3.1 + 0.9)
    if shutil.which("xmllint"):
        file = tmp_path / "scenario.xosc"
        file.write_text(xml, encoding="utf-8")
        checked = subprocess.run(["xmllint", "--noout", "--schema", str(SCHEMA), str(file)], capture_output=True, text=True)
        assert checked.returncode == 0, checked.stderr


def test_the_background_is_only_what_the_description_asks_for_off_the_lanes_and_clear_of_the_pedestrian(tmp_path):
    assert check(crossing(), case(), [SNAPSHOT], GRAPHS).background == []
    result = check(crossing(), case(parked_vehicles=3, bystanders=4), [SNAPSHOT], GRAPHS)
    parked = [item for item in result.background if item.kind == "car"]
    people = [item for item in result.background if item.kind == "pedestrian"]
    assert len(parked) == 3 and len(people) == 4
    # Parked in the parking lane right of lane -2 (only there), facing along; people on the pavement, facing the road.
    assert all(item.pose.y == pytest.approx(5.25 + 3.0) and item.pose.yaw == 0.0 for item in parked)
    assert {round(item.pose.y, 2) for item in people} <= {round(5.25 + 5.45, 2), round(5.25 - 9.95, 2)}
    # Never on the walker's side in the 15 m before it, nor within reach of it.
    for item in parked:
        assert not 50.0 - scene.CROSSING_CLEAR_M <= item.pose.x <= 50.0 + 2.25 + 0.25 + scene.ACTOR_CLEAR_M
    assert all(abs(item.pose.x - 50.0) >= 0.25 + 0.25 + scene.ACTOR_CLEAR_M for item in people)
    root = ET.fromstring(render_xosc(result, "Town01")[0].split("\n", 1)[1])
    names = {item.get("name") for item in root.iter("ScenarioObject")}
    assert {"parked1", "parked2", "parked3", "bystander1", "bystander4"} <= names


def test_the_planner_takes_the_background_only_from_a_quoted_scene():
    prompt = "Ngã tư đông người, 3 xe đỗ ven đường, người đi bộ băng qua đường"
    base = {"actor_quote": "người đi bộ", "actor_kinds": ["pedestrian"], "situation_quote": "băng qua đường",
            "situation_behaviours": ["pedestrian_crossing"], "unsupported": None, "questions": [], **NO_CONTEXT}
    stated = AssessPrompt.model_validate({**base, "scene_quote": "đông người, 3 xe đỗ ven đường", "parked_vehicles": 3,
                                          "bystanders": 8})
    assert stated.fixed(prompt) == {"parked_vehicles": 3, "bystanders": 8}
    invented = AssessPrompt.model_validate({**base, "scene_quote": "khu dân cư", "parked_vehicles": 3, "bystanders": 3})
    assert invented.fixed(prompt) == {}


def test_a_pedestrian_is_only_planned_for_a_pedestrian_behaviour_and_keeps_the_background():
    from app.scenario import coverage

    found = coverage.cases(behaviours=["pedestrian_crossing", "sudden_brake"], actor_kinds=["pedestrian", "car"],
                           fixed={"parked_vehicles": 3, "bystanders": 40}, objective_quote=None, requirement_ref=None,
                           snapshots=[SNAPSHOT], graphs=GRAPHS, form={}, levels=None, seed=3)
    assert {(item.behaviour, item.critical_actor_kind) for item in found} == {
        ("pedestrian_crossing", "pedestrian"), ("sudden_brake", "car")}
    assert all(item.parked_vehicles == 3 and item.bystanders == 10 for item in found)  # at most MAX_BACKGROUND


def test_on_carla_a_walker_counts_its_own_speed_over_the_second_after_t0():
    result = check(crossing(), case(), [SNAPSHOT], GRAPHS)
    frames = []
    for step in range(0, 120):
        t = step * 0.05
        ego_x = 20.0 + 40 / 3.6 * (t - 0.0) - 40 / 3.6 * result.lead_in_s
        # The walker gets up to speed at 4.5 m/s² from T0 (lead 3.1 s + hazard 0.9 s).
        walking = min(max((t - 4.0) * 4.5, 0.0), 10 / 3.6)
        frames.append({"t": round(t, 2), "a": [[1, ego_x, 5.25, 0.0, 40 / 3.6], [2, 50.0, 9.5, -90.0, walking]]})
    trace = {"actors": {"1": {"role": "hero", "length": 4.8}, "2": {"role": "ped1", "length": 0.5}}, "frames": frames}
    assert deviations(result, trace) == []
    # A walker that appears 2 m further along the road than planned: the message says where the gap went.
    for frame in frames:
        frame["a"][1][1] = 52.0
    [off] = deviations(result, trace)
    assert "ped1 xuất hiện lệch +2.0 m dọc, +0.0 m ngang" in off
    assert "ego chạy 44.4 m từ lúc bắt đầu tới T0, kế hoạch 44.4 m; trước lúc bắt đầu" in off


def test_on_carla_a_pedestrian_must_be_hit_by_the_egos_front():
    """The ego hits it with its side when it steps in late: the run is not the planned corner case."""
    result = check(crossing(), case(), [SNAPSHOT], GRAPHS)
    frames = []
    for step in range(0, 120):
        t = step * 0.05
        ego_x = 20.0 + 40 / 3.6 * t - 40 / 3.6 * result.lead_in_s
        ramp = min(max(t - 4.0, 0.0), 10 / 3.6 / 4.5)  # across the road, towards -y, up to speed at 4.5 m/s²
        walked = 4.5 * ramp ** 2 / 2 + max(t - 4.0 - ramp, 0.0) * 10 / 3.6
        frames.append({"t": round(t, 2), "a": [[1, ego_x, 5.25, 0.0, 40 / 3.6], [2, 50.0, 9.5 - walked, -90.0, 10 / 3.6]]})

    def hit_at(t: float) -> dict:
        return {"actors": {"1": {"role": "hero", "length": 4.8}, "2": {"role": "ped1", "length": 0.5}}, "frames": frames,
                "events": [{"t": t, "type": "collision", "actor": 1, "other": 2}]}

    # At t = 5.55 the walker (x = 50) is 0.4 m ahead of the ego's front bumper: hit by the front.
    assert deviations(result, hit_at(5.55)) == []
    [side] = deviations(result, hit_at(5.8))  # 0.25 s later the ego's front is 2.4 m past it: its side
    assert "ped1 chạm ego cách đầu xe 2.4 m (hông hoặc đuôi xe)" in side
    assert "đi được 1.9 m, kế hoạch 1.9 m" in side


def test_a_pedestrians_walk_is_worked_out_for_the_wanted_level():
    """From numbers far off (80 m ahead, a 2 km/h walk) it runs at 10 km/h, starts when it reaches the middle of the
    ego's front as the ego arrives, and its run-up is found by secant steps; the search then only fine-tunes: HIGH
    within a few dozen evaluations, and the ego's front hits it."""
    import random
    import time

    from app.scenario.solve import Context, _walk_to_meet, search

    far = crossing(ds=80.0)
    far = far.model_copy(update={"actions": [far.actions[0].model_copy(update={"target_speed_kmh": 2.0})]})
    wanted = request(plan("pedestrian_crossing", "pedestrian", ego_speed_kmh=40), difficulty="HIGH")
    met = _walk_to_meet(far, Context(wanted, SNAPSHOT, GRAPH, time.perf_counter() + 30))
    assert 25 <= met.actors[0].ds_m <= 35 and met.actions[0].target_speed_kmh == 10.0
    assert 0.6 <= met.actors[0].run_up_m <= 4.0
    ctx = Context(wanted, SNAPSHOT, GRAPH, time.perf_counter() + 30)
    found = search(far, ctx, random.Random(1), budget=200)
    assert found.cost == 0 and ctx.evaluations < 120
    result = check(found.spec, wanted, [SNAPSHOT], GRAPHS)
    assert isinstance(result, ScenarioPlan), result
    assert result.danger_level == "HIGH" and result.metrics["solid_collision_at_s"] is not None
    # A stated gap is kept as it is; the running speed follows from it.
    stated = request(plan("pedestrian_crossing", "pedestrian", ego_speed_kmh=40, hazard_gap_m=20.0))
    kept = check(_walk_to_meet(far, Context(stated, SNAPSHOT, GRAPH, time.perf_counter() + 30)), stated, [SNAPSHOT], GRAPHS)
    assert isinstance(kept, ScenarioPlan) and kept.metrics["hazard_gap_m"] == pytest.approx(20.0, abs=1.0)


def test_a_pedestrian_runs_faster_when_even_the_shortest_run_up_leaves_the_ego_too_much_time():
    """At 25 km/h a 10 km/h run from 0.6 m beyond the edge still gives the ego more than CRITICAL's time: it runs
    faster instead (on CARLA's Town03 the edge lay about 4 m from the ego lane's centre, too far for HIGH at 10 km/h)."""
    import time

    from app.scenario.solve import Context, _walk_to_meet

    far = crossing(ds=80.0)
    far = far.model_copy(update={"ego": far.ego.model_copy(update={"speed_kmh": 25})})
    wanted = request(plan("pedestrian_crossing", "pedestrian", ego_speed_kmh=25), difficulty="CRITICAL")
    met = _walk_to_meet(far, Context(wanted, SNAPSHOT, GRAPH, time.perf_counter() + 30))
    assert met.actors[0].run_up_m == 0.6 and met.actions[0].target_speed_kmh > 10.0
    result = check(met, wanted, [SNAPSHOT], GRAPHS)
    assert isinstance(result, ScenarioPlan) and result.danger_level == "CRITICAL"
