from __future__ import annotations

import math
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from app.contracts import GenerationRequest
from app.scenario.check import check
from app.scenario.explore import describe, find_starts
from app.scenario.lanes import LaneGraph
from app.scenario.render import render_xosc
from app.scenario.spec import ActionSpec, ScenarioPlan, ScenarioSpec, StartLane, ValidationResult
from world import snapshot

SCHEMA = Path(__file__).resolve().parents[1] / "knowledge/schemas/OpenSCENARIO_1_0.xsd"
SNAPSHOT = snapshot()
GRAPHS = {"Town01": LaneGraph(SNAPSHOT.catalog)}


def plan(behaviour: str = "cut_in", kind: str = "motorcycle", **changes) -> dict:
    return {"case_no": 1, "map_name": "Town01", "title": "test", "behaviour": behaviour, "critical_actor_kind": kind,
            "supporting_actor_kinds": [], "side": None, "road": None, "ego_speed_kmh": 50, "weather_preset": "ClearNoon",
            "lighting": "day", "details": "",
            "objective": {"category": "SOTIF", "statement": "Kiểm tra ego tránh được xe máy tạt đầu", "odd_position": "INSIDE", "requirement_ref": None}, **changes}


def request(case: dict | None = None, **changes) -> GenerationRequest:
    return GenerationRequest.model_validate({"session_id": "s", "prompt": "Tình huống nguy hiểm cho ô tô ego",
                                             "selected_snapshots": [SNAPSHOT], "ego_blueprint_id": "vehicle.tesla.model3",
                                             "case_plan": case or plan(), **changes})


def action(actor: str, at: float, kind: str, **values) -> dict:
    return {"actor": actor, "at_time_s": at, "type": kind, "target_speed_kmh": None, "acceleration_mps2": None,
            "direction": None, "duration_s": None, **values}


def spec(actors: list[dict], actions: list[dict], *, ego_kmh: float = 50, critical: str | None = None,
         duration: float = 8, start_s: float = 20) -> ScenarioSpec:
    return ScenarioSpec.model_validate({
        "map_name": "Town01", "title": "test", "ego": {"blueprint_id": None, "start": {"road_id": 1, "lane_id": -1, "s": start_s},
                                                        "speed_kmh": ego_kmh},
        "actors": actors, "actions": actions, "critical_actor": critical or actors[0]["id"], "duration_s": duration,
    })


def actor(name: str, blueprint: str, lane_offset: int, ds: float, kmh: float) -> dict:
    return {"id": name, "blueprint_id": blueprint, "lane_offset": lane_offset, "ds_m": ds, "speed_kmh": kmh}


MOTO = "vehicle.yamaha.yzf"
TRUCK = "vehicle.carlamotors.carlacola"


def cut_in(**changes) -> ScenarioSpec:
    """Motorcycle from the right lane, 16 m ahead and slower than the ego, merges into the ego's lane then slows down
    (t_avail 0.89 s: level HIGH)."""
    values = {"ds": 16, "moto_kmh": 30, "ego_kmh": 50, "at": 1, "brake_to": 25}
    values.update(changes)
    return spec([actor("moto1", MOTO, -1, values["ds"], values["moto_kmh"])],
                [action("moto1", values["at"], "lane_change", direction="left", duration_s=2.0),
                 action("moto1", values["at"] + 2, "speed", target_speed_kmh=values["brake_to"], acceleration_mps2=3)],
                ego_kmh=values["ego_kmh"])


def codes(result) -> set[str]:
    assert isinstance(result, ValidationResult), result
    return {issue.code for issue in result.issues}


def issue_of(result, code: str):
    assert isinstance(result, ValidationResult), result
    [found] = [item for item in result.issues if item.code == code]
    return found


def test_lane_graph_follows_topology_and_same_direction_neighbours():
    graph = GRAPHS["Town01"]
    path = graph.path(1, -1, 250, ahead=150, behind=40)
    assert {point.road_id for point in path.points} == {1, 2} and round(path.origin) == 40
    assert path.length == pytest.approx(190, abs=2.5)
    start = graph.locate(1, -1, 51).point
    assert graph.neighbor(start, "right").lane_id == -2
    assert graph.neighbor(start, "left") is None  # lane 1 runs the other way
    assert graph.offset_lane(graph.locate(1, -2, 50).point, 1).lane_id == -1


def test_a_motorcycle_cut_in_passes_and_exports_valid_open_scenario(tmp_path: Path):
    plan = check(cut_in(), request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan), plan
    assert plan.actors[0].kind == "motorcycle" and plan.actors[0].lane_id == -2 and plan.actors[0].s == 36
    assert plan.metrics["min_ttc_s"] is not None and plan.metrics["min_ttc_s"] <= 3
    xml, _ = render_xosc(plan, "Town01")
    root = ET.fromstring(xml.split("\n", 1)[1])
    assert root.find(".//ScenarioObject[@name='moto1']/Vehicle").get("vehicleCategory") == "motorbike"
    assert root.find(".//RelativeTargetLane").attrib == {"entityRef": "moto1", "value": "1"}
    # The hazard comes early: every moving vehicle starts earlier on its lane so the ego drives steadily for 4 s first.
    hazard, lead = plan.metrics["hazard_s"], plan.lead_in_s
    assert hazard < 4 and lead == math.ceil((4 - hazard) * 10) / 10 and set(plan.lead_in_starts) == {"hero", "moto1"}
    assert hazard + lead >= 4
    moto = plan.lead_in_starts["moto1"]
    assert (moto.road_id, moto.lane_id) == (1, -2) and moto.s == pytest.approx(36 - plan.actors[0].speed_kmh / 3.6 * lead, abs=0.1)
    # The XOSC places it exactly where the lane-in start lies in CARLA world coordinates (y and heading negated).
    pose = plan.start_poses["moto1"]
    assert set(plan.start_poses) == {"hero", "moto1"}
    placed = root.find(".//Private[@entityRef='moto1']//WorldPosition").attrib
    assert (float(placed["x"]), -float(placed["y"])) == pytest.approx((pose.x, pose.y))
    first = min(action.at_time_s for action in plan.actions)
    starts = [float(item.get("value")) for item in root.iter("SimulationTimeCondition")
              if item.get("rule") == "greaterThan"]
    assert pytest.approx(first + lead) in starts and pytest.approx(plan.duration_s + lead) in starts
    # The Bridge judges the run by what the ego hits first: the critical actor and T0, when the hazard starts (the
    # cut-in has moved 0.375 m sideways: a little after its lane change starts).
    parameters = {item.get("name"): item.get("value") for item in root.iter("ParameterDeclaration")}
    critical_start = min(action.at_time_s for action in plan.actions if action.actor == "moto1")
    assert parameters["critical_actor"] == "moto1"
    assert critical_start < hazard and float(parameters["incident_start_s"]) == pytest.approx(hazard + lead)
    if shutil.which("xmllint"):
        file = tmp_path / "scenario.xosc"
        file.write_text(xml, encoding="utf-8")
        result = subprocess.run(["xmllint", "--noout", "--schema", str(SCHEMA), str(file)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr


def test_xosc_ends_when_the_ego_collides_or_the_duration_expires():
    plan = check(cut_in(), request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan)
    root = ET.fromstring(render_xosc(plan, "Town01")[0])
    for stop in (root.find("./Storyboard/Story/Act/StopTrigger"), root.find("./Storyboard/StopTrigger")):
        assert stop is not None
        groups = stop.findall("ConditionGroup")
        assert any(group.find("./Condition/ByValueCondition/SimulationTimeCondition") is not None for group in groups)
        collisions = [group.find("./Condition/ByEntityCondition") for group in groups]
        collisions = [condition for condition in collisions
                      if condition is not None and condition.find("./EntityCondition/CollisionCondition") is not None]
        assert len(collisions) == 1
        assert collisions[0].find("./TriggeringEntities/EntityRef").get("entityRef") == "hero"
        assert collisions[0].find("./EntityCondition/CollisionCondition") is not None
    assert root.find("./Storyboard/StopTrigger/ConditionGroup/Condition[@name='criteria_CollisionTest']") is not None
    # A driving system that stopped short of the hazard ends the run (ScenarioRunner reads only the Act's StopTrigger).
    still = root.find("./Storyboard/Story/Act/StopTrigger//StandStillCondition")
    assert still is not None and float(still.get("duration")) == 2


def test_other_road_users_and_manoeuvres_need_no_special_code():
    truck = spec([actor("truck1", TRUCK, -1, 15, 30)], [action("truck1", 0.5, "lane_change", direction="left", duration_s=3.0)],
                 ego_kmh=55)
    assert isinstance(check(truck, request(plan(kind="truck", ego_speed_kmh=55)), [SNAPSHOT], GRAPHS), ScenarioPlan)
    braking = spec([actor("lead", "vehicle.audi.a2", 0, 14, 50)], [action("lead", 2, "brake_to_stop", acceleration_mps2=6)])
    result = check(braking, request(plan("sudden_brake", "car")), [SNAPSHOT], GRAPHS)
    assert isinstance(result, ScenarioPlan) and result.metrics["min_ttc_s"] <= 3
    # Braking from 2 s on: 2 s of steady driving are added before it, so the hazard comes 4 s after the start.
    assert result.metrics["hazard_s"] == 2 and result.lead_in_s == 2 and set(result.lead_in_starts) == {"hero", "lead"}
    # Braking from 4 s on: the ego has driven steadily long enough, nothing is added before it.
    later = spec([actor("lead", "vehicle.audi.a2", 0, 14, 50)], [action("lead", 4, "brake_to_stop", acceleration_mps2=6)])
    later_plan = check(later, request(plan("sudden_brake", "car")), [SNAPSHOT], GRAPHS)
    assert isinstance(later_plan, ScenarioPlan) and later_plan.lead_in_s == 0 and later_plan.lead_in_starts == {}
    # With no road behind the start for that, the place is unfit: the system under test would still be starting up.
    no_room = braking.model_copy(update={"ego": braking.ego.model_copy(update={"start": StartLane(road_id=0, lane_id=-1, s=10)})})
    assert codes(check(no_room, request(plan("sudden_brake", "car")), [SNAPSHOT], GRAPHS)) == {"NO_WARM_UP"}
    # Nor through a junction behind the start: on CARLA every vehicle would pick its own way through it.
    from app.scenario.check import lead_in

    ego = result.ego
    assert lead_in(GRAPHS["Town01"], ego.model_copy(update={"road_id": 12, "lane_id": -1, "s": 40}), [], 0.0) is None
    assert lead_in(GRAPHS["Town01"], ego.model_copy(update={"road_id": 12, "lane_id": -1, "s": 70}), [], 0.0) is not None


def test_a_motorcycle_merging_far_ahead_is_no_incident():
    # Seen live: 104.6 km/h ego, 65 km/h motorcycle 250 m ahead; it passed the old checks and was never seen.
    far = spec([actor("moto1", MOTO, -1, 250, 65)], [action("moto1", 1, "lane_change", direction="left", duration_s=1.6)],
               ego_kmh=104.6, duration=5)
    result = check(far, request(plan(ego_speed_kmh=104.6)), [SNAPSHOT], GRAPHS)
    assert "tạt đầu phải sát hơn" in issue_of(result, "CUT_IN_TOO_FAR").message
    # A lead vehicle braking gently far ahead: the closest approach is reported with the numbers needed.
    mild = spec([actor("lead", "vehicle.audi.a2", 0, 55, 50)], [action("lead", 2, "speed", target_speed_kmh=40, acceleration_mps2=1)])
    issue = issue_of(check(mild, request(plan("slow_vehicle", "car")), [SNAPSHOT], GRAPHS), "INCIDENT_TOO_MILD")
    assert "TTC nhỏ nhất" in issue.message and "cần khoảng cách" in issue.message


def test_a_motorcycle_pulling_away_is_no_incident():
    result = check(cut_in(moto_kmh=70, brake_to=70), request(), [SNAPSHOT], GRAPHS)
    assert codes(result) == {"CUT_IN_TOO_FAR"} and "đã thử bằng mô phỏng: đạt" in result.issues[0].message


def no_room() -> ScenarioSpec:
    """A 10 km/h motorcycle merging 14 m ahead of a 60 km/h ego: braking at once cannot avoid it."""
    return spec([actor("moto1", MOTO, -1, 14, 10)], [action("moto1", 0, "lane_change", direction="left", duration_s=1.5)],
                ego_kmh=60)


def test_a_cut_in_with_no_room_is_unavoidable():
    result = check(no_room(), request(), [SNAPSHOT], GRAPHS)
    assert codes(result) == {"INCIDENT_UNAVOIDABLE"} and "không thể tránh" in result.issues[0].message


def test_the_kind_limits_apply_to_every_actor():
    quick_truck = spec([actor("truck1", TRUCK, -1, 15, 45)], [action("truck1", 0.5, "lane_change", direction="left", duration_s=1.6)])
    assert "LANE_CHANGE_TOO_FAST" in codes(check(quick_truck, request(), [SNAPSHOT], GRAPHS))
    fast_bike = spec([actor("bike", "vehicle.bh.crossbike", -1, 10, 60)], [])
    assert "SPEED_LIMIT" in codes(check(fast_bike, request(), [SNAPSHOT], GRAPHS))


def test_tuning_repairs_a_motorcycle_lane_change_below_its_physical_minimum():
    from app.scenario.check import tune

    too_fast = cut_in().model_copy(update={"actions": [
        cut_in().actions[0].model_copy(update={"duration_s": 1.0}), *cut_in().actions[1:]]})
    plan = tune(too_fast, request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan), plan
    assert plan.actions[0].duration_s >= 1.4
    assert any(note.startswith("LANE_CHANGE_TOO_FAST") for note in plan.tuning)


def test_what_the_plan_fixes_must_show():
    assert "PLAN_ACTOR_MISMATCH" in codes(check(cut_in(), request(plan(kind="truck")), [SNAPSHOT], GRAPHS))
    assert "PLAN_ACTOR_MISSING" in codes(check(cut_in(), request(plan(supporting_actor_kinds=["bus"])), [SNAPSHOT], GRAPHS))
    assert "PLAN_ROAD_MISMATCH" in codes(check(cut_in(), request(plan(road="curve")), [SNAPSHOT], GRAPHS))
    assert "PLAN_SPEED_MISMATCH" in codes(check(cut_in(), request(plan(ego_speed_kmh=90)), [SNAPSHOT], GRAPHS))
    # The motorcycle comes from the right lane: a plan from the left is not met.
    left = check(cut_in(), request(plan(side="left")), [SNAPSHOT], GRAPHS)
    assert codes(left) == {"PLAN_BEHAVIOUR_MISMATCH"} and "+1 (trái)" in left.issues[0].message
    # Weather and light are the plan's, not the composing LLM's.
    rain = check(cut_in(), request(plan(weather_preset="HardRainNight", lighting="night")), [SNAPSHOT], GRAPHS)
    assert isinstance(rain, ScenarioPlan) and rain.environment.weather_preset == "HardRainNight"
    assert rain.environment.road_surface == "wet"


def test_placement_and_road_problems_are_reported():
    assert "NO_SUCH_LANE" in codes(check(spec([actor("x", MOTO, 1, 10, 50)], []), request(), [SNAPSHOT], GRAPHS))
    overlap = spec([actor("x", "vehicle.audi.a2", 0, 2, 50)], [])
    assert "INITIAL_OVERLAP" in codes(check(overlap, request(), [SNAPSHOT], GRAPHS))
    # Road 2 ends 80 m after the ego's start; the only other actor is behind it.
    behind = spec([actor("x", MOTO, -1, -20, 50)], [])
    end_of_road = behind.model_copy(update={"ego": behind.ego.model_copy(update={"start": StartLane(road_id=2, lane_id=-1, s=120)})})
    assert "EGO_RUNS_OUT_OF_ROAD" in codes(check(end_of_road, request(), [SNAPSHOT], GRAPHS))
    locked = cut_in().model_copy(update={"ego": cut_in().ego.model_copy(update={"blueprint_id": "vehicle.audi.a2"})})
    assert "EGO_LOCKED" in codes(check(locked, request(), [SNAPSHOT], GRAPHS))


def test_map_questions_answer_from_the_lane_graph():
    found = find_starts(GRAPHS["Town01"], tags=["multi_lane"], min_path_m=200, adjacent_lane="right", seed=1, limit=5)
    assert found["total_matching"] > 0 and all(start["lane_id"] == -1 for start in found["starts"])
    assert find_starts(GRAPHS["Town01"], tags=["curve"], min_path_m=None, seed=1, limit=5)["total_matching"] == 0
    # Lane -2 ends where road 2 ends: a start needing 150 m of it must be far enough from that end.
    long = find_starts(GRAPHS["Town01"], tags=None, min_path_m=None, adjacent_lane="either", min_adjacent_m=150, seed=1, limit=20)
    assert long["total_matching"] > 0
    assert all(max(item["left_lane_continues_m"], item["right_lane_continues_m"]) >= 150 for item in long["starts"])
    near = find_starts(GRAPHS["Town01"], tags=None, min_path_m=None, max_junction_ahead_m=60, seed=1, limit=20)
    assert near["total_matching"] > 0 and all(item["junction_ahead_m"] <= 60 for item in near["starts"])
    info = describe(GRAPHS["Town01"], 1, -2, 100).as_dict()
    assert info["left_lanes_same_direction"] == 1 and info["right_lanes_same_direction"] == 0 and "straight" in info["tags"]


def test_the_three_live_submissions_get_feedback_naming_the_real_lanes():
    # Seen live (Town04 road 22 lane -2: only a right-hand same-direction lane). Here: ego on lane -1, lane -2 on its right.
    on_left = spec([actor("moto1", MOTO, 1, -10, 40)], [action("moto1", 2, "speed", target_speed_kmh=40, acceleration_mps2=2)])
    [issue] = check(on_left, request(), [SNAPSHOT], GRAPHS).issues
    assert issue.code == "NO_SUCH_LANE" and "-1 (phải)" in issue.message and "không có làn nào khác" in issue.message
    no_change = spec([actor("moto1", MOTO, -1, -10, 40)], [action("moto1", 2, "speed", target_speed_kmh=40, acceleration_mps2=2)])
    assert "into_ego_lane" in issue_of(check(no_change, request(), [SNAPSHOT], GRAPHS), "NO_INCIDENT").message
    same_lane = spec([actor("moto1", MOTO, 0, -10, 40)], [action("moto1", 2, "lane_change", direction="left", duration_s=2)])
    [issue] = check(same_lane, request(), [SNAPSHOT], GRAPHS).issues
    assert issue.code == "NO_TARGET_LANE" and "-1 (phải)" in issue.message and "into_ego_lane" in issue.message


def test_missing_lane_far_ahead_suggests_a_real_nearby_position():
    data = snapshot().model_dump()
    data["catalog"]["waypoints"] = [point for point in data["catalog"]["waypoints"]
                                      if not (point["road_id"] == 2 and point["lane_id"] == -2)]
    limited = type(SNAPSHOT).model_validate(data)
    graph = {"Town01": LaneGraph(limited.catalog)}
    far = spec([actor("moto1", MOTO, -1, 100, 40)],
               [action("moto1", 2, "lane_change", direction="into_ego_lane", duration_s=2)], start_s=250)
    result = check(far, request(selected_snapshots=[limited]), [limited], graph)
    [issue] = result.issues
    assert issue.code == "NO_SUCH_LANE" and "ds_m=40" in issue.message


def test_into_ego_lane_finds_the_side_and_behind_needs_to_be_ahead_first():
    behind = spec([actor("moto1", MOTO, -1, -10, 40)], [action("moto1", 2, "lane_change", direction="into_ego_lane", duration_s=2)])
    assert "PHÍA SAU" in issue_of(check(behind, request(), [SNAPSHOT], GRAPHS), "INCIDENT_TOO_MILD").message
    plan = check(spec([actor("moto1", MOTO, -1, 16, 30)],
                      [action("moto1", 1, "lane_change", direction="into_ego_lane", duration_s=2.0),
                       action("moto1", 3, "speed", target_speed_kmh=25, acceleration_mps2=3)]), request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan) and plan.actions[0].resolved_direction == "left"
    root = ET.fromstring(render_xosc(plan, "Town01")[0].split("\n", 1)[1])
    assert root.find(".//RelativeTargetLane").get("value") == "1"


def test_the_speed_hint_is_actionable():
    # Seen live: 104.6 km/h ego, motorcycle 10 m ahead at 110 km/h merging at 2 s: it pulls away, no incident.
    import re

    fast = spec([actor("moto1", MOTO, -1, 10, 110)], [action("moto1", 2, "lane_change", direction="into_ego_lane", duration_s=1.5)],
                ego_kmh=104.6, duration=10)
    fast_plan = request(plan(ego_speed_kmh=104.6))
    [issue] = check(fast, fast_plan, [SNAPSHOT], GRAPHS).issues
    assert issue.code == "INCIDENT_TOO_MILD" and "không chậm hơn ego" in issue.message
    at, target, decel = re.search(r"at_time_s=([\d.]+), target_speed_kmh=(\d+),\s+acceleration_mps2=([\d.]+)",
                                  issue.message).groups()
    # Doing what the hint says gives a valid scenario.
    fixed = fast.model_copy(update={"actions": [*fast.actions, ScenarioSpec.model_validate(
        {**fast.model_dump(), "actions": [action("moto1", float(at), "speed", target_speed_kmh=float(target),
                                                 acceleration_mps2=float(decel))]}
    ).actions[0]]})
    assert isinstance(check(fixed, fast_plan, [SNAPSHOT], GRAPHS), ScenarioPlan)


def test_the_overtake_hint_gives_numbers():
    slow_behind = spec([actor("moto1", MOTO, -1, -10, 80)], [action("moto1", 2, "lane_change", direction="into_ego_lane", duration_s=1.5)],
                       ego_kmh=104.6, duration=10)
    issue = issue_of(check(slow_behind, request(plan(ego_speed_kmh=104.6)), [SNAPSHOT], GRAPHS), "INCIDENT_TOO_MILD")
    # For a cut-in the simulation finds numbers that pass rather than a formula.
    assert "PHÍA SAU" in issue.message and "đã thử bằng mô phỏng: đạt" in issue.message and issue.fix is not None



def test_the_live_rear_end_is_not_a_cut_in():
    # Seen live (Town01, single lane): motorcycle 10 m behind in the ego's lane, faster: it hits the ego from behind.
    rear = spec([actor("moto1", MOTO, 0, -10, 35)], [action("moto1", 5, "speed", target_speed_kmh=20, acceleration_mps2=2)],
                ego_kmh=30, duration=20)
    found = codes(check(rear, request(plan(ego_speed_kmh=30)), [SNAPSHOT], GRAPHS))
    assert {"PLAN_BEHAVIOUR_MISMATCH", "REAR_INCIDENT"} <= found


FOUR_WAY = plan(road="intersection_4way_approach")


def at_junction(start_s: float) -> ScenarioSpec:
    base = cut_in()
    return base.model_copy(update={"ego": base.ego.model_copy(update={"start": StartLane(road_id=10, lane_id=-1, s=start_s)})})


def test_a_junction_prompt_needs_the_incident_at_the_junction():
    # Junction 50 is 150 m after road 10 starts; the cut-in's incident happens about 32 m after the ego's start.
    four_way = request(FOUR_WAY)
    assert isinstance(check(at_junction(100), four_way, [SNAPSHOT], GRAPHS), ScenarioPlan)
    far = check(at_junction(0), four_way, [SNAPSHOT], GRAPHS)
    assert codes(far) == {"INCIDENT_NOT_AT_JUNCTION"} and "sự cố phải xảy ra trong khoảng 112" in far.issues[0].message
    assert "PLAN_ROAD_MISMATCH" in codes(check(cut_in(), four_way, [SNAPSHOT], GRAPHS))  # road 1: no junction


def test_four_way_approach_tag_and_map_capabilities():
    from app.scenario.explore import capabilities

    info = describe(GRAPHS["Town01"], 10, -1, 60).as_dict()
    assert "intersection_4way_approach" in info["tags"] and info["junction_ahead_four_way"] is True
    assert capabilities(GRAPHS["Town01"]) == {"multi_lane": True, "junction": True, "four_way": True,
                                              "multi_lane_before_junction": True, "multi_lane_before_four_way": True}
    from app.scenario.coverage import Family, families

    lone = snapshot(single_lane=True)
    single = LaneGraph(lone.catalog)
    assert capabilities(single)["multi_lane"] is False and capabilities(single)["four_way"] is True
    # Seen live on Town04: four-ways exist and so do multi-lane roads, but never at the same place.
    four_way = {"road": "intersection_4way_approach", "side": None}
    name = lone.ref.map_name
    assert families(["cut_in", "sudden_brake"], ["car"], [lone], {name: single}, {}, **four_way) == [
        Family(name, "sudden_brake", "car")]
    assert len(families(["cut_in", "sudden_brake"], ["car"], [SNAPSHOT], GRAPHS, {}, **four_way)) == 2



def test_dust_at_night_takes_the_preset_weather_and_the_asked_light():
    # Seen live: "trời bụi mù vào ban đêm"; CARLA's only dust preset (DustStorm) is daytime.
    snap = snapshot("Town01", 1, presets=["DustStorm", "ClearNight"])
    graphs = {"Town01": LaneGraph(snap.catalog)}
    night = request(plan(weather_preset="DustStorm", lighting="night"), selected_snapshots=[snap])
    result = check(cut_in(), night, [snap], graphs)
    assert isinstance(result, ScenarioPlan)
    assert result.environment.time_of_day_hour == 22 and result.environment.weather_preset is None
    assert result.environment.base_preset == "DustStorm" and "dust" in result.environment.weather_conditions
    root = ET.fromstring(render_xosc(result, "Town01")[0].split("\n", 1)[1])
    assert root.find(".//TimeOfDay").get("dateTime").endswith("T22:00:00") and root.find(".//Fog").get("visualRange") == "80"



def test_a_cut_in_must_merge_close_in_front():
    # Seen live: the motorcycle merged 31 m ahead of the ego: it looked early and far.
    import re

    far = cut_in(ds=35, moto_kmh=50)
    found = check(far, request(), [SNAPSHOT], GRAPHS)
    assert codes(found) == {"CUT_IN_TOO_FAR"} and "tối đa 14 m" in found.issues[0].message
    ds, at = re.search(r"ds_m=(-?[\d.]+) và lane_change at_time_s=([\d.]+)", found.issues[0].message).groups()
    fixed = far.model_copy(update={"actors": [far.actors[0].model_copy(update={"ds_m": float(ds)})],
                                   "actions": [far.actions[0].model_copy(update={"at_time_s": float(at)}), *far.actions[1:]]})
    plan = check(fixed, request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan) and 0 < plan.metrics["t_avail_s"] < 1.75


def test_tuning_slows_a_motorcycle_that_cannot_merge_close_at_its_original_speed():
    from app.scenario.check import tune

    too_fast = spec([actor("moto1", MOTO, -1, 10, 80)],
                    [action("moto1", 1, "lane_change", direction="into_ego_lane", duration_s=2)], ego_kmh=50)
    plan = tune(too_fast, request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan), plan
    assert plan.actors[0].speed_kmh < plan.ego.speed_kmh
    assert any(note.startswith("CUT_IN_TOO_FAR") and "chạy" in note for note in plan.tuning)
    maintaining_speed = too_fast.model_copy(update={"actions": [*too_fast.actions,
        ActionSpec.model_validate(action("moto1", 4, "speed", target_speed_kmh=80, acceleration_mps2=0.5))]})
    plan = tune(maintaining_speed, request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan), plan
    assert plan.actions[1].target_speed_kmh == plan.actors[0].speed_kmh


def test_tuning_speeds_up_a_motorcycle_that_would_merge_behind_the_ego():
    from app.scenario.check import tune

    slow = spec([actor("moto1", MOTO, -1, 10, 30)],
                [action("moto1", 2, "lane_change", direction="into_ego_lane", duration_s=2),
                 action("moto1", 4, "speed", target_speed_kmh=30, acceleration_mps2=3)],
                ego_kmh=50, duration=10)
    prompt = request()
    assert codes(check(slow, prompt, [SNAPSHOT], GRAPHS)) == {"INCIDENT_TOO_MILD", "PLAN_BEHAVIOUR_MISMATCH"}
    plan = tune(slow, prompt, [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan), plan
    assert plan.actors[0].speed_kmh > 30
    assert any(note.startswith("INCIDENT_TOO_MILD") for note in plan.tuning)


def test_tuning_moves_the_start_so_the_incident_is_at_the_junction():
    # Variant #3 seen live: the incident happened past the junction window. Only the start was wrong.
    from app.scenario.check import tune

    plan = tune(at_junction(0), request(FOUR_WAY), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan)
    # Too early (32 m into a 150 m road): the ego starts further along.
    assert any(note.startswith("INCIDENT_NOT_AT_JUNCTION: ego xuất phát dời +") for note in plan.tuning)
    forward = tune(at_junction(145), request(FOUR_WAY), [SNAPSHOT], GRAPHS)
    assert codes(check(at_junction(145), request(FOUR_WAY), [SNAPSHOT], GRAPHS)) != set()
    assert isinstance(forward, ScenarioPlan) and any("ego xuất phát dời -" in note for note in forward.tuning)
    # A structural mistake is not tuned away.
    wrong = spec([actor("x", MOTO, -1, 10, 50)], [])  # never changes lanes: no incident
    result = tune(wrong, request(), [SNAPSHOT], GRAPHS)
    assert isinstance(result, ValidationResult) and "TUNING_TRIED" not in codes(result)


def test_junction_tuning_solves_every_number_when_moving_the_start_alone_cannot():
    # The right lane exists only in the last 20 m before the junction: moving the start back strands the
    # motorcycle on a missing lane. The solver changes several numbers at once and keeps it on a real lane.
    from app.scenario.check import tune

    data = snapshot().model_dump()
    data["catalog"]["waypoints"] = [point for point in data["catalog"]["waypoints"]
                                      if not (point["road_id"] == 10 and point["lane_id"] == -2 and point["s"] < 130)]
    limited = type(SNAPSHOT).model_validate(data)
    graph = {"Town01": LaneGraph(limited.catalog)}
    candidate = at_junction(145)
    prompt = request(FOUR_WAY, selected_snapshots=[limited])
    result = check(candidate, prompt, [limited], graph)
    [issue] = [item for item in result.issues if item.code == "INCIDENT_NOT_AT_JUNCTION"]
    assert issue.fix is None
    tuned = tune(candidate, prompt, [limited], graph)
    assert isinstance(tuned, ScenarioPlan), tuned
    assert any(note.startswith("SOLVER: ") for note in tuned.tuning)
    # Same structure: one motorcycle from the next lane merging, then a speed change; the passive ego collides.
    assert [(item.type, item.actor) for item in tuned.actions] == [("lane_change", "moto1"), ("speed", "moto1")]
    assert tuned.metrics["collision"] and check(candidate, prompt, [limited], graph).valid is False


def test_tuning_moves_a_cut_in_actor_out_of_the_ego_lane():
    from app.scenario.check import tune

    base = cut_in()
    same_lane = base.model_copy(update={
        "actors": [base.actors[0].model_copy(update={"lane_offset": 0})],
        "actions": [base.actions[0].model_copy(update={"direction": "into_ego_lane"}), *base.actions[1:]],
    })
    result = check(same_lane, request(), [SNAPSHOT], GRAPHS)
    assert codes(result) == {"ALREADY_IN_EGO_LANE"}
    plan = tune(same_lane, request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan), plan
    assert plan.actors[0].lane_id == -2
    assert any(note.startswith("ALREADY_IN_EGO_LANE") for note in plan.tuning)



def test_tuning_moves_an_actor_to_the_side_that_has_a_lane_and_backs_off_an_unavoidable_merge():
    # Seen live (#2, #10): both actors put on the left, where only a right-hand lane exists.
    from app.scenario.check import tune

    left = spec([actor("moto1", MOTO, 1, 16, 30), actor("car1", "vehicle.audi.a2", 1, 40, 50)],
                [action("moto1", 1, "lane_change", direction="into_ego_lane", duration_s=2.0),
                 action("moto1", 3, "speed", target_speed_kmh=25, acceleration_mps2=3)])
    plan = tune(left, request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan), plan
    assert {actor.lane_id for actor in plan.actors} == {-2}
    assert sum(note.startswith("NO_SUCH_LANE") for note in plan.tuning) == 2
    # Seen live (#1): the merge leaves no time to react; a nearby start/time that passes is found.
    plan = tune(no_room(), request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan) and any(note.startswith("SOLVER: ") for note in plan.tuning)
    assert plan.metrics["t_avail_s"] > 0


CAR = "vehicle.audi.a2"


@pytest.mark.parametrize(("name", "case", "built"), [
    ("stopped", plan("stopped_vehicle", "car"), spec([actor("parked", CAR, 0, 45, 0)], [])),
    ("slow", plan("slow_vehicle", "truck"), spec([actor("truck1", TRUCK, 0, 35, 15)], [])),
    ("reveal", plan("cut_out_reveal", "car", supporting_actor_kinds=["car"]),
     spec([actor("parked", CAR, 0, 70, 0), actor("lead", "vehicle.tesla.model3", 0, 20, 50)],
          [action("lead", 1, "lane_change", direction="right", duration_s=2.0)], critical="parked", duration=8)),
    ("occluded", plan("occluded_cut_in", supporting_actor_kinds=["truck"]),
     spec([actor("moto1", MOTO, -1, 16, 50), actor("truck1", TRUCK, -1, 6, 50)],
          [action("moto1", 1, "lane_change", direction="into_ego_lane", duration_s=2.0),
           action("moto1", 3, "speed", target_speed_kmh=30, acceleration_mps2=3)], critical="moto1")),
    ("brake_after_cut_in", plan("cut_in_brake"),
     spec([actor("moto1", MOTO, -1, 12, 50)],
          [action("moto1", 1, "lane_change", direction="into_ego_lane", duration_s=2.0),
           action("moto1", 3, "brake_to_stop", acceleration_mps2=6)])),
])
def test_every_behaviour_can_be_built_with_the_same_actions(name, case, built):
    from app.scenario.check import tune

    result = tune(built, request(case), [SNAPSHOT], GRAPHS)
    assert isinstance(result, ScenarioPlan), (name, result)
    assert result.metrics["min_ttc_s"] is not None and result.metrics["min_ttc_s"] <= 3


def test_each_behaviour_is_held_to_its_own_shape():
    # Braking asked, but the lead only cruises: the behaviour is not met.
    cruising = spec([actor("lead", CAR, 0, 30, 50)], [])
    found = check(cruising, request(plan("sudden_brake", "car")), [SNAPSHOT], GRAPHS)
    assert "brake_to_stop" in issue_of(found, "PLAN_BEHAVIOUR_MISMATCH").message
    # A stopped vehicle in the next lane is not in the ego's lane.
    beside = spec([actor("parked", CAR, -1, 45, 0)], [])
    assert "lane_offset 0" in issue_of(check(beside, request(plan("stopped_vehicle", "car")), [SNAPSHOT], GRAPHS),
                                       "PLAN_BEHAVIOUR_MISMATCH").message
    # Weaving needs more than one lane change; occlusion needs the large vehicle.
    assert "2 lane_change" in issue_of(check(cut_in(), request(plan("weaving")), [SNAPSHOT], GRAPHS),
                                       "PLAN_BEHAVIOUR_MISMATCH").message
    assert "xe lớn" in issue_of(check(cut_in(), request(plan("occluded_cut_in", supporting_actor_kinds=[])), [SNAPSHOT],
                                      GRAPHS), "PLAN_BEHAVIOUR_MISMATCH").message


def test_a_lead_braking_too_far_ahead_is_moved_closer_by_simulation():
    from app.scenario.check import tune

    far = spec([actor("lead", CAR, 0, 120, 50)], [action("lead", 2, "brake_to_stop", acceleration_mps2=6)], duration=8)
    assert "INCIDENT_TOO_MILD" in codes(check(far, request(plan("sudden_brake", "car")), [SNAPSHOT], GRAPHS))
    result = tune(far, request(plan("sudden_brake", "car")), [SNAPSHOT], GRAPHS)
    assert isinstance(result, ScenarioPlan), result
    assert result.actors[0].lane_id == -1 and any(note.startswith("INCIDENT_TOO_MILD") for note in result.tuning)


def test_a_braking_harder_than_the_kind_can_is_tuned_to_its_limit():
    from app.scenario.check import tune

    bike = spec([actor("bicycle1", "vehicle.bh.crossbike", 0, 30, 20)],
                [action("bicycle1", 1, "brake_to_stop", acceleration_mps2=8)], ego_kmh=35)
    case = request(plan("sudden_brake", "bicycle", ego_speed_kmh=35))
    assert "ACCELERATION_LIMIT" in codes(check(bike, case, [SNAPSHOT], GRAPHS))
    result = tune(bike, case, [SNAPSHOT], GRAPHS)
    assert isinstance(result, ScenarioPlan), result
    assert result.actions[0].acceleration_mps2 == 4 and result.tuning[0].startswith("ACCELERATION_LIMIT")


def test_storyboard_names_are_unique():
    root = ET.fromstring(render_xosc(check(cut_in(), request(), [SNAPSHOT], GRAPHS), "Town01")[0].split("\n", 1)[1])
    names = [item.get("name") for tag in ("Maneuver", "Event", "ManeuverGroup", "Act") for item in root.iter(tag)]
    assert len(names) == len(set(names))


def _short_approach() -> tuple:
    """Road 10 only from s=110: 40 m of road before junction 50, nothing behind to move the ego back to."""
    data = snapshot().model_dump()
    data["catalog"]["waypoints"] = [point for point in data["catalog"]["waypoints"]
                                    if not (point["road_id"] == 10 and point["s"] < 110)]
    limited = type(SNAPSHOT).model_validate(data)
    return limited, {"Town01": LaneGraph(limited.catalog)}


def test_live_failures_at_a_junction_close_to_the_start_are_solved():
    # Town03 variants #1/#3: the junction 19-20 m ahead, the cut-in late, so the incident came 100+ m after the start;
    # variant #2: the junction 4 m ahead and the motorcycle merging behind the ego. Moving the start back alone was
    # impossible there ("Vị trí này không thể tự dời").
    from app.scenario.check import tune

    limited, graph = _short_approach()
    prompt = request(FOUR_WAY, selected_snapshots=[limited])
    def on_road_10(scenario: ScenarioSpec, s: float) -> ScenarioSpec:
        return scenario.model_copy(update={"ego": scenario.ego.model_copy(update={"start": StartLane(road_id=10, lane_id=-1, s=s)})})

    late = on_road_10(spec([actor("motorcycle1", MOTO, -1, 12, 50)],
                           [action("motorcycle1", 5, "lane_change", direction="into_ego_lane", duration_s=2),
                            action("motorcycle1", 7, "speed", target_speed_kmh=25, acceleration_mps2=3)],
                           duration=9), 130)
    behind = on_road_10(spec([actor("motorcycle1", MOTO, -1, 2, 35)],
                             [action("motorcycle1", 3, "lane_change", direction="into_ego_lane", duration_s=2),
                              action("motorcycle1", 5, "speed", target_speed_kmh=20, acceleration_mps2=3)],
                             duration=8), 146)
    for live, seen in ((late, "INCIDENT_NOT_AT_JUNCTION"), (behind, "PLAN_BEHAVIOUR_MISMATCH")):
        assert seen in codes(check(live, prompt, [limited], graph))
        tuned = tune(live, prompt, [limited], graph)
        assert isinstance(tuned, ScenarioPlan), tuned
        assert tuned.metrics["collision"] is True and tuned.actors[0].lane_id == -2
        assert [item.type for item in tuned.actions] == ["lane_change", "speed"]


def test_every_behaviour_has_a_default_structure_the_solver_completes():
    from app.scenario.compose import compose
    from app.scenario.plan import BEHAVIOURS
    from app.scenario.solve import collides_passively

    kinds = {"occluded_cut_in": ("motorcycle", ["truck"]), "cut_out_reveal": ("car", ["car"]),
             "pedestrian_crossing": ("pedestrian", []), "occluded_pedestrian": ("pedestrian", ["car"])}
    for behaviour in BEHAVIOURS:
        kind, supports = kinds.get(behaviour, ("motorcycle", []))
        for road in (None, "intersection_4way_approach"):
            prompt = request(plan(behaviour, kind, road=road, supporting_actor_kinds=supports), seed=3)
            found = next(compose(prompt, SNAPSHOT, GRAPHS["Town01"]), None)
            assert found is not None, (behaviour, road)
            checked = check(found[0], prompt, [SNAPSHOT], GRAPHS)
            assert isinstance(checked, ScenarioPlan) and collides_passively(checked), (behaviour, road)


def test_projection_on_the_grid_matches_a_full_scan():
    import math
    import random

    from app.catalog.models import LaneWaypoint
    from app.scenario.lanes import Path

    # A path that curls back near itself, and points near, far and exactly between its parts.
    points = [LaneWaypoint.model_validate({"x": 40 * math.cos(t / 20), "y": 25 * math.sin(t / 13), "z": 0, "yaw": 0,
                                           "road_id": 1, "section_id": 0, "lane_id": -1, "s": t, "lane_width": 3.5,
                                           "lane_type": "Driving", "is_junction": False})
              for t in range(0, 240, 2)]
    path, rng = Path(points), random.Random(5)
    for _ in range(2000):
        x, y = rng.uniform(-70, 70), rng.uniform(-50, 50)
        assert path.project(x, y) == path._nearest(x, y, range(len(points) - 1))


def stopped_ahead(gap_m: float, ego_kmh: float = 60) -> ScenarioSpec:
    """A parked car whose rear bumper is `gap_m` ahead of the ego's front bumper."""
    return spec([actor("parked", CAR, 0, gap_m + HALF_LENGTHS_M, 0)], [], ego_kmh=ego_kmh, duration=10)


HALF_LENGTHS_M = 4.65  # half of the ego's length plus half of the parked car's (catalog sizes)


def test_t_avail_matches_the_braking_distance_by_hand():
    from app.scenario.check import MAX_BRAKE_MPS2

    stopped = request(plan("stopped_vehicle", "car", ego_speed_kmh=60))
    result = check(stopped_ahead(40), stopped, [SNAPSHOT], GRAPHS)
    assert isinstance(result, ScenarioPlan), result
    v = 60 / 3.6
    expected = (40 - v * v / (2 * MAX_BRAKE_MPS2)) / v  # 1.45 s: drive on, then stop just short of it
    assert result.ego.length_m / 2 + result.actors[0].length_m / 2 == pytest.approx(HALF_LENGTHS_M)
    assert result.metrics["hazard_s"] == 0 and result.metrics["t_avail_s"] == pytest.approx(expected, abs=0.1)
    assert result.danger_level == "LOW" and "1.4" in result.danger_reason
    # 45 m at 60 km/h leaves 1.75 s: too easy; 10 m: not even braking at once avoids it.
    assert codes(check(stopped_ahead(48), stopped, [SNAPSHOT], GRAPHS)) == {"DIFFICULTY_MISMATCH"}
    assert codes(check(stopped_ahead(10), stopped, [SNAPSHOT], GRAPHS)) == {"INCIDENT_UNAVOIDABLE"}


def test_the_wanted_level_is_checked_and_the_blueprint_brakes_at_most_its_measured_force():
    from app.scenario.check import braking_mps2

    stopped = plan("stopped_vehicle", "car", ego_speed_kmh=60)
    assert isinstance(check(stopped_ahead(40), request(stopped, difficulty="LOW"), [SNAPSHOT], GRAPHS), ScenarioPlan)
    issue = issue_of(check(stopped_ahead(40), request(stopped, difficulty="HIGH"), [SNAPSHOT], GRAPHS), "DIFFICULTY_MISMATCH")
    assert "mức HIGH" in issue.message and "[0.80, 0.90]" in issue.message
    from app.catalog.models import Blueprint

    assert braking_mps2(Blueprint(id="a", max_brake_mps2=6.5)) == 6.5
    assert braking_mps2(Blueprint(id="b", max_brake_mps2=12)) == MAX_BRAKE_MPS2_CAP
    assert braking_mps2(Blueprint(id="c")) == braking_mps2(None) == MAX_BRAKE_MPS2_CAP


MAX_BRAKE_MPS2_CAP = 8.8


@pytest.mark.parametrize("level", ["LOW", "CRITICAL"])
def test_tuning_reaches_the_wanted_level(level):
    from app.scenario.check import tune

    plan_ = tune(cut_in(), request(difficulty=level), [SNAPSHOT], GRAPHS)
    assert isinstance(plan_, ScenarioPlan), plan_
    assert plan_.danger_level == level and plan_.metrics["collision"]


def test_the_catalog_answers_the_opendrive_speed_limit_at_a_point():
    catalog = type(SNAPSHOT.catalog).model_validate({**SNAPSHOT.catalog.model_dump(), "road_speeds": [
        {"road_id": 1, "from_s": 0.0, "max_kmh": 50.0}, {"road_id": 1, "from_s": 100.0, "max_kmh": 30.0},
        {"road_id": 2, "from_s": 0.0, "max_kmh": 90.0}]})
    assert catalog.speed_limit_kmh(1, 20) == 50 and catalog.speed_limit_kmh(1, 100) == 30 and catalog.speed_limit_kmh(1, 250) == 30
    assert catalog.speed_limit_kmh(2, 5) == 90 and catalog.speed_limit_kmh(3, 5) is None


def test_the_gap_and_actor_speed_the_description_states_are_held_at_the_hazard_moment():
    measured = check(cut_in(), request(), [SNAPSHOT], GRAPHS)
    assert isinstance(measured, ScenarioPlan)
    gap, speed = measured.metrics["hazard_gap_m"], measured.metrics["hazard_critical_kmh"]
    # T0 of a cut-in: the motorcycle has moved 0.375 m of the 3.5 m lane change (2 s, from 1 s); its speed is measured
    # along the ego's way, a little below 30 km/h while it moves sideways.
    assert measured.metrics["hazard_s"] == pytest.approx(1 + 2.0 * 0.375 / 3.5, abs=0.01) and speed == pytest.approx(30, abs=1)
    held = check(cut_in(), request(plan(hazard_gap_m=gap + 0.5, critical_speed_kmh=31)), [SNAPSHOT], GRAPHS)
    assert isinstance(held, ScenarioPlan), held
    off = check(cut_in(), request(plan(hazard_gap_m=gap + 5, critical_speed_kmh=40)), [SNAPSHOT], GRAPHS)
    assert isinstance(off, ValidationResult)
    assert {issue.code for issue in off.issues} == {"PLAN_GAP_MISMATCH", "PLAN_ACTOR_SPEED_MISMATCH"}
    assert f"{gap:.1f} m" in next(issue.message for issue in off.issues if issue.code == "PLAN_GAP_MISMATCH")


def test_a_corner_case_needs_a_solid_collision_that_survives_small_differences():
    from app.scenario.check import _place, passive_collision_problems
    from app.scenario.simulate import simulate

    def problems(scenario: ScenarioSpec) -> list[str]:
        ego, actors = _place(scenario, request(), SNAPSHOT, GRAPHS["Town01"])
        outcome = simulate(ego, actors, scenario.actions, scenario.duration_s, GRAPHS["Town01"])
        return passive_collision_problems(scenario, request(), SNAPSHOT, GRAPHS["Town01"], 1.2, outcome)

    assert problems(cut_in()) == []
    # The motorcycle stays in its lane: the non-reacting ego never hits it, whatever CARLA's small differences.
    stays = cut_in().model_copy(update={"actions": [cut_in().actions[1]]})
    found = problems(stays)
    assert len(found) == 5 and all("không va chạm" in item for item in found)


def _trace(ego_kmh: float, moto_kmh: float, gap_m: float, t0: float) -> dict:
    """trace.v1 of a straight run along +x: the recorder starts 0.3 s before ScenarioRunner sets the speeds."""
    frames = [{"t": 0.0, "a": [[1, 0.0, 0.0, 0.0, 0.0], [2, 10.0, 3.5, 0.0, 0.0]]}]
    for step in range(1, 60):
        t = 0.3 + (step - 1) * 0.1
        ego_x = ego_kmh / 3.6 * (t - 0.3)
        moto_x = ego_x + gap_m + (4.5 + 2.2) / 2 + (moto_kmh - ego_kmh) / 3.6 * (t - 0.3 - t0)
        frames.append({"t": round(t, 2), "a": [[1, ego_x, 0.0, 0.0, ego_kmh / 3.6], [2, moto_x, 3.5, 0.0, moto_kmh / 3.6]]})
    return {"schema": "trace.v1", "actors": {"1": {"role": "hero", "length": 4.5}, "2": {"role": "moto1", "length": 2.2}},
            "frames": frames, "events": []}


def test_a_carla_run_counts_only_when_it_plays_the_plan_up_to_the_hazard():
    from app.scenario.run_check import deviations

    measured = check(cut_in(), request(), [SNAPSHOT], GRAPHS)
    assert isinstance(measured, ScenarioPlan)
    gap = measured.metrics["hazard_gap_m"]
    t0 = measured.metrics["hazard_s"] + measured.lead_in_s
    assert deviations(measured, _trace(50, 30, gap, t0)) == []
    slow_ego = deviations(measured, _trace(46, 30, gap, t0))
    assert len(slow_ego) == 1 and "ego chạy trung bình 46.0 km/h" in slow_ego[0]
    assert deviations(measured, _trace(40, 30, gap, t0)) == ["ego không đạt 90% tốc độ kế hoạch (50 km/h) lúc nào"]
    # Mid lane change the motorcycle heads 30° off the ego's way: only its speed along that way is compared.
    turning = _trace(50, 30, gap, t0)
    for frame in turning["frames"][1:]:
        moto = frame["a"][1]
        moto[3], moto[4] = 30.0, moto[4] / math.cos(math.radians(30))
    assert deviations(measured, turning) == []
    far = deviations(measured, _trace(50, 30, gap + 3, t0))
    assert len(far) == 1 and "cách đầu ego" in far[0]
    assert deviations(measured, {"actors": {}, "frames": []}) is None  # nothing to compare with


def test_a_recorder_that_starts_late_does_not_move_the_hazard_moment():
    # Seen on CARLA (100 Hz sync): the first sample already had the ego at speed 1.0-4.3 m past its spawn; T0 counted
    # from that sample came late and the ego, faster than the motorcycle, looked 1-2 m too close to it.
    from app.catalog.models import Pose
    from app.scenario.run_check import deviations

    measured = check(cut_in(), request(), [SNAPSHOT], GRAPHS)
    assert isinstance(measured, ScenarioPlan)
    measured = measured.model_copy(update={"start_poses": {**measured.start_poses,
                                                            measured.ego.id: Pose(x=0.0, y=0.0, z=0.0, yaw=0.0)}})
    gap = measured.metrics["hazard_gap_m"]
    t0 = measured.metrics["hazard_s"] + measured.lead_in_s
    late = _trace(50, 30, gap, t0)
    late["frames"] = [frame for frame in late["frames"] if frame["t"] >= 0.6]  # 4.2 m driven before the first sample
    assert deviations(measured, late) == []


def test_the_carla_gap_at_the_hazard_follows_the_bend_the_ego_drives():
    from types import SimpleNamespace

    from app.scenario.run_check import deviations

    def pose(s: float) -> tuple[float, float, float]:
        """A lane 20 m straight along +x, then a right-hand quarter circle of 10 m radius (as seen on Town04)."""
        if s <= 20:
            return s, 0.0, 0.0
        angle = (s - 20) / 10
        if angle >= math.pi / 2:
            return 30.0, -10 - (s - 20 - 5 * math.pi), -90.0
        return 20 + 10 * math.sin(angle), -10 + 10 * math.cos(angle), -math.degrees(angle)

    # Both at 50 km/h, the car's rear 14 m along the lane ahead of the ego's front: straight ahead it is only ~10 m.
    frames = []
    for step in range(60):
        t, ego_s = step * 0.1, 50 / 3.6 * step * 0.1
        rows = [[1, *pose(ego_s), 50 / 3.6], [2, *pose(ego_s + 14 + (4.5 + 4.5) / 2), 50 / 3.6]]
        frames.append({"t": round(t, 2), "a": [[key, x, y, yaw, speed] for key, x, y, yaw, speed in rows]})
    trace = {"actors": {"1": {"role": "hero", "length": 4.5}, "2": {"role": "car1", "length": 4.5}}, "frames": frames}
    plan = SimpleNamespace(critical_actor="car1", ego=SimpleNamespace(id="hero", speed_kmh=50.0), lead_in_s=1.0, actors=[],
                           start_poses={}, metrics={"hazard_s": 0.0, "hazard_gap_m": 14.0, "hazard_critical_kmh": 50.0})
    assert deviations(plan, trace) == []


def test_a_run_with_an_ads_starts_from_standstill_far_enough_back_to_meet_the_prompt_at_the_gate():
    """The ADS starts standing, a run-up (1.5 m/s² up to 50 km/h, then 4 s steady) back from where the ego is at the
    sync moment (the plan's first action, before T0 here); the motorcycle keeps pace: 30/50 of that run-up back from
    its own place then."""
    import json

    from app.scenario.ads import run_up_m

    plan = check(cut_in(), request(), [SNAPSHOT], GRAPHS)
    assert isinstance(plan, ScenarioPlan), plan
    ads, run_up = plan.ads_start, run_up_m(50 / 3.6)
    assert run_up == pytest.approx((50 / 3.6) ** 2 / 3 + 50 / 3.6 * 4)
    first = min(action.at_time_s for action in plan.actions)
    assert first < plan.metrics["hazard_s"] and ads.gate_time_s == pytest.approx(first + plan.lead_in_s)
    # Lane -1 runs along +x at y = 1.75 from the ego's start at s = 20.
    assert (ads.gate.x, ads.gate.y) == pytest.approx((20 + 50 / 3.6 * first, 1.75), abs=0.01)
    assert ads.ego.x == pytest.approx(ads.gate.x - run_up, abs=0.01) and ads.speed_mps == pytest.approx(50 / 3.6, abs=0.001)
    assert ads.tolerance_mps == pytest.approx(2 / 3.6, abs=0.001)
    assert ads.route[0][:2] == pytest.approx([ads.ego.x, ads.ego.y]) and ads.route[-1][0] > ads.gate.x
    moto = ads.actors["moto1"]
    assert moto.ratio == pytest.approx(0.6) and moto.gate.x == pytest.approx(36 + 30 / 3.6 * first, abs=0.01)
    assert moto.start.x == pytest.approx(moto.gate.x - 0.6 * run_up, abs=0.01)
    # The XOSC carries it for the Bridge, and the gate clock it rewrites the storyboard to.
    xml, _ = render_xosc(plan, "Town01")
    parameters = {item.get("name"): item.get("value") for item in ET.fromstring(xml.split("\n", 1)[1]).iter("ParameterDeclaration")}
    assert json.loads(parameters["sf_ads"]) == ads.model_dump(mode="json")
    assert float(parameters["sf_t0_elapsed"]) == -1e6
