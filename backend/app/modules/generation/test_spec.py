"""Đặc tả kiểm thử của một test case được sinh, theo khuôn ISO 34505:2025. Chỉ gồm hàm thuần, không I/O.

Trong chuẩn đó, một test case gồm đầu vào, các bước, nền tảng và kết quả mong đợi (pass/fail) cho một test objective.
XOSC chứa đầu vào và các bước; phần này bổ sung những gì planner LLM đọc từ prompt (objective, test scenario),
quy tắc pass/fail cố định dùng để chấm các run (bridge/verdict.py), nền tảng mà case được dựng cho (CARLA + map OpenDRIVE)
và các scenario tag (ISO 34504).
"""
from __future__ import annotations

import re
from typing import Any

from app.shared.infrastructure.models import CatalogSource

SPEC_VERSION = "iso34505-v2"
STANDARD = "ISO 34505:2025"

# Verdict của mọi run (Bridge runner.judge, bridge/verdict.py): một quy tắc cho mọi case, không do LLM chọn.
PASS_CRITERIA = {
    "pass": "Xử lý được: ego không va chạm",
    "fail": "Không xử lý được: ego va chạm tác nhân gây sự cố",
    "invalid": ("Không hợp lệ: ego va chạm vật khác trước, va chạm trước khi sự cố bắt đầu, kịch bản kết thúc trước "
                "khi sự cố bắt đầu, hoặc lúc sự cố bắt đầu tốc độ/khoảng cách lệch khỏi kế hoạch"),
    "metric": "Va chạm đầu tiên của ego (cảm biến va chạm CARLA)",
}

# Các trường CasePlan mô tả test scenario (objective và các trường quản lý được để riêng).
SCENARIO_FIELDS = ("map_name", "title", "behaviour", "critical_actor_kind", "supporting_actor_kinds", "side", "road",
                   "ego_speed_kmh", "hazard_gap_m", "critical_speed_kmh", "parked_vehicles", "bystanders",
                   "weather_preset", "lighting", "details", "speed_band")

# Nguồn của phiên bản CARLA: máy dùng chung (dữ liệu DEFAULT) hoặc CARLA mà dữ liệu được đồng bộ từ đó.
CARLA_SOURCES = {CatalogSource.DEFAULT: "SHARED", CatalogSource.WORKER: "BRIDGE", CatalogSource.IMPORT: "IMPORT"}

_HEADER = re.compile(r"<header\b[^>]*>", re.IGNORECASE)


def opendrive_info(opendrive_xml: str | None, opendrive_hash: str | None) -> dict[str, Any] | None:
    """Phiên bản định dạng (header revMajor.revMinor) và content hash của OpenDRIVE của map; None khi không có OpenDRIVE."""
    if not opendrive_xml and not opendrive_hash:
        return None
    version = None
    header = _HEADER.search(opendrive_xml or "")
    if header:
        major = re.search(r'revMajor="(\d+)"', header.group(0))
        minor = re.search(r'revMinor="(\d+)"', header.group(0))
        if major and minor:
            version = f"{major.group(1)}.{minor.group(1)}"
    return {"format": "ASAM OpenDRIVE", "version": version, "hash": opendrive_hash}


def platform(source: CatalogSource, carla_version: str, shared_carla_version: str,
             opendrive: dict[str, Any] | None = None) -> dict[str, Any]:
    """Dữ liệu DEFAULT chạy trên máy CARLA dùng chung; dữ liệu đồng bộ mang phiên bản mà Bridge của nó báo về."""
    return {
        "type": "SIMULATION",
        "simulator": "CARLA",
        "carla_version": shared_carla_version if source is CatalogSource.DEFAULT else carla_version,
        "carla_source": CARLA_SOURCES[source],
        "scenario_format": "ASAM OpenSCENARIO 1.0",
        "runner": "CARLA ScenarioRunner",
        "opendrive": opendrive,
    }


def scenario_tags(case_plan: dict[str, Any] | None, cell: dict[str, str]) -> list[dict[str, str]]:
    """Tag kiểu ISO 34504 (meta-attribute) theo các nhóm, suy ra từ case, không bao giờ do LLM chọn.

    Tên tag là từ vựng của hệ thống này, được nhóm theo cách chuẩn nhóm; đó không phải danh sách riêng của chuẩn."""
    plan = case_plan or {}
    tags: list[tuple[str, str, str]] = []
    if plan.get("behaviour"):
        tags.append(("dynamic", "critical_behaviour", plan["behaviour"]))
    if plan.get("critical_actor_kind"):
        tags.append(("dynamic", "critical_actor", plan["critical_actor_kind"]))
    tags += [("dynamic", "supporting_actor", kind) for kind in plan.get("supporting_actor_kinds") or []]
    if plan:
        tags.append(("dynamic", "ego_behaviour", "lane_following"))
    if plan.get("side"):
        tags.append(("dynamic", "critical_side", plan["side"]))
    if plan.get("road"):
        tags.append(("scenery", "road", plan["road"]))
    tags.append(("environment", "weather", cell["weather"]))
    tags.append(("environment", "lighting", cell["lighting"]))
    objective = plan.get("objective") or {}
    if objective.get("category"):
        tags.append(("scenario", "objective_category", objective["category"]))
    return [{"group": group, "key": key, "value": value} for group, key, value in tags]


def build_test_spec(case_plan: dict[str, Any] | None, test_platform: dict[str, Any], cell: dict[str, str]) -> dict[str, Any]:
    """Spec được lưu trong scenario_input.test_spec; objective và test_scenario là None khi không có khung của planner."""
    plan = case_plan or {}
    return {
        "spec_version": SPEC_VERSION,
        "standard": STANDARD,
        "objective": plan.get("objective"),
        "test_scenario": {name: plan.get(name) for name in SCENARIO_FIELDS} if plan else None,
        "pass_criteria": PASS_CRITERIA,
        "platform": test_platform,
        "tags_iso34504": scenario_tags(case_plan, cell),
    }
