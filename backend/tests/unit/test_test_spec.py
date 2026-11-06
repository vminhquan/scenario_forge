from types import SimpleNamespace

from app.modules.generation.test_spec import (
    PASS_CRITERIA, SPEC_VERSION, build_test_spec, opendrive_info, platform, scenario_tags,
)
from app.modules.odd.service import ROAD_CATEGORIES
from app.modules.report.service import standards_summary
from app.modules.testcase.service import case_response
from app.shared.infrastructure.models import CatalogSource

OBJECTIVE = {"category": "SOTIF", "statement": "Kiểm tra ego phanh kịp khi xe máy tạt đầu", "odd_position": "BOUNDARY",
             "requirement_ref": None}
CELL = {"road_type": "straight", "weather": "heavy_rain", "lighting": "night", "adversary_type": "motorcycle"}
CASE_PLAN = {"case_no": 2, "map_name": "Town04", "title": "Xe máy tạt đầu", "behaviour": "cut_in",
             "critical_actor_kind": "motorcycle", "supporting_actor_kinds": [], "side": "left", "road": "straight",
             "ego_speed_kmh": 60, "weather_preset": "HardRainNight", "lighting": "night", "expected": "near_miss",
             "details": "", "objective": OBJECTIVE}


def test_default_data_runs_on_the_shared_machine_and_synced_data_on_its_bridge_version() -> None:
    shared = platform(CatalogSource.DEFAULT, "0.9.16", "0.9.15")
    assert shared["carla_version"] == "0.9.15" and shared["carla_source"] == "SHARED"
    bridge = platform(CatalogSource.WORKER, "0.9.16", "0.9.15")
    assert bridge["carla_version"] == "0.9.16" and bridge["carla_source"] == "BRIDGE"
    assert platform(CatalogSource.IMPORT, "0.9.14", "0.9.15")["carla_version"] == "0.9.14"
    assert shared["scenario_format"] == "ASAM OpenSCENARIO 1.0" and shared["type"] == "SIMULATION"


def test_the_spec_keeps_the_planner_frame_and_the_fixed_pass_fail_rule() -> None:
    spec = build_test_spec(CASE_PLAN, platform(CatalogSource.DEFAULT, "0.9.15", "0.9.15"), CELL)
    assert spec["spec_version"] == SPEC_VERSION and spec["standard"] == "ISO 34505:2025"
    assert spec["objective"] == OBJECTIVE
    assert spec["test_scenario"]["behaviour"] == "cut_in" and "objective" not in spec["test_scenario"]
    assert "case_no" not in spec["test_scenario"]
    assert spec["pass_criteria"] == PASS_CRITERIA and PASS_CRITERIA["metric"] == "CollisionTest"
    assert "odd_iso34503" not in spec and spec["objective"]["odd_position"] == "BOUNDARY"  # the planner's estimate


def test_without_a_planner_frame_only_the_rule_and_platform_are_known() -> None:
    spec = build_test_spec(None, platform(CatalogSource.WORKER, "0.9.16", "0.9.15"), CELL)
    assert spec["objective"] is None and spec["test_scenario"] is None
    assert spec["pass_criteria"] == PASS_CRITERIA and spec["platform"]["carla_version"] == "0.9.16"


def _case(scenario_input: dict, snapshot_id: int | None = 7) -> SimpleNamespace:
    return SimpleNamespace(
        id=1, case_key="TC-1", title="t", description=None, status="PENDING", map_code="Town04", ego_vehicle_code="e",
        adversary_type="motorcycle", environment_code="clear", danger_level="HIGH", scenario_input=scenario_input,
        xosc_artifact_id=None, xosc_sha256=None, catalog_snapshot_id=snapshot_id, revision=1, config_sha256="x",
        created_by=1, last_edited_by=None, last_edited_at=None, decided_by=None, decided_at=None, discarded_at=None,
        locked_at=None, archived_at=None, created_at="2026-10-18T00:00:00Z", updated_at="2026-10-18T00:00:00Z", tags=[],
        builder_session_id=None, builder_variant_no=None,
    )


def test_a_case_shows_its_saved_platform_else_the_one_of_its_carla_data() -> None:
    saved = platform(CatalogSource.WORKER, "0.9.16", "0.9.15")
    derived = {7: platform(CatalogSource.DEFAULT, "0.9.16", "0.9.15")}
    assert case_response(_case({"test_spec": {"platform": saved}}), platforms=derived).platform == saved
    assert case_response(_case({}), platforms=derived).platform["carla_version"] == "0.9.15"
    assert case_response(_case({}, snapshot_id=None), platforms=derived).platform is None


def test_scenario_tags_follow_the_iso_34504_groups() -> None:
    tags = {(tag["group"], tag["key"], tag["value"]) for tag in scenario_tags(CASE_PLAN, CELL)}
    assert {("dynamic", "critical_behaviour", "cut_in"), ("dynamic", "critical_actor", "motorcycle"),
            ("dynamic", "ego_behaviour", "lane_following"), ("dynamic", "critical_side", "left"),
            ("scenery", "road", "straight"), ("environment", "weather", "heavy_rain"), ("environment", "lighting", "night"),
            ("scenario", "expected_outcome", "near_miss"), ("scenario", "objective_category", "SOTIF")} <= tags
    assert {tag["group"] for tag in scenario_tags(None, CELL)} == {"environment"}


def test_opendrive_version_and_hash_are_kept() -> None:
    xml = '<?xml version="1.0"?><OpenDRIVE><header revMinor="4" name="Town04" revMajor="1"/></OpenDRIVE>'
    assert opendrive_info(xml, "ab" * 32) == {"format": "ASAM OpenDRIVE", "version": "1.4", "hash": "ab" * 32}
    assert opendrive_info(None, None) is None
    assert opendrive_info(None, "cd" * 32)["version"] is None
    assert platform(CatalogSource.WORKER, "0.9.16", "0.9.15", opendrive_info(xml, None))["opendrive"]["version"] == "1.4"


def test_agent2_roads_count_in_the_odd_coverage() -> None:
    assert [ROAD_CATEGORIES[road] for road in ("straight", "curve", "junction_approach", "intersection_4way_approach")] == [
        "straight", "curve", "intersection", "intersection"]


def test_the_report_counts_cases_by_tag() -> None:
    spec = build_test_spec(CASE_PLAN, platform(CatalogSource.DEFAULT, "0.9.15", "0.9.15"), CELL)
    summary = standards_summary([spec, spec, None])
    assert summary["cases_with_spec"] == 2 and "odd_positions" not in summary
    assert summary["tags_iso34504"]["dynamic"]["critical_behaviour"] == {"cut_in": 2}
