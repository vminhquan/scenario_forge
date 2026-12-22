from __future__ import annotations

import asyncio
import base64
import gzip
import hashlib
import json
import sys
import textwrap
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scenario_forge_bridge import runner
from scenario_forge_bridge.carla_probe import CarlaProbe
from scenario_forge_bridge.config import BridgeConfig

XOSC = """<?xml version="1.0" encoding="utf-8"?>
<OpenSCENARIO><FileHeader revMajor="1" revMinor="0"/><RoadNetwork><LogicFile filepath="Town10HD_Opt"/></RoadNetwork>
<Storyboard><Story name="S"><Act name="A"><ManeuverGroup maximumExecutionCount="1" name="MG"><Actors selectTriggeringEntities="false"/></ManeuverGroup>
<StartTrigger><ConditionGroup><Condition name="ActStart" delay="0" conditionEdge="rising">
<ByValueCondition><SimulationTimeCondition value="0" rule="greaterThan"/></ByValueCondition></Condition></ConditionGroup></StartTrigger></Act></Story>
<StopTrigger><ConditionGroup>
<Condition name="EndSim" delay="0" conditionEdge="rising">
<ByValueCondition><SimulationTimeCondition value="20.0" rule="greaterThan"/></ByValueCondition></Condition>
</ConditionGroup></StopTrigger></Storyboard></OpenSCENARIO>
"""

# Stand-in for scenario_runner.py v0.9.16: same CLI, writes the same --json report shape.
FAKE_SCENARIO_RUNNER = textwrap.dedent('''
    import argparse, json, os, pathlib, sys, time
    p = argparse.ArgumentParser()
    for name in ("--openscenario", "--host", "--port", "--trafficManagerPort", "--timeout", "--outputDir", "--frameRate"):
        p.add_argument(name)
    p.add_argument("--json", action="store_true")
    p.add_argument("--sync", action="store_true")
    a = p.parse_args()
    time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
    xosc = pathlib.Path(a.openscenario).read_text()
    collisions = int(os.environ.get("FAKE_COLLISIONS", "0"))
    criteria = []
    if "criteria_CollisionTest" in xosc:
        criteria.append({"name": "CollisionTest", "actor": "tesla.model3-34", "optional": False,
                         "expected": 0, "actual": collisions, "success": collisions == 0})
    criteria.append({"name": "Duration", "actor": "all", "optional": False, "expected": 100000, "actual": 15.024, "success": True})
    report = {"scenario": "ScenarioForge: t", "success": all(c["success"] for c in criteria), "criteria": criteria}
    report_name = "ScenarioForge: t.json" if sys.platform != "win32" else "ScenarioForge_t.json"
    pathlib.Path(a.outputDir, report_name).write_text(json.dumps(report))
    print("PYTHONPATH=" + os.environ.get("PYTHONPATH", ""))
    print(f"sync={a.sync} frameRate={a.frameRate}")
    if os.environ.get("FAKE_TRACE"):  # what the trace recorder leaves next to the report
        pathlib.Path(a.outputDir, "trace.json").write_text(os.environ["FAKE_TRACE"])
    if os.environ.get("FAKE_HANG_AFTER_ERROR"):
        print("Traceback (most recent call last):")
        print("ZeroDivisionError: float division by zero")
        print("No more scenarios .... Exiting", flush=True)
        time.sleep(120)
    sys.exit(120)  # what a real run returned when stdout could not be flushed: must not decide the verdict
''')


# The real probe, before the autouse fixture below replaces it.
REAL_PROBE_CARLA_RPC = runner.probe_carla_rpc


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SF_BRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setattr(runner, "probe_carla_rpc", lambda cfg: CarlaProbe(cfg.carla_host, cfg.carla_port, True))


@pytest.fixture()
def cfg(tmp_path) -> BridgeConfig:
    root = tmp_path / "scenario_runner"
    root.mkdir()
    (root / "scenario_runner.py").write_text(FAKE_SCENARIO_RUNNER)
    carla = tmp_path / "carla"
    (carla / "PythonAPI" / "carla" / "agents").mkdir(parents=True)
    return BridgeConfig(runner_python=sys.executable, runner_root=str(root), carla_root=str(carla), camera="off")


def case(**extra) -> dict:
    return {"test_case_id": 171, "case_key": "TC-000171", "revision": 2, "map_name": "Town10HD_Opt", "timeout_s": 30,
            "xosc_sha256": hashlib.sha256(XOSC.encode()).hexdigest(), "xosc": XOSC, **extra}


def test_prepare_xosc_adds_criteria_and_act_end_once() -> None:
    once = runner.prepare_xosc(XOSC)
    assert once.count('name="criteria_CollisionTest"') == 1
    assert 'parameterRef="" value="" rule="lessThan"' in once
    act = ET.fromstring(once).find("./Storyboard/Story/Act")
    assert [child.tag for child in act] == ["ManeuverGroup", "StartTrigger", "StopTrigger"]
    assert act.find("./StopTrigger//SimulationTimeCondition").get("value") == "20.0"
    twice = runner.prepare_xosc(once)
    assert twice.count('name="criteria_CollisionTest"') == 1 and twice.count('name="ActEndAfterTime"') == 1


def test_prepare_xosc_stops_existing_case_on_ego_collision_once() -> None:
    ego = ('<Entities><ScenarioObject name="hero"><Vehicle><Properties>'
           '<Property name="type" value="ego_vehicle"/></Properties></Vehicle></ScenarioObject></Entities>')
    source = XOSC.replace("<Storyboard>", ego + "<Storyboard>")
    prepared = runner.prepare_xosc(source)
    twice = runner.prepare_xosc(prepared)
    for xml in (prepared, twice):
        act = ET.fromstring(xml).find("./Storyboard/Story/Act")
        collisions = act.findall("./StopTrigger/ConditionGroup/Condition/ByEntityCondition")
        assert len(collisions) == 1
        assert collisions[0].find("./TriggeringEntities/EntityRef").get("entityRef") == "hero"
        assert collisions[0].find("./EntityCondition/CollisionCondition") is not None
        assert act.find("./StopTrigger/ConditionGroup/Condition/ByValueCondition/SimulationTimeCondition") is not None


def test_prepare_xosc_moves_init_routes_into_the_act() -> None:
    route = ('<Private entityRef="hero"><PrivateAction><TeleportAction/></PrivateAction><PrivateAction><RoutingAction><AssignRouteAction>'
             '<Route name="ego_route" closed="false"/></AssignRouteAction></RoutingAction></PrivateAction></Private>')
    xosc = XOSC.replace("<Storyboard>", f"<Storyboard><Init><Actions>{route}</Actions></Init>")
    root = ET.fromstring(runner.prepare_xosc(xosc))
    assert root.find("./Storyboard/Init//RoutingAction") is None
    assert root.find("./Storyboard/Init/Actions/Private/PrivateAction/TeleportAction") is not None
    act = root.find("./Storyboard/Story/Act")
    assert [child.get("name") or child.tag for child in act][:2] == ["MG_hero_route", "MG"]
    assert act.find("./ManeuverGroup/Maneuver/Event/Action/PrivateAction/RoutingAction/AssignRouteAction") is not None


def test_parse_result_reads_the_real_report_shape(tmp_path) -> None:
    (tmp_path / "r.json").write_text(json.dumps({
        "scenario": "ScenarioForge: sc_truck_sudden_brake", "success": False,
        "criteria": [{"name": "CollisionTest", "actor": "tesla.model3-34", "optional": False, "expected": 0, "actual": 2, "success": False},
                     {"name": "Duration", "actor": "all", "optional": False, "expected": 100000, "actual": 15.024313102476299, "success": True}],
    }))
    outcome = runner.parse_result(tmp_path, 120, 40000)
    assert outcome.verdict == "FAIL" and outcome.exit_code == 120 and outcome.duration_ms == 15024
    assert outcome.metrics["collision"] is True and outcome.metrics["collision_count"] == 2
    assert [item["name"] for item in outcome.metrics["criteria"]] == ["CollisionTest"]


def test_no_collision_passes_even_when_another_runner_criterion_fails(tmp_path) -> None:
    (tmp_path / "r.json").write_text(json.dumps({
        "scenario": "cut-in", "success": False,
        "criteria": [
            {"name": "CollisionTest", "actual": 0, "success": True},
            {"name": "KeepLaneTest", "actual": 1, "success": False},
            {"name": "Duration", "actual": 10, "success": True},
        ],
    }))
    outcome = runner.parse_result(tmp_path, 0, 12000)
    assert outcome.verdict == "PASS" and outcome.metrics["collision"] is False
    assert outcome.metrics["runner_success"] is False
    assert any(item["name"] == "KeepLaneTest" for item in outcome.metrics["criteria"])


def _judged(collision_count: int, scenario_s: float, events: list[dict], start_s: float | None = 3.0,
            ads: str = runner.NO_BRAIN) -> runner.Outcome:
    outcome = runner.Outcome("FAIL" if collision_count else "PASS", 0, int(scenario_s * 1000),
                             {"collision": collision_count > 0, "collision_count": collision_count,
                              "scenario_duration_s": scenario_s})
    trace = {"actors": {"1": {"role": "hero"}, "2": {"role": "moto1", "type_id": "vehicle.yamaha.yzf"},
                        "3": {"role": "car2", "type_id": "vehicle.audi.a2"}},
             "events": events}
    runner.judge(outcome, trace, "moto1", start_s, ads=ads)
    return outcome


def test_judge_fails_only_a_collision_with_the_critical_actor() -> None:
    hit = {"t": 4.0, "type": "collision", "actor": 1, "x": 0, "y": 0}
    failed = _judged(1, 4.0, [{**hit, "other": 2}])
    assert failed.verdict == "FAIL" and failed.metrics["collision_with"] == "moto1"
    other_car = _judged(1, 4.0, [{**hit, "other": 3}, {**hit, "t": 4.5, "other": 2}])
    assert other_car.verdict == "INVALID" and other_car.metrics["collision_with"] == "car2"
    # A guard rail is no vehicle the trace knows: only the sensor's type_id names it.
    rail = _judged(1, 4.0, [{**hit, "other": 99, "other_type": "static.prop.guardrail"}])
    assert rail.verdict == "INVALID" and rail.metrics["collision_with"] == "static.prop.guardrail"
    assert "moto1" in rail.metrics["invalid_reason"]
    # Hitting moto1 before its incident starts tests nothing about the incident.
    early = _judged(1, 2.5, [{**hit, "t": 2.5, "other": 2}])
    assert early.verdict == "INVALID" and "trước khi moto1" in early.metrics["invalid_reason"]


def test_judge_passes_a_run_the_incident_happened_in() -> None:
    assert _judged(0, 10.0, []).verdict == "PASS"
    # Ended (the ego stood still) before moto1 started its cut-in: the case tested nothing.
    early = _judged(0, 2.0, [])
    assert early.verdict == "INVALID" and "trước khi moto1" in early.metrics["invalid_reason"]
    # A collision ScenarioRunner counted but the trace missed keeps the CollisionTest verdict.
    assert _judged(1, 4.0, []).verdict == "FAIL"


def test_judge_ignores_road_mesh_and_micro_impulse_and_distinguishes_ads_runs() -> None:
    assert runner.TRACE_HZ == 100
    hit = {"t": 4.4, "type": "collision", "actor": 1, "x": 0, "y": 0}
    road = {"t": 0.0, "type": "collision", "actor": 1, "other": 0, "other_type": "static.road", "x": 0, "y": 0}
    jitter = {**hit, "t": 1.0, "other": 99, "other_type": "static.prop.guardrail", "impulse": 1.2}
    # Seen live on Town04: suspension touches static.road at spawn, then ego hits critical actor at 4.4 s.
    after_road = _judged(1, 4.4, [road, jitter, {**hit, "other": 999, "other_role": "moto1", "impulse": 450.0}])
    assert after_road.verdict == "FAIL" and after_road.metrics["collision_with"] == "moto1"
    # Only road/micro-jitter touches: treated as non-collision PASS.
    clean = _judged(1, 10.0, [road, jitter])
    assert clean.verdict == "PASS" and clean.metrics["collision"] is False
    # ADS run: swerving into a guardrail AFTER incident_start_s is FAIL; hitting it BEFORE incident_start_s is INVALID.
    ads_after = _judged(1, 4.5, [{**hit, "t": 3.5, "other": 99, "other_type": "static.prop.guardrail", "impulse": 800.0}],
                        start_s=2.0, ads="simple")
    assert ads_after.verdict == "FAIL" and ads_after.metrics["collision_with"] == "static.prop.guardrail"
    ads_before = _judged(1, 1.5, [{**hit, "t": 1.2, "other": 99, "other_type": "static.prop.guardrail", "impulse": 800.0}],
                         start_s=2.0, ads="simple")
    assert ads_before.verdict == "INVALID" and "trước khi moto1" in ads_before.metrics["invalid_reason"]


def test_prepare_xosc_shortens_description_and_guards_standstill() -> None:
    long_desc = "Scenario Forge: " + "Xe máy tạt đầu · nhiều mây, đường ướt · ban đêm · Rất khó " * 3
    source = (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<OpenSCENARIO><FileHeader revMajor="1" revMinor="0" description="{long_desc}"/>'
        '<ParameterDeclarations><ParameterDeclaration name="critical_actor" parameterType="string" value="moto1"/>'
        '<ParameterDeclaration name="incident_start_s" parameterType="double" value="2.5"/></ParameterDeclarations>'
        '<RoadNetwork><LogicFile filepath="Town04"/></RoadNetwork>'
        '<Entities><ScenarioObject name="hero"><Vehicle name="vehicle.audi.a2" vehicleCategory="car">'
        '<Properties><Property name="type" value="ego_vehicle"/></Properties></Vehicle></ScenarioObject></Entities>'
        '<Storyboard><Init><Actions/></Init><Story name="S"><Act name="A">'
        '<ManeuverGroup maximumExecutionCount="1" name="MG"><Actors selectTriggeringEntities="false"/></ManeuverGroup>'
        '<StartTrigger><ConditionGroup><Condition name="S0" delay="0" conditionEdge="rising">'
        '<ByValueCondition><SimulationTimeCondition value="0" rule="greaterThan"/></ByValueCondition>'
        '</Condition></ConditionGroup></StartTrigger>'
        '<StopTrigger><ConditionGroup><Condition name="EndAct" delay="0" conditionEdge="rising">'
        '<ByValueCondition><SimulationTimeCondition value="12" rule="greaterThan"/></ByValueCondition>'
        '</Condition></ConditionGroup><ConditionGroup><Condition name="EndActOnStandStill" delay="0" conditionEdge="rising">'
        '<ByEntityCondition><TriggeringEntities triggeringEntitiesRule="any"><EntityRef entityRef="hero"/></TriggeringEntities>'
        '<EntityCondition><StandStillCondition duration="2"/></EntityCondition></ByEntityCondition>'
        '</Condition></ConditionGroup></StopTrigger></Act></Story><StopTrigger/></Storyboard></OpenSCENARIO>'
    )
    no_brain = ET.fromstring(runner.prepare_xosc(source, ads=runner.NO_BRAIN))
    assert no_brain.find("FileHeader").get("description") == "ScenarioForge"
    assert no_brain.find(".//StandStillCondition") is None
    with_ads = ET.fromstring(runner.prepare_xosc(source, ads="simple"))
    still_groups = [g for g in with_ads.findall("./Storyboard/Story/Act/StopTrigger/ConditionGroup")
                    if g.find(".//StandStillCondition") is not None]
    assert len(still_groups) == 1
    assert still_groups[0].find(".//SimulationTimeCondition").get("value") == "2.5"


def test_incident_facts_come_from_the_xosc_parameters() -> None:
    xosc = ('<OpenSCENARIO><FileHeader/><ParameterDeclarations>'
            '<ParameterDeclaration name="critical_actor" parameterType="string" value="moto1"/>'
            '<ParameterDeclaration name="incident_start_s" parameterType="double" value="3.5"/>'
            '</ParameterDeclarations></OpenSCENARIO>')
    assert runner.incident_facts(xosc) == ("moto1", 3.5)
    assert runner.incident_facts("<OpenSCENARIO><FileHeader/></OpenSCENARIO>") == (None, None)
    assert runner.incident_facts("not xml") == (None, None)


def test_report_without_collision_measurement_is_an_error(tmp_path) -> None:
    (tmp_path / "r.json").write_text(json.dumps({"success": False, "criteria": [{"name": "Duration", "actual": 10}]}))
    with pytest.raises(runner.CaseFailed, match="thiếu CollisionTest"):
        runner.parse_result(tmp_path, 0, 12000)


def test_missing_report_is_a_runner_error(tmp_path) -> None:
    (tmp_path / "runner.log").write_text("The scenario cannot be loaded")
    with pytest.raises(runner.CaseFailed) as exc:
        runner.parse_result(tmp_path, 1, 10)
    assert exc.value.code == "SCENARIO_RUNNER_ERROR" and "cannot be loaded" in exc.value.message


def test_run_case_passes_criteria_and_agents_path(cfg, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_COLLISIONS", "1")
    outcome = runner.run_case(cfg, case(), tmp_path / "work")
    assert outcome.verdict == "FAIL" and outcome.metrics["collision_count"] == 1
    assert "PythonAPI" in (tmp_path / "work" / "runner.log").read_text()
    # CARLA steps synchronously at the configured rate.
    assert f"sync=True frameRate={cfg.sim_hz}" in (tmp_path / "work" / "runner.log").read_text() and cfg.sim_hz == 100


def test_run_case_timeout(cfg, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_SLEEP", "5")
    cleanups = []
    monkeypatch.setattr(runner, "cleanup_world", lambda cfg, log=None: cleanups.append(1))
    with pytest.raises(runner.CaseFailed) as exc:
        runner.run_case(cfg, case(timeout_s=1), tmp_path / "work")
    assert exc.value.code == "TIMEOUT"
    # Before the case, and after stopping it: a killed synchronous ScenarioRunner leaves CARLA frozen.
    assert len(cleanups) == 2


def run_executor(cfg: BridgeConfig, *messages: dict) -> list[dict]:
    sent: list[dict] = []

    async def send(message: dict) -> None:
        sent.append(message)

    async def main() -> None:
        executor = runner.RunExecutor(cfg, send, lambda _: None)
        serving = asyncio.create_task(executor.serve())
        for message in messages:
            await executor.accept(message)
        while not executor.queue.empty() or not any(m["type"] in ("run.completed", "run.rejected") for m in sent):
            await asyncio.sleep(0.05)
        serving.cancel()

    asyncio.run(asyncio.wait_for(main(), 30))
    return sent


def test_executor_reports_the_whole_run(cfg) -> None:
    assign = {"type": "run.assign", "run_id": 77, "project_id": 1, "test_cases": [case(), case(test_case_id=172, case_key="TC-000172", xosc_sha256="0" * 64)]}
    sent = run_executor(cfg, assign, assign)
    assert [m["type"] for m in sent] == ["run.accepted", "run.accepted", "job.started", "job.completed", "job.failed", "run.completed"]
    completed = sent[3]
    assert completed["verdict"] == "PASS" and completed["revision"] == 2 and completed["xosc_sha256"] == case()["xosc_sha256"]
    assert completed["map_name"] == "Town10HD_Opt" and completed["metrics"]["collision"] is False
    assert sent[4]["error_code"] == "XOSC_HASH_MISMATCH"


def test_executor_rejects_when_runner_is_not_configured() -> None:
    sent = run_executor(BridgeConfig(), {"type": "run.assign", "run_id": 5, "test_cases": [case()]})
    assert sent[0]["type"] == "run.rejected" and sent[0]["reason"] == "RUNNER_NOT_READY"


def test_carla_down_fails_the_case(cfg, monkeypatch) -> None:
    monkeypatch.setattr(runner, "probe_carla_rpc", lambda cfg: CarlaProbe(cfg.carla_host, cfg.carla_port, False, "refused"))
    sent = run_executor(cfg, {"type": "run.assign", "run_id": 9, "test_cases": [case()]})
    assert [m["type"] for m in sent] == ["run.accepted", "job.failed", "run.completed"]
    assert sent[1]["error_code"] == "CARLA_UNREACHABLE"


def test_reports_are_kept_until_acknowledged() -> None:
    sent: list[dict] = []

    async def send(message: dict) -> None:
        sent.append(message)

    async def main() -> None:
        executor = runner.RunExecutor(BridgeConfig(), send, lambda _: None)
        await executor.report({"type": "job.completed", "run_id": 7, "test_case_id": 1, "verdict": "PASS"})
        await executor.report({"type": "run.completed", "run_id": 7})
        executor.acknowledged({"type": "ack", "ref": "job.completed", "run_id": 7, "test_case_id": 1})
        sent.clear()
        await executor.resend_unacked()
        assert [m["type"] for m in sent] == ["run.completed"]
        executor.acknowledged({"type": "error", "ref": "run.completed", "code": "RUN_NOT_FOUND", "run_id": 7})
        assert executor.unacked == {}

    asyncio.run(main())


def test_prepare_xosc_turns_lane_change_zero_toward_the_ego() -> None:
    # Ego heading +x (h=0); in OpenSCENARIO's right-handed frame y < 0 is the ego's right.
    def scenario(actor_y: float) -> str:
        init = (f'<Init><Actions><Private entityRef="hero"><PrivateAction><TeleportAction><Position><WorldPosition x="0" y="0" z="0" h="0"/>'
                f'</Position></TeleportAction></PrivateAction></Private><Private entityRef="adversary_0"><PrivateAction><TeleportAction><Position>'
                f'<WorldPosition x="20" y="{actor_y}" z="0" h="0"/></Position></TeleportAction></PrivateAction></Private></Actions></Init>')
        group = ('<ManeuverGroup maximumExecutionCount="1" name="MG_adversary_0"><Actors selectTriggeringEntities="false">'
                 '<EntityRef entityRef="adversary_0"/></Actors><Maneuver name="M"><Event name="E" priority="overwrite"><Action name="A">'
                 '<PrivateAction><LateralAction><LaneChangeAction><LaneChangeActionDynamics dynamicsShape="sinusoidal" value="25" '
                 'dynamicsDimension="distance"/><LaneChangeTarget><RelativeTargetLane entityRef="hero" value="0"/></LaneChangeTarget>'
                 '</LaneChangeAction></LateralAction></PrivateAction></Action></Event></Maneuver></ManeuverGroup>')
        return XOSC.replace("<Storyboard>", f"<Storyboard>{init}").replace('<Act name="A">', f'<Act name="A">{group}')

    def value(xosc: str) -> str:
        return ET.fromstring(runner.prepare_xosc(xosc)).find(".//RelativeTargetLane").get("value")

    assert value(scenario(-3.5)) == "1"   # on the ego's right: change left
    assert value(scenario(3.5)) == "-1"   # on the ego's left: change right


def test_runner_error_that_does_not_exit_is_reported_quickly(cfg, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_HANG_AFTER_ERROR", "1")
    monkeypatch.setattr(runner, "EXIT_GRACE_S", 1)
    monkeypatch.setattr(runner, "POLL_S", 0.5)
    started = time.monotonic()
    with pytest.raises(runner.CaseFailed) as exc:
        runner.run_case(cfg, case(timeout_s=60), tmp_path / "work")
    assert exc.value.code == "SCENARIO_RUNNER_ERROR" and "ZeroDivisionError" in exc.value.message
    assert time.monotonic() - started < 15


def test_prepare_xosc_marks_the_hero_as_scenario_runner_ego() -> None:
    xosc = """<OpenSCENARIO><Entities>
      <ScenarioObject name="Ego"><Vehicle name="vehicle.audi.a2" vehicleCategory="car"><Properties>
        <Property name="type" value="car"/><Property name="role_name" value="hero"/></Properties></Vehicle></ScenarioObject>
      <ScenarioObject name="Motorcycle"><Vehicle name="vehicle.yamaha.yzf" vehicleCategory="motorbike"><Properties>
        <Property name="type" value="motorcycle"/></Properties></Vehicle></ScenarioObject>
    </Entities><Storyboard><Init><Actions/></Init></Storyboard></OpenSCENARIO>"""
    root = ET.fromstring(runner.prepare_xosc(xosc))
    types = {item.get("name"): item.find("Vehicle/Properties/Property[@name='type']").get("value")
             for item in root.findall("Entities/ScenarioObject")}
    assert types == {"Ego": "ego_vehicle", "Motorcycle": "motorcycle"}
    # A file that already names its ego is left alone.
    assert runner.prepare_xosc(runner.prepare_xosc(xosc)).count('value="ego_vehicle"') == 1


def test_prepare_xosc_holds_the_act_open_until_its_stop_time() -> None:
    xosc = """<OpenSCENARIO><Entities><ScenarioObject name="Ego"><Vehicle name="vehicle.audi.a2" vehicleCategory="car"/></ScenarioObject>
      <ScenarioObject name="Motorcycle"><Vehicle name="vehicle.yamaha.yzf" vehicleCategory="motorbike"/></ScenarioObject></Entities>
      <Storyboard><Init><Actions><Private entityRef="Ego"><PrivateAction><LongitudinalAction><SpeedAction>
        <SpeedActionDynamics dynamicsShape="step" value="0" dynamicsDimension="time"/>
        <SpeedActionTarget><AbsoluteTargetSpeed value="10.5"/></SpeedActionTarget></SpeedAction></LongitudinalAction></PrivateAction></Private>
      </Actions></Init>
      <Story name="S"><Act name="A"><ManeuverGroup name="MotorcycleManeuver" maximumExecutionCount="1"/>
        <StartTrigger/><StopTrigger><ConditionGroup><Condition name="EndAct" delay="0" conditionEdge="rising">
          <ByValueCondition><SimulationTimeCondition value="5.6" rule="greaterThan"/></ByValueCondition></Condition></ConditionGroup></StopTrigger>
      </Act></Story><StopTrigger/></Storyboard></OpenSCENARIO>"""
    once = runner.prepare_xosc(xosc)
    act = ET.fromstring(once).find("Storyboard/Story/Act")
    assert [child.tag for child in act] == ["ManeuverGroup", "ManeuverGroup", "StartTrigger", "StopTrigger"]
    hold = act.findall("ManeuverGroup")[1]
    assert hold.find(".//EntityRef").get("entityRef") == "Ego"
    assert hold.find(".//SimulationTimeCondition").get("value") == "5.6"
    assert hold.find(".//AbsoluteTargetSpeed").get("value") == "10.5"
    assert runner.prepare_xosc(once).count("HoldUntilEnd") == once.count("HoldUntilEnd")  # added once


def validate(cfg: BridgeConfig, message: dict) -> dict:
    async def main() -> dict:
        return await runner.RunExecutor(cfg, lambda _: asyncio.sleep(0), lambda _: None).validate(message)

    return asyncio.run(asyncio.wait_for(main(), 30))


def validate_request(**extra) -> dict:
    return {"type": "validate.request", "request_id": "ab12", "xosc": XOSC,
            "xosc_sha256": hashlib.sha256(XOSC.encode()).hexdigest(), "timeout_s": 30, **extra}


def test_validate_reports_whether_the_no_brain_ego_collided(cfg, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_COLLISIONS", "1")
    # XOSC without the critical_actor parameter: judged by CollisionTest, nothing named as hit.
    assert validate(cfg, validate_request()) == {"status": "ok", "collision": True, "collision_count": 1, "collision_with": None,
                                                  "invalid_reason": None, "scenario_duration_s": 15.024,
                                                  "wall_time_ms": pytest.approx(0, abs=30_000)}
    monkeypatch.setenv("FAKE_COLLISIONS", "0")
    assert validate(cfg, validate_request())["collision"] is False


def test_validate_sends_the_recorded_trace_for_the_test_case_preview(cfg, monkeypatch) -> None:
    trace = {"schema": "trace.v1", "frames": [{"t": 0.0, "a": [[1, 0.0, 0.0, 90.0, 10.0]]}], "events": []}
    monkeypatch.setenv("FAKE_COLLISIONS", "1")
    monkeypatch.setenv("FAKE_TRACE", json.dumps(trace))
    answer = validate(cfg, validate_request())
    assert answer["collision"] is True
    assert json.loads(gzip.decompress(base64.b64decode(answer["trace_gz_b64"]))) == trace
    # No trace recorded (or not JSON): the answer simply has no trace.
    monkeypatch.setenv("FAKE_TRACE", "not json")
    assert "trace_gz_b64" not in validate(cfg, validate_request())


def test_validate_answers_errors_instead_of_raising(cfg, monkeypatch) -> None:
    assert validate(cfg, validate_request(xosc_sha256="0" * 64))["error_code"] == "XOSC_HASH_MISMATCH"
    assert validate(BridgeConfig(), validate_request())["error_code"] == "RUNNER_NOT_READY"
    monkeypatch.setattr(runner, "probe_carla_rpc", lambda cfg: CarlaProbe(cfg.carla_host, cfg.carla_port, False, "refused"))
    answer = validate(cfg, validate_request())
    assert answer["status"] == "error" and answer["error_code"] == "CARLA_UNREACHABLE"


def test_validate_waits_for_a_test_run_holding_carla(cfg) -> None:
    async def main() -> list[str]:
        executor = runner.RunExecutor(cfg, lambda _: asyncio.sleep(0), lambda _: None)
        order: list[str] = []
        async with executor.carla:
            checking = asyncio.create_task(executor.validate(validate_request()))
            await asyncio.sleep(0.2)
            order.append("run done" if not checking.done() else "validated too early")
        await checking
        order.append("validated")
        return order

    assert asyncio.run(asyncio.wait_for(main(), 30)) == ["run done", "validated"]


# XOSC with an ego and its Init, as agent renders them (the minimal XOSC above has neither).
EGO_XOSC = XOSC.replace("<RoadNetwork>", """<Entities>
  <ScenarioObject name="hero"><Vehicle name="vehicle.audi.a2" vehicleCategory="car"><Properties>
    <Property name="type" value="ego_vehicle"/><Property name="role_name" value="hero"/></Properties></Vehicle></ScenarioObject>
  <ScenarioObject name="moto1"><Vehicle name="vehicle.yamaha.yzf" vehicleCategory="motorbike"/></ScenarioObject>
</Entities><RoadNetwork>""").replace("<Story ", """<Init><Actions><Private entityRef="hero"><PrivateAction><LongitudinalAction><SpeedAction>
  <SpeedActionDynamics dynamicsShape="step" value="0" dynamicsDimension="time"/>
  <SpeedActionTarget><AbsoluteTargetSpeed value="13.9"/></SpeedActionTarget></SpeedAction></LongitudinalAction></PrivateAction></Private>
</Actions></Init><Story """)


def ego_controller(xosc: str) -> dict[str, str] | None:
    """module and arguments of the ControllerAction in the ego's Init, as ScenarioRunner's get_controller reads them."""
    root = ET.fromstring(xosc)
    actions = root.findall("Storyboard/Init/Actions/Private[@entityRef='hero']/PrivateAction/ControllerAction")
    if not actions:
        return None
    assert len(actions) == 1
    # get_controller iterates OverrideControllerValueAction unconditionally and rejects any active override.
    assert all(child.get("active") == "false" for child in actions[0].find("OverrideControllerValueAction"))
    properties = actions[0].find("AssignControllerAction/Controller/Properties")
    return {item.get("name"): item.get("value") for item in properties}


def test_no_brain_holds_the_planned_speeds_without_braking() -> None:
    prepared = runner.prepare_xosc(EGO_XOSC)
    # NpcVehicleControl lets the ego run up to 3 m/s slow; SimpleVehicleControl sets the speed every tick.
    assert ego_controller(prepared) == runner.NO_BRAIN_CONTROLLER
    # Without an ego or an Init the file is played as it is.
    assert ego_controller(runner.prepare_xosc(XOSC)) is None


def test_the_no_brain_controller_is_a_module_scenario_runner_can_load() -> None:
    # actor_control.py: a module ending in .py is imported from its folder, its class named after the file in TitleCase.
    module = Path(runner.NO_BRAIN_CONTROLLER["module"])
    assert module.is_file() and module.suffix == ".py"
    assert f"class {module.stem.title().replace('_', '')}(" in module.read_text()


def test_other_vehicles_brake_no_harder_than_the_plan() -> None:
    braking = EGO_XOSC.replace("</Actions></Init>", """<Private entityRef="moto1"><PrivateAction><LongitudinalAction><SpeedAction>
  <SpeedActionDynamics dynamicsShape="step" value="0" dynamicsDimension="time"/>
  <SpeedActionTarget><AbsoluteTargetSpeed value="15"/></SpeedActionTarget></SpeedAction></LongitudinalAction></PrivateAction></Private>
</Actions></Init>""")
    story_action = """<Event name="Brake" priority="overwrite"><Action name="Brake"><PrivateAction><LongitudinalAction><SpeedAction>
  <SpeedActionDynamics dynamicsShape="linear" value="2.5" dynamicsDimension="time"/>
  <SpeedActionTarget><AbsoluteTargetSpeed value="5"/></SpeedActionTarget></SpeedAction></LongitudinalAction></PrivateAction></Action>
  <StartTrigger><ConditionGroup><Condition name="B" delay="0" conditionEdge="rising"><ByValueCondition>
  <SimulationTimeCondition value="3" rule="greaterThan"/></ByValueCondition></Condition></ConditionGroup></StartTrigger></Event>"""
    root = ET.fromstring(braking)
    maneuver = ET.SubElement(root.find(".//ManeuverGroup"), "Maneuver", {"name": "M"})
    maneuver.append(ET.fromstring(story_action))
    actors = root.find(".//ManeuverGroup/Actors")
    ET.SubElement(actors, "EntityRef", {"entityRef": "moto1"})
    prepared = ET.fromstring(runner.prepare_xosc(ET.tostring(root, encoding="unicode")))
    controller = prepared.find("Storyboard/Init/Actions/Private[@entityRef='moto1']//Controller/Properties")
    values = {item.get("name"): item.get("value") for item in controller}
    assert values["module"] == runner.NO_BRAIN_CONTROLLER["module"] and float(values["max_deceleration"]) == pytest.approx(4.0)


def test_a_pedestrian_keeps_scenario_runners_walker_controller_and_a_parked_vehicle_holds_still() -> None:
    xosc = EGO_XOSC.replace("</Entities>", """<ScenarioObject name="ped1"><Pedestrian name="walker.pedestrian.0001"
  model="walker.pedestrian.0001" mass="70" pedestrianCategory="pedestrian"/></ScenarioObject>
  <ScenarioObject name="parked1"><Vehicle name="vehicle.audi.a2" vehicleCategory="car"/></ScenarioObject>
</Entities>""").replace("</Actions></Init>", """<Private entityRef="ped1"><PrivateAction><TeleportAction><Position>
  <WorldPosition x="50" y="-7.6" z="1" h="1.570796"/></Position></TeleportAction></PrivateAction></Private>
<Private entityRef="parked1"><PrivateAction><TeleportAction><Position>
  <WorldPosition x="40" y="-8.25" z="0" h="0"/></Position></TeleportAction></PrivateAction><PrivateAction><LongitudinalAction>
  <SpeedAction><SpeedActionDynamics dynamicsShape="step" value="0" dynamicsDimension="time"/>
  <SpeedActionTarget><AbsoluteTargetSpeed value="0"/></SpeedActionTarget></SpeedAction></LongitudinalAction></PrivateAction></Private>
</Actions></Init>""")
    prepared = ET.fromstring(runner.prepare_xosc(xosc))
    init = prepared.find("Storyboard/Init/Actions")
    # No ControllerAction: ScenarioRunner gives a walker its PedestrianControl (it walks the way it faces).
    assert init.find("Private[@entityRef='ped1']/PrivateAction/ControllerAction") is None
    parked = init.find("Private[@entityRef='parked1']//Controller/Properties")
    assert {item.get("name"): item.get("value") for item in parked}["module"] == runner.NO_BRAIN_CONTROLLER["module"]


def test_an_ads_takes_the_ego_in_the_init_replacing_any_controller() -> None:
    once = runner.prepare_xosc(EGO_XOSC, ads="simple")
    assert ego_controller(once) == {"module": "simple_vehicle_control", "consider_obstacles": "true", "max_deceleration": "8.0"}
    # The Init speed stays: the controller cruises at the scenario's speed, so the incident timing holds.
    assert ET.fromstring(once).find(".//Private[@entityRef='hero']//AbsoluteTargetSpeed").get("value") == "13.9"
    # Run twice (or on a file that had its own controller): still one controller, the ADS.
    assert ego_controller(runner.prepare_xosc(once, ads="simple"))["module"] == "simple_vehicle_control"
    # The event holding the Act open starts after its time limit: its KeepEgoSpeed never drives the ADS's ego.
    root = ET.fromstring(runner.prepare_xosc(once, ads="simple"))
    limit = float(root.find(".//Act/StopTrigger//SimulationTimeCondition").get("value"))
    hold = root.find(".//Event[@name='HoldUntilEnd']//SimulationTimeCondition")
    assert float(hold.get("value")) == limit + runner.HOLD_AFTER_STOP_S
    validation = ET.fromstring(runner.prepare_xosc(EGO_XOSC))
    assert float(validation.find(".//Event[@name='HoldUntilEnd']//SimulationTimeCondition").get("value")) == limit
    with pytest.raises(runner.CaseFailed) as unknown:
        runner.prepare_xosc(EGO_XOSC, ads="autoware")
    assert unknown.value.code == "UNKNOWN_ADS"


def test_test_runs_use_the_ads_and_validations_the_no_brain_ego(cfg, tmp_path) -> None:
    digest = hashlib.sha256(EGO_XOSC.encode()).hexdigest()
    sent: list[dict] = []

    async def send(message: dict) -> None:
        sent.append(message)

    async def main() -> dict:
        executor = runner.RunExecutor(cfg, send, lambda _: None)
        serving = asyncio.create_task(executor.serve())
        # The ADS comes with the run (picked on the Test Suite screen), not from the Bridge's command line.
        await executor.accept({"type": "run.assign", "run_id": 3, "ads": "simple",
                               "test_cases": [case(xosc=EGO_XOSC, xosc_sha256=digest)]})
        while not any(m["type"] == "run.completed" for m in sent):
            await asyncio.sleep(0.05)
        serving.cancel()
        return await executor.validate(validate_request(xosc=EGO_XOSC, xosc_sha256=digest))

    checked = asyncio.run(asyncio.wait_for(main(), 30))
    ran = (tmp_path / "config" / "runs" / "3" / "TC-000171" / "TC-000171.xosc").read_text()
    validated = (tmp_path / "config" / "validations" / "latest" / "validate.xosc").read_text()
    assert ego_controller(ran)["consider_obstacles"] == "true"
    assert ego_controller(validated) == runner.NO_BRAIN_CONTROLLER
    completed = next(m for m in sent if m["type"] == "job.completed")
    assert completed["metrics"]["ego_driver"] == "simple" and checked["status"] == "ok"


def test_a_run_without_ads_keeps_the_no_brain_ego_and_an_unknown_one_is_rejected(cfg, tmp_path) -> None:
    digest = hashlib.sha256(EGO_XOSC.encode()).hexdigest()
    sent = run_executor(cfg, {"type": "run.assign", "run_id": 4, "test_cases": [case(xosc=EGO_XOSC, xosc_sha256=digest)]})
    ran = (tmp_path / "config" / "runs" / "4" / "TC-000171" / "TC-000171.xosc").read_text()
    assert ego_controller(ran) == runner.NO_BRAIN_CONTROLLER and sent[-2]["metrics"]["ego_driver"] == "no-brain"
    rejected = run_executor(cfg, {"type": "run.assign", "run_id": 5, "ads": "autoware", "test_cases": [case()]})
    assert rejected[0]["type"] == "run.rejected" and rejected[0]["reason"] == "UNKNOWN_ADS"


def test_run_cancel_stops_the_case_skips_the_rest_and_never_completes_the_run(cfg, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_SLEEP", "20")
    sent: list[dict] = []

    async def send(message: dict) -> None:
        sent.append(message)

    async def main() -> tuple[runner.RunExecutor, float]:
        executor = runner.RunExecutor(cfg, send, lambda _: None)
        serving = asyncio.create_task(executor.serve())
        assign = {"type": "run.assign", "run_id": 50, "test_cases": [case(), case(test_case_id=172, case_key="TC-000172")]}
        queued = {"type": "run.assign", "run_id": 51, "test_cases": [case()]}
        await executor.accept(assign)
        await executor.accept(queued)
        while not any(m["type"] == "job.started" for m in sent):
            await asyncio.sleep(0.05)
        started = time.monotonic()
        executor.cancel({"type": "run.cancel", "run_id": 50, "reason": "MODE_SWITCHED"})
        executor.cancel({"type": "run.cancel", "run_id": 51, "reason": "MODE_SWITCHED"})
        while executor.cancel_events or not executor.queue.empty():
            await asyncio.sleep(0.05)
        stopped_after = time.monotonic() - started
        await executor.accept(assign)  # a late re-send of a cancelled run is ignored
        await asyncio.sleep(0.2)
        serving.cancel()
        return executor, stopped_after

    executor, stopped_after = asyncio.run(asyncio.wait_for(main(), 30))
    assert [m["type"] for m in sent] == ["run.accepted", "run.accepted", "job.started"]
    assert stopped_after < 10  # ScenarioRunner was stopped, not waited for (it sleeps 20 s)
    assert executor.unacked == {}


def test_a_completed_case_uploads_its_trace_and_reports_min_ttc(cfg, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_TRACE", json.dumps({"schema": "trace.v1", "summary": {"min_ttc_s": 0.8, "duration_s": 9.0}}))
    uploads = []

    def upload_trace(server, token, run_id, test_case_id, compressed, on_retry=None):
        uploads.append((token, run_id, test_case_id, json.loads(gzip.decompress(compressed))["schema"]))
        return {"stored": True}

    monkeypatch.setattr(runner.api, "upload_trace", upload_trace)
    sent: list[dict] = []

    async def send(message: dict) -> None:
        sent.append(message)

    async def main() -> None:
        executor = runner.RunExecutor(cfg, send, lambda _: None, token="tok")
        serving = asyncio.create_task(executor.serve())
        await executor.accept({"type": "run.assign", "run_id": 60, "test_cases": [case()]})
        while not any(m["type"] == "run.completed" for m in sent) or executor.uploads:
            await asyncio.sleep(0.05)
        serving.cancel()

    asyncio.run(asyncio.wait_for(main(), 30))
    completed = next(m for m in sent if m["type"] == "job.completed")
    assert completed["metrics"]["min_ttc_seconds"] == 0.8
    assert uploads == [("tok", 60, 171, "trace.v1")]


def test_carla_reachability_goes_through_the_carla_client(cfg, tmp_path, monkeypatch) -> None:
    """Repeated checks use carla.Client (a bare TCP connect-and-close crashed CARLA 0.9.15 under systemd)."""
    import os
    import sys

    (tmp_path / "carla.py").write_text(textwrap.dedent('''
        import os
        class Client:
            def __init__(self, host, port): self.port = port
            def set_timeout(self, seconds): pass
            def get_server_version(self):
                if os.environ.get("FAKE_CARLA_DOWN"): raise RuntimeError("time-out of 10000ms while waiting for the simulator")
                return "0.9.15"
    '''))
    monkeypatch.setattr(runner, "child_env", lambda cfg: {**os.environ, "PYTHONPATH": str(tmp_path)})
    cfg.runner_python = sys.executable
    up = REAL_PROBE_CARLA_RPC(cfg)
    assert up.reachable and up.version == "0.9.15"
    assert "version" not in up.payload()  # stays local: the backend schema has no such field
    monkeypatch.setenv("FAKE_CARLA_DOWN", "1")
    down = REAL_PROBE_CARLA_RPC(cfg)
    assert not down.reachable and "time-out" in down.error
    # Before setup-runner there is no carla client: the TCP probe answers.
    cfg.runner_python = ""
    monkeypatch.setattr(runner, "probe_carla", lambda host, port: CarlaProbe(host, port, False, "refused"))
    assert REAL_PROBE_CARLA_RPC(cfg).error == "refused"


CRASHED_LOG = """scenario_runner.py:31: DeprecationWarning: pkg_resources is deprecated as an API. See https://setuptools.pypa.io/en/latest/pkg_resources.html
  import pkg_resources
scenario_runner.py:96: DeprecationWarning: distutils Version classes are deprecated. Use packaging.version instead.
  if LooseVersion(dist.version) < LooseVersion('0.9.15'):
"""


def test_a_signal_kill_without_report_is_reported_as_a_crash_without_warning_noise(tmp_path) -> None:
    (tmp_path / "runner.log").write_text(CRASHED_LOG + "Preparing scenario: validate\n", encoding="utf-8")
    assert runner.log_tail(tmp_path) == "Preparing scenario: validate"
    with pytest.raises(runner.CaseFailed) as crashed:
        runner.parse_result(tmp_path, -11, 1000)
    assert crashed.value.code == "SCENARIO_RUNNER_CRASHED"
    assert "SIGSEGV" in crashed.value.message and "DeprecationWarning" not in crashed.value.message
    # A normal non-zero exit without a report keeps the generic error.
    with pytest.raises(runner.CaseFailed) as failed:
        runner.parse_result(tmp_path, 1, 1000)
    assert failed.value.code == "SCENARIO_RUNNER_ERROR"


def test_the_runner_python_is_told_to_hide_deprecation_warnings(cfg) -> None:
    assert runner.child_env(cfg)["PYTHONWARNINGS"] == "ignore::DeprecationWarning"


def fake_runtime(version: str) -> tuple[str, str]:
    """A runner as `setup-runner --carla <version>` leaves it in the config folder."""
    from scenario_forge_bridge import runtime

    base = runtime.runtime_dir(version)
    python = runtime.venv_python(base / "venv")
    python.parent.mkdir(parents=True)
    python.write_text("")
    (base / "scenario_runner").mkdir()
    (base / "scenario_runner" / "scenario_runner.py").write_text("")
    (base / ".installed").write_text("x")
    return str(python), str(base / "scenario_runner")


def test_the_runner_follows_the_running_carla_version(cfg, tmp_path, monkeypatch) -> None:
    from scenario_forge_bridge import runtime

    monkeypatch.setattr(runtime, "running_carla_root", lambda: None)
    cfg.carla_version = "0.9.15"
    assert runner.match_runtime(cfg, "0.9.15") is None and runner.match_runtime(cfg, None) is None
    # CARLA 0.9.16 is running but only the 0.9.15 runner exists: say which setup-runner to run.
    message = runner.match_runtime(cfg, "0.9.16")
    assert message and "setup-runner --carla 0.9.16" in message and cfg.carla_version == "0.9.15"
    python, scenario_runner = fake_runtime("0.9.16")
    root16 = tmp_path / "CARLA_0.9.16"
    cfg.carla_roots["0.9.16"] = str(root16)
    logged: list[str] = []
    assert runner.match_runtime(cfg, "0.9.16", logged.append) is None
    assert (cfg.carla_version, cfg.runner_python, cfg.runner_root, cfg.carla_root) == ("0.9.16", python, scenario_runner, str(root16))
    assert "0.9.15 sang 0.9.16" in logged[0]


def test_a_validation_on_a_carla_version_without_runner_says_so(cfg, monkeypatch) -> None:
    from scenario_forge_bridge import runtime

    monkeypatch.setattr(runtime, "running_carla_root", lambda: None)
    monkeypatch.setattr(runner, "probe_carla_rpc", lambda cfg: CarlaProbe(cfg.carla_host, cfg.carla_port, True, version="0.9.16"))
    cfg.carla_version = "0.9.15"
    answer = validate(cfg, validate_request())
    assert answer["status"] == "error" and answer["error_code"] == "CARLA_VERSION_MISMATCH"


def test_the_shared_machine_never_moves_the_camera(cfg, tmp_path, monkeypatch) -> None:
    started: list[list[str]] = []
    real_popen = runner.subprocess.Popen

    def popen(command, *args, **kwargs):
        if "-c" in command and runner.CAMERA_CODE in command:
            started.append(command)
        return real_popen(command, *args, **kwargs)

    monkeypatch.setattr(runner.subprocess, "Popen", popen)
    monkeypatch.setattr(runner, "cleanup_world", lambda cfg, log=None: None)
    cfg.camera, cfg.shared = "follow", True
    runner.run_case(cfg, case(), tmp_path / "shared")
    assert started == []
    cfg.shared = False
    runner.run_case(cfg, case(), tmp_path / "own")
    assert len(started) == 1


class FakeRunner:
    """Stand-ins for carla and ScenarioRunner, enough to drive the Bridge's controllers outside the runner."""

    def __init__(self, monkeypatch) -> None:
        import types

        self.clock = {"t": 0.0}
        self.params: dict[str, float] = {}
        self.sent: list[tuple[float, float, float]] = []
        sent = self.sent

        class Vector3D:
            def __init__(self, x=0.0, y=0.0, z=0.0):
                self.x, self.y, self.z = x, y, z

        class Actor:
            is_alive = True

            def __init__(self, x=0.0, speed=10.0, z_speed=-0.4):
                self.location, self.velocity = Vector3D(x, 0.0, 0.0), Vector3D(speed, 0.0, z_speed)

            def get_velocity(self):
                return self.velocity

            def get_location(self):
                return self.location

            def get_transform(self):
                return types.SimpleNamespace(rotation=types.SimpleNamespace(yaw=0.0))

            def set_target_velocity(self, velocity):
                sent.append((velocity.x, velocity.y, velocity.z))

        class NpcVehicleControl:  # stands in for ScenarioRunner's: physics control only, no speed forcing here
            def __init__(self, actor, args=None):
                self._actor, self._target_speed = actor, 0.0

            def update_target_speed(self, speed):
                self._target_speed = speed

            def update_waypoints(self, waypoints, start_time=None):
                self._waypoints = waypoints

            def run_step(self):
                pass

        class BasicControl:
            def __init__(self, actor):
                self._actor = actor

        inner: list = []

        class ActorControl:
            def __init__(self, actor, module, args, path):
                self.module, self.args, self.speeds, self.steps = module, args, [], 0
                inner.append(self)

            def update_target_speed(self, speed):
                self.speeds.append(speed)

            def update_waypoints(self, waypoints, times=None):
                self.waypoints = waypoints

            def run_step(self):
                self.steps += 1

        params = self.params
        provider = types.SimpleNamespace(get_osc_global_param_value=params.get,
                                         update_osc_global_params=params.update)
        self.Vector3D, self.Actor, self.inner = Vector3D, Actor, inner
        self.Transform = lambda x, y: types.SimpleNamespace(location=Vector3D(x, y, 0.0))
        modules = {"carla": types.SimpleNamespace(Vector3D=Vector3D),
                   "srunner": types.ModuleType("srunner"),
                   "srunner.scenariomanager": types.ModuleType("srunner.scenariomanager"),
                   "srunner.scenariomanager.actorcontrols": types.ModuleType("srunner.scenariomanager.actorcontrols"),
                   "srunner.scenariomanager.actorcontrols.npc_vehicle_control":
                       types.SimpleNamespace(NpcVehicleControl=NpcVehicleControl),
                   "srunner.scenariomanager.actorcontrols.basic_control": types.SimpleNamespace(BasicControl=BasicControl),
                   "srunner.scenariomanager.actorcontrols.actor_control": types.SimpleNamespace(ActorControl=ActorControl),
                   "srunner.scenariomanager.carla_data_provider": types.SimpleNamespace(CarlaDataProvider=provider),
                   "srunner.scenariomanager.timer":
                       types.SimpleNamespace(GameTime=types.SimpleNamespace(get_time=lambda: self.clock["t"]))}
        for name, module in modules.items():
            monkeypatch.setitem(sys.modules, name, module)
        for name in ("scenario_forge_vehicle_control", "scenario_forge_ads_gate", "scenario_forge_route"):
            monkeypatch.delitem(sys.modules, f"scenario_forge_bridge.{name}", raising=False)

    def load(self, name: str):
        import importlib
        return importlib.import_module(f"scenario_forge_bridge.{name}")


def test_the_no_brain_controller_keeps_physics_and_puts_the_planned_speed_back(monkeypatch) -> None:
    fake = FakeRunner(monkeypatch)
    clock, sent, Vector3D = fake.clock, fake.sent, fake.Vector3D
    actor = fake.Actor()
    controller = fake.load("scenario_forge_vehicle_control").ScenarioForgeVehicleControl(actor, {"max_deceleration": "4"})
    controller._target_speed = 13.9
    controller.run_step()  # 10 m/s against a planned 13.9: put back, keeping the vertical part
    assert sent[-1] == pytest.approx((13.9, 0.0, -0.4))
    actor.velocity = Vector3D(13.75, 0.0, 0.0)
    controller.run_step()  # within HOLD_MPS: physics alone
    assert len(sent) == 1
    controller._target_speed = 0.0
    clock["t"] = 1.0
    controller.run_step()  # braking to 0 at 4 m/s²: 9.9 m/s after one second, not 0
    assert sent[-1] == pytest.approx((9.9, 0.0, 0.0)) and controller._target_speed == 0.0


ADS_START = {"gate": {"x": 40.0, "y": 1.75, "z": 0.0, "yaw": 0.0}, "gate_time_s": 3.0, "speed_mps": 13.89,
             "tolerance_mps": 1.39, "ego": {"x": -60.0, "y": 1.75, "z": 0.0, "yaw": 0.0},
             "route": [[-55.0, 1.75, 0.0], [100.0, 1.75, 0.0]],
             "actors": {"moto1": {"start": {"x": -20.0, "y": 5.25, "z": 0.0, "yaw": 0.0},
                                  "gate": {"x": 50.0, "y": 5.25, "z": 0.0, "yaw": 0.0}, "ratio": 0.7,
                                  "route": [[-15.0, 5.25, 0.0], [120.0, 5.25, 0.0]]}}}


def ads_xosc(ads_start: dict | None = ADS_START) -> str:
    """EGO_XOSC with both vehicles placed and driving, a cut-in at 5 s, a standstill end, and the agent's sf_ads."""
    root = ET.fromstring(EGO_XOSC)
    if ads_start is not None:
        declarations = ET.Element("ParameterDeclarations")
        ET.SubElement(declarations, "ParameterDeclaration", {"name": "sf_ads", "parameterType": "string",
                                                             "value": json.dumps(ads_start)})
        ET.SubElement(declarations, "ParameterDeclaration", {"name": "sf_t0_elapsed", "parameterType": "double",
                                                             "value": "-1000000"})
        root.insert(1, declarations)
    actions = root.find("Storyboard/Init/Actions")
    for name, x, y, speed in (("hero", "0", "-1.75", "13.9"), ("moto1", "20", "-5.25", "9.7")):
        private = actions.find(f"Private[@entityRef='{name}']")
        if private is None:
            private = ET.SubElement(actions, "Private", {"entityRef": name})
            private.append(ET.fromstring(f"""<PrivateAction><LongitudinalAction><SpeedAction>
  <SpeedActionDynamics dynamicsShape="step" value="0" dynamicsDimension="time"/>
  <SpeedActionTarget><AbsoluteTargetSpeed value="{speed}"/></SpeedActionTarget></SpeedAction></LongitudinalAction></PrivateAction>"""))
        private.insert(0, ET.fromstring(f"""<PrivateAction><TeleportAction><Position>
  <WorldPosition x="{x}" y="{y}" z="0" h="0"/></Position></TeleportAction></PrivateAction>"""))
    group = root.find(".//ManeuverGroup")
    ET.SubElement(group.find("Actors"), "EntityRef", {"entityRef": "moto1"})
    ET.SubElement(group, "Maneuver", {"name": "M"}).append(ET.fromstring("""<Event name="CutIn" priority="overwrite">
  <Action name="CutIn"><PrivateAction><LateralAction><LaneChangeAction><LaneChangeActionDynamics dynamicsShape="sinusoidal"
  value="1.5" dynamicsDimension="time"/><LaneChangeTarget><RelativeTargetLane entityRef="hero" value="1"/></LaneChangeTarget>
  </LaneChangeAction></LateralAction></PrivateAction></Action>
  <StartTrigger><ConditionGroup><Condition name="C" delay="0" conditionEdge="rising"><ByValueCondition>
  <SimulationTimeCondition value="5" rule="greaterThan"/></ByValueCondition></Condition></ConditionGroup></StartTrigger></Event>"""))
    act = root.find(".//Act")
    act.append(ET.fromstring("""<StopTrigger><ConditionGroup><Condition name="End" delay="0" conditionEdge="rising">
  <ByValueCondition><SimulationTimeCondition value="12" rule="greaterThan"/></ByValueCondition></Condition></ConditionGroup>
  <ConditionGroup><Condition name="Stopped" delay="0" conditionEdge="rising"><ByEntityCondition><TriggeringEntities
  triggeringEntitiesRule="any"><EntityRef entityRef="hero"/></TriggeringEntities><EntityCondition><StandStillCondition
  duration="1"/></EntityCondition></ByEntityCondition></Condition></ConditionGroup></StopTrigger>"""))
    return ET.tostring(root, encoding="unicode")


def test_an_ads_run_starts_the_ego_from_standstill_and_plays_the_scenario_from_the_gate() -> None:
    root = ET.fromstring(runner.prepare_xosc(ads_xosc(), ads="cruise"))
    init = root.find("Storyboard/Init/Actions")
    hero, moto = init.find("Private[@entityRef='hero']"), init.find("Private[@entityRef='moto1']")
    # Standing at the start of its run-up (OpenSCENARIO's y is CARLA's -y), no start speed, driven by the gate.
    assert hero.find(".//TeleportAction//WorldPosition").attrib == {
        "x": "-60", "y": "-1.75", "z": "0", "h": "0", "p": "0", "r": "0"}
    assert hero.find(".//LongitudinalAction") is None
    gate = ego_controller(ET.tostring(root, encoding="unicode"))
    assert gate == {"module": runner.ADS_GATE_MODULE, "gate_x": "40", "gate_y": "1.75", "gate_yaw": "0",
                    "gate_speed": "13.89", "gate_tolerance": "1.39",
                    **{f"inner_{key}": value for key, value in runner.ADS_CONTROLLERS["cruise"].items()}}
    # The other vehicle starts as far back in proportion and keeps pace with the ego until the gate.
    assert moto.find(".//TeleportAction//WorldPosition").get("x") == "-20"
    pace = {item.get("name"): item.get("value") for item in moto.find(".//Controller/Properties")}
    assert pace.items() >= {"sync_ratio": "0.7", "sync_x": "50", "sync_y": "5.25"}.items()
    # Both drive their routes (moved into the Act, starting at once); the ego gets the prompt's speed to drive.
    routes = {group.find(".//EntityRef").get("entityRef"): group for group in root.iter("ManeuverGroup")
              if group.find(".//AssignRouteAction") is not None}
    assert set(routes) == {"hero", "moto1"} and len(list(routes["hero"].iter("Waypoint"))) == 2
    assert root.find(".//Event[@name='AdsSetSpeedEvent']//AbsoluteTargetSpeed").get("value") == "13.89"
    # Timed events, the Act's end and its hold run on the seconds since the gate: 5 s → 2 s past it.
    cut_in = root.find(".//Event[@name='CutIn']//ParameterCondition")
    assert cut_in.attrib == {"parameterRef": "sf_t0_elapsed", "rule": "greaterThan", "value": "2"}
    stop = root.find(".//Act/StopTrigger")
    ends = [item.get("value") for item in stop.iter("ParameterCondition")]
    assert ends == ["9"] and root.find(".//Event[@name='HoldUntilEnd']//ParameterCondition") is not None
    # No standstill end (it stands at the start); a time limit for an ego that never reaches the gate.
    assert stop.find(".//StandStillCondition") is None
    never = stop.find(".//Condition[@name='AdsNeverAtGate']//SimulationTimeCondition")
    assert float(never.get("value")) == pytest.approx(2 * 100 / 13.89 + runner.ADS_GATE_GRACE_S + 9, abs=0.01)


def test_an_ads_run_without_a_standing_start() -> None:
    # The checking driver needs one; another ADS plays such an older file as it is, with its start speed.
    with pytest.raises(runner.CaseFailed) as missing:
        runner.prepare_xosc(ads_xosc(None), ads="cruise")
    assert missing.value.code == "ADS_START_UNAVAILABLE"
    old = ET.fromstring(runner.prepare_xosc(ads_xosc(None), ads="simple"))
    assert old.find(".//Private[@entityRef='hero']//AbsoluteTargetSpeed").get("value") == "13.9"
    assert old.find(".//Event[@name='CutIn']//SimulationTimeCondition").get("value") == "5"
    # Without an ADS (validation) the scenario is planned as it was: sf_ads is not read.
    baseline = ET.fromstring(runner.prepare_xosc(ads_xosc(), ads=runner.NO_BRAIN))
    assert baseline.find(".//ParameterCondition[@parameterRef='sf_t0_elapsed']") is None
    assert runner.parse_ads_start(ads_xosc()) == ADS_START and runner.parse_ads_start("<x") is None


def gate_trace(speeds: list[float], step_m: float | None = None) -> dict:
    """A trace of the ego driving along y = 1.75 at `speeds` (one frame a second), from x = 20."""
    frames, x = [], 20.0
    for second, speed in enumerate(speeds):
        frames.append({"t": float(second), "a": [[7, x, 1.75, 0.0, speed]]})
        x += step_m if step_m is not None else speed
    return {"actors": {"7": {"role": "hero"}}, "frames": frames, "events": []}


def test_the_gate_decides_whether_an_ads_run_counts_and_where_t0_falls() -> None:
    def judged(trace):
        outcome = runner.Outcome("PASS", 0, 1000, {})
        return runner.judge_gate(outcome, trace, ADS_START), outcome

    # At 13 m/s (within 1.39 of 13.89): x = 20, 33, 46 → past the gate (40) at 1 + 7/13 s.
    t0, outcome = judged(gate_trace([13.0, 13.0, 13.0]))
    assert t0 == pytest.approx(1.538, abs=0.001) and outcome.verdict == "PASS"
    assert outcome.metrics["ego_speed_at_t0_mps"] == 13.0
    # Too slow all the way.
    _, outcome = judged(gate_trace([10.0, 10.0, 10.0]))
    assert outcome.verdict == "INVALID" and outcome.metrics["invalid_code"] == "INVALID_ADS_SPEED"
    # Up to speed, then slowing down before T0.
    _, outcome = judged(gate_trace([14.0, 9.0, 9.0], step_m=12.0))
    assert outcome.metrics["invalid_code"] == "INVALID_ADS_EARLY_SLOWDOWN"
    # Never there, or no trace to tell.
    assert judged(gate_trace([1.0, 1.0]))[1].metrics["invalid_code"] == "INVALID_TIMEOUT"
    assert judged(None)[1].metrics["invalid_code"] == "INVALID_NO_TRACE"


def test_an_ads_run_is_judged_from_the_t0_it_reached(cfg, tmp_path, monkeypatch) -> None:
    seen = {}
    monkeypatch.setattr(runner, "read_trace", lambda workdir: gate_trace([13.0, 13.0, 13.0]))
    monkeypatch.setattr(runner, "incident_facts", lambda xosc: ("moto1", 5.0))
    monkeypatch.setattr(runner, "judge", lambda outcome, trace, critical, start, ads: seen.update(start=start))
    runner.run_case(cfg, case(xosc=ads_xosc()), tmp_path / "w", ads="cruise", trace=True)
    # The hazard is 2 s past the gate in the plan: 2 s past the crossing in this run.
    assert seen["start"] == pytest.approx(1.538 + 2.0, abs=0.001)


def test_the_checking_driver_gets_going_at_its_rate_and_a_vehicle_keeps_pace_until_the_gate(monkeypatch) -> None:
    fake = FakeRunner(monkeypatch)
    control = fake.load("scenario_forge_vehicle_control").ScenarioForgeVehicleControl
    # From standstill to 13.89 m/s at 2 m/s²: 0, then 2 m/s a second later, never the whole step at once.
    ego = fake.Actor(speed=0.0, z_speed=0.0)
    driver = control(ego, {"max_acceleration": "2"})
    driver._target_speed = 13.89
    driver.run_step()
    fake.clock["t"] = 1.0
    driver.run_step()
    assert fake.sent[-1] == pytest.approx((2.0, 0.0, 0.0))
    # A vehicle at 0.7 of the ego's pace: the ego 50 m from the gate at 10 m/s, the vehicle 40 m from its own place
    # (5 m further back than 0.7 × 50): 7 m/s + 0.5 × 5 = 9.5 m/s.
    fake.params.update({"sf_t0_elapsed": -1e6, "sf_ego_to_gate_m": 50.0, "sf_ego_speed_mps": 10.0})
    moto = fake.Actor(x=10.0, speed=9.5, z_speed=0.0)
    follower = control(moto, {"sync_ratio": "0.7", "sync_x": "50", "sync_y": "0"})
    follower._target_speed = 2.7
    follower.run_step()  # no route yet: the ego's pace only
    assert follower._planned == pytest.approx(7.0)
    follower.update_waypoints([fake.Transform(x, 0.0) for x in (0.0, 30.0, 60.0)])
    follower.run_step()
    assert follower._planned == pytest.approx(9.5)
    # Past the gate: its own SpeedActions (a target of 2.7 m/s) from then on.
    fake.params["sf_t0_elapsed"] = 0.1
    follower.run_step()
    assert follower._planned == pytest.approx(2.7)


def test_the_gate_starts_the_timeline_only_when_the_ego_passes_it_at_the_prompts_speed(monkeypatch) -> None:
    fake = FakeRunner(monkeypatch)
    gate = fake.load("scenario_forge_ads_gate").ScenarioForgeAdsGate
    args = {"gate_x": "100", "gate_y": "0", "gate_yaw": "0", "gate_speed": "13.89", "gate_tolerance": "1.39",
            "inner_module": "simple_vehicle_control", "inner_max_deceleration": "8.0"}
    ego = fake.Actor(x=0.0, speed=0.0, z_speed=0.0)
    control = gate(ego, args)
    ads = fake.inner[-1]
    assert (ads.module, ads.args) == ("simple_vehicle_control", {"max_deceleration": "8.0"})
    assert fake.params == {"sf_t0_elapsed": -1e6, "sf_ego_to_gate_m": 100.0, "sf_ego_speed_mps": 0.0}
    control.update_target_speed(13.89)
    assert ads.speeds == [13.89]
    ego.location.x, ego.velocity.x, fake.clock["t"] = 90.0, 13.5, 10.0
    control.run_step()
    assert fake.params["sf_t0_elapsed"] == -1e6 and fake.params["sf_ego_to_gate_m"] == 10.0 and ads.steps == 1
    # 1.35 m past the line at 13.5 m/s: it was crossed 0.1 s ago.
    ego.location.x, fake.clock["t"] = 101.35, 10.8
    control.run_step()
    assert fake.params["sf_t0_elapsed"] == pytest.approx(0.1)
    # Too slow at the line: the timeline never starts.
    late = fake.Actor(x=0.0, speed=0.0, z_speed=0.0)
    control = gate(late, args)
    late.location.x, late.velocity.x = 100.5, 9.0
    control.run_step()
    late.location.x, fake.clock["t"] = 150.0, 20.0
    control.run_step()
    assert fake.params["sf_t0_elapsed"] == -1e6


def test_distances_to_the_gate_run_along_the_route_round_a_bend() -> None:
    from scenario_forge_bridge.scenario_forge_route import Ruler

    # 30 m east, then 40 m north to the gate: from the start 70 m to drive, though the gate is 50 m away in a line.
    ruler = Ruler([(0, 0), (30, 0), (30, 40)], (30, 40))
    assert ruler.to_mark(0, 0) == pytest.approx(70.0)
    assert ruler.to_mark(30.4, 10) == pytest.approx(30.0)  # beside the lane: the nearest point of the route
    assert ruler.to_mark(30, 45) == pytest.approx(-5.0)  # past the gate, the last segment goes on
    assert Ruler([(0, 0), (10, 0)], (5, 0)).to_mark(-2, 0) == pytest.approx(7.0)  # before the start, likewise


def test_the_gate_measures_along_the_route_it_is_given(monkeypatch) -> None:
    fake = FakeRunner(monkeypatch)
    gate = fake.load("scenario_forge_ads_gate").ScenarioForgeAdsGate
    ego = fake.Actor(x=0.0, speed=0.0, z_speed=0.0)
    control = gate(ego, {"gate_x": "30", "gate_y": "40", "gate_yaw": "90", "gate_speed": "10", "gate_tolerance": "1",
                         "inner_module": "x"})
    control.update_waypoints([fake.Transform(0, 0), fake.Transform(30, 0), fake.Transform(30, 40)])
    control.run_step()
    assert fake.params["sf_ego_to_gate_m"] == pytest.approx(70.0)
