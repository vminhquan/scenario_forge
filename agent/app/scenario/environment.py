"""Weather preset của CARLA quy ra điều kiện thời tiết, ánh sáng và giờ, cùng hệ số ma sát của mặt đường.

Tên preset là của CARLA; điều kiện và giờ được đọc từ tên (ví dụ HardRainNight: rain, night, 22 h).
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field

FRICTION_BY_SURFACE = {"dry": 1.0, "wet": 0.8, "slippery": 0.6}


@dataclass(frozen=True)
class Preset:
    name: str
    conditions: frozenset[str]
    lighting: str
    hour: float


LIGHTING_HOUR = {"day": 12.0, "sunset": 18.0, "night": 22.0}


class EnvironmentSelection(BaseModel):
    profile_id: str = Field(min_length=1)
    weather_conditions: list[str] = Field(default_factory=list)
    # Preset CARLA khi được dùng nguyên vẹn; None khi ánh sáng của nó đã bị thay (ví dụ DustStorm vào ban đêm).
    weather_preset: str | None = None
    base_preset: str | None = None
    lighting: str | None = None
    time_of_day_hour: float = Field(ge=0, lt=24)
    road_surface: str = Field(min_length=1)
    friction_scale_factor: float = Field(gt=0)


def preset(name: str) -> Preset | None:
    """None cho "Default" (thời tiết sẵn có khi map được nạp) và cho những tên không nói gì về thời tiết."""
    if name == "Default":
        return None
    if name.endswith("Noon") or name == "DustStorm":
        lighting, hour = "day", 12.0
    elif name.endswith("Night"):
        lighting, hour = "night", 22.0
    elif name.endswith("Sunset"):
        lighting, hour = "sunset", 18.0
    else:
        return None
    conditions = set()
    if name.startswith("Clear"):
        conditions.add("sunny")
    if "Rain" in name:
        conditions.add("rain")
    if "Cloudy" in name:
        conditions.add("cloudy")
    if "Wet" in name:
        conditions.add("wet")
    if name == "DustStorm":
        conditions.add("dust")
    if "Fog" in name:
        conditions.add("fog")
    return Preset(name, frozenset(conditions), lighting, hour) if conditions else None


def environment(name: str, surface: str | None, lighting: str | None = None) -> EnvironmentSelection | None:
    """Thời tiết của preset, với ánh sáng của preset hoặc theo `lighting` (XOSC tự đặt thời tiết và giờ trong ngày)."""
    found = preset(name)
    if found is None:
        return None
    surface = surface or ("wet" if found.conditions & {"rain", "wet"} else "dry")
    light = lighting or found.lighting
    kept = light == found.lighting
    return EnvironmentSelection(
        profile_id=f"carla_preset:{found.name}" + ("" if kept else f"@{light}"), weather_conditions=sorted(found.conditions),
        weather_preset=found.name if kept else None, base_preset=found.name, lighting=light,
        time_of_day_hour=found.hour if kept else LIGHTING_HOUR[light], road_surface=surface,
        friction_scale_factor=FRICTION_BY_SURFACE[surface],
    )
