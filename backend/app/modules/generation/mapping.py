"""Ánh xạ kết quả của Agent sang 5 trường bắt buộc của test case. Chỉ gồm hàm thuần, không I/O.

Các giá trị chỉ là gợi ý: người tạo xem lại và có thể sửa trước khi lưu DRAFT.
"""
from __future__ import annotations

from typing import Any

from app.shared.infrastructure.models import DangerLevel

# actor_type của ScenarioIR -> bộ từ vựng adversary_type mà các test case hiện có dùng (docs/14).
ADVERSARY_TYPES = {"car": "car", "motorcycle": "motorcycle", "bicycle": "cyclist", "pedestrian": "pedestrian", "truck": "truck",
                   "van": "car", "bus": "truck"}

# weighted_threat (0..1, điểm đe dọa 5D của ScenGE) -> danger level. Các ngưỡng chỉ là điểm khởi đầu,
# chọn theo độ phân tán của các kịch bản đã sinh, không phải chuẩn đã hiệu chỉnh.
DANGER_THRESHOLDS: tuple[tuple[float, DangerLevel], ...] = (
    (0.30, DangerLevel.LOW),
    (0.45, DangerLevel.MEDIUM),
    (0.60, DangerLevel.HIGH),
)
DANGER_ORDER = [DangerLevel.LOW, DangerLevel.MEDIUM, DangerLevel.HIGH, DangerLevel.CRITICAL]


def primary_actor(ir: dict[str, Any]) -> dict[str, Any]:
    actors = ir.get("actors") or [{}]
    return next((actor for actor in actors if actor.get("trigger")), actors[0])


def adversary_type(ir: dict[str, Any]) -> str:
    actor_type = str(primary_actor(ir).get("actor_type", "car"))
    return ADVERSARY_TYPES.get(actor_type, actor_type)


# Mưa sau khi trời tối giữ cả hai thông tin bằng cách dùng tên preset CARLA (environment_constraints làm chiều ngược lại).
WET_AFTER_DARK = {("rain", "night"): "MidRainyNight", ("heavy_rain", "night"): "HardRainNight",
                  ("rain", "dusk"): "MidRainSunset", ("heavy_rain", "dusk"): "HardRainSunset"}


def environment_code(ir: dict[str, Any]) -> str:
    weather = str(ir.get("weather", "clear"))
    hour = int(ir.get("time_of_day_hour", 12))
    light = "night" if (hour >= 19 or hour < 6) else "dusk" if hour >= 17 else "day"
    if weather == "clear" and light != "day":
        return light
    return WET_AFTER_DARK.get((weather, light), weather)


def danger_level(threat_score: dict[str, Any], scenario_ir: dict[str, Any]) -> DangerLevel:
    threat = float(threat_score.get("weighted_threat", 0.0))
    level = next((value for limit, value in DANGER_THRESHOLDS if threat < limit), DangerLevel.CRITICAL)
    expected = ((scenario_ir.get("expected_outcome") or {}).get("expected_verdict")) or ""
    if expected == "COLLISION_EXPECTED" and DANGER_ORDER.index(level) < DANGER_ORDER.index(DangerLevel.HIGH):
        level = DangerLevel.HIGH
    return level


def suggested_metadata(result: dict[str, Any]) -> dict[str, Any]:
    ir = result["scenario_ir"]
    grounding = result.get("grounding") or {}
    tags = ["ai-generated", str(ir.get("ego", {}).get("road_type", "")).replace("_", "-")]
    trigger = primary_actor(ir).get("trigger")
    if trigger:
        tags.append(str(trigger).replace("_", "-"))
    return {
        "map_code": grounding.get("map_name") or ir.get("map_name"),
        "ego_vehicle_code": (grounding.get("ego") or {}).get("blueprint", "vehicle.tesla.model3"),
        "adversary_type": adversary_type(ir),
        # Preset CARLA thực sự đã dùng (cũng là một environment code chọn được), nếu không có thì dùng nhãn thời tiết thô.
        "environment_code": ir.get("weather_preset") or environment_code(ir),
        # Mức agent đo từ t_avail nếu có, nếu không thì dùng ước lượng từ threat score.
        "danger_level": ((result.get("danger") or {}).get("level")
                         or danger_level(result.get("threat_score") or {}, ir).value),
        "tag_names": [tag for tag in tags if tag],
    }


# ---------------------------------------------------------------- metadata -> ràng buộc cho Agent
# Chiều ngược lại: 5 metadata người tạo chọn ở /test-cases/new trở thành ràng buộc sinh
# cho adapter của Backend; agent kiểm tra loại actor đã khóa.
ACTOR_FROM_ADVERSARY = {
    "pedestrian": "pedestrian", "motorcycle": "motorcycle", "cyclist": "bicycle",
    "car": "car", "van": "car", "truck": "truck", "bus": "truck",
}
STANDARD_ENVIRONMENTS = {
    "clear": ("clear", 12), "rain": ("rain", 14), "heavy_rain": ("heavy_rain", 14),
    "fog": ("fog", 10), "night": ("night", 22), "dusk": ("dusk", 18),
}


def environment_constraints(code: str) -> tuple[str, int]:
    """Code chuẩn, hoặc preset CARLA như HardRainNight / WetCloudySunset -> (weather, hour)."""
    if code in STANDARD_ENVIRONMENTS:
        return STANDARD_ENVIRONMENTS[code]
    hour = 22 if "Night" in code else 18 if "Sunset" in code else 14
    if "HardRain" in code:
        weather = "heavy_rain"
    elif "Rain" in code:
        weather = "rain"
    elif "DustStorm" in code:
        weather = "fog"  # preset hạn chế tầm nhìn gần nhất mà Agent biết
    elif hour == 22:
        weather = "night"
    elif hour == 18:
        weather = "dusk"
    else:
        weather = "clear"
    return weather, hour


def metadata_constraints(
    *, ego_vehicle_code: str | None, adversary_type: str | None, environment_code: str | None
) -> dict[str, Any]:
    """Ràng buộc cho các giá trị người dùng đã chọn; phần bỏ trống vẫn do Agent chọn."""
    constraints: dict[str, Any] = {}
    if environment_code:
        constraints["weather"], constraints["time_of_day_hour"] = environment_constraints(environment_code)
    if ego_vehicle_code:
        constraints["ego_blueprint"] = ego_vehicle_code
    if adversary_type in ACTOR_FROM_ADVERSARY:
        constraints["actor_type"] = ACTOR_FROM_ADVERSARY[adversary_type]
    return constraints
