"""Giới hạn vật lý của từng loại người tham gia giao thông, và kích thước khi catalog không ghi.

Đây là giới hạn của phương tiện, không phải kịch bản: mọi kịch bản LLM soạn đều được kiểm tra theo cùng bảng này.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.catalog.models import Blueprint, CatalogV1

LANE_WIDTH_M = 3.5
MOTORCYCLE_ID_HINTS = ("motorcycle", "yamaha", "kawasaki", "vespa", "harley-davidson")


@dataclass(frozen=True)
class Limits:
    max_speed_kmh: float
    max_accel_mps2: float
    max_decel_mps2: float
    # Tốc độ ngang khi đổi lane; đổi lane 3.5 m mất ít nhất 3.5 / giá trị này.
    max_lateral_mps: float
    length_m: float
    width_m: float
    height_m: float
    category: str  # OpenSCENARIO vehicleCategory


LIMITS: dict[str, Limits] = {
    "car": Limits(130, 4.0, 9.0, 2.0, 4.5, 1.9, 1.5, "car"),
    "van": Limits(110, 3.0, 8.0, 1.6, 5.0, 2.0, 2.0, "van"),
    "truck": Limits(100, 2.0, 6.0, 1.2, 8.0, 2.5, 3.2, "truck"),
    "bus": Limits(90, 1.5, 6.0, 1.2, 11.0, 2.6, 3.2, "bus"),
    "motorcycle": Limits(120, 5.0, 8.0, 2.5, 2.2, 0.8, 1.5, "motorbike"),
    "bicycle": Limits(35, 1.5, 4.0, 1.0, 1.8, 0.6, 1.7, "bicycle"),
    # Từ đi bộ đến chạy (không đổi lane).
    "pedestrian": Limits(15, 8.0, 8.0, 1.5, 0.5, 0.5, 1.8, "pedestrian"),
}
# Walker của CARLA khi được đặt tốc độ mới sẽ tăng tốc với gia tốc xấp xỉ giá trị này, bất kể kịch bản yêu cầu gì
# (đo trên trace CARLA 0.9.16: 0 lên 10 km/h trong khoảng 0.6 s, nên nó đi được 1.9-2.0 m trong giây đầu).
WALKER_ACCEL_MPS2 = 4.5


def kind_of(blueprint: Blueprint) -> str | None:
    """car, van, truck, bus, motorcycle, bicycle, pedestrian; None nếu không rõ loại của blueprint."""
    if blueprint.id.startswith("walker."):
        return "pedestrian"
    base_type = (blueprint.base_type or "").lower()
    if base_type in LIMITS:
        return base_type
    if not base_type and blueprint.number_of_wheels == 2:
        return "motorcycle" if any(hint in blueprint.id.lower() for hint in MOTORCYCLE_ID_HINTS) else "bicycle"
    if not base_type and blueprint.number_of_wheels == 4:
        return "car"
    return None


def blueprints(catalog: CatalogV1) -> dict[str, Blueprint]:
    """Mọi người tham gia giao thông trong catalog, gồm xe và walker, theo blueprint id."""
    return {item.id: item for item in [*catalog.vehicles, *catalog.walkers]}


def size(blueprint: Blueprint, kind: str) -> tuple[float, float, float]:
    """(length, width, height) lấy từ bounding box trong catalog, nếu không có thì dùng kích thước điển hình của loại."""
    extra = blueprint.model_extra or {}
    limits = LIMITS[kind]
    return (float(extra.get("length_m") or limits.length_m), float(extra.get("width_m") or limits.width_m),
            float(extra.get("height_m") or limits.height_m))
