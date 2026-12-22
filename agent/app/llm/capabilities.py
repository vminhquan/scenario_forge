"""What the system can build, read from the code: the one source every LLM prompt gets its catalog from.

The system prompts only describe the role, the steps and the output; adding or removing a behaviour, an actor kind or
an action type changes this data, never a prompt.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

from app.scenario.physics import LIMITS
from app.scenario.plan import BEHAVIOURS, MAX_BACKGROUND, ActorKind, Lighting, Road
from app.scenario.spec import ActionSpec

# Where actors can be: the scenario places vehicles on lanes by lane_offset from the ego (simulate, render).
PLACEMENT = ("Every vehicle drives on a driving lane that runs in the same direction as the ego's lane, or is parked at "
             "the roadside; a pedestrian stands at the road edge next to the ego's lane (the near side) and dashes straight across into it; the ego "
             "keeps its lane and drives straight on along its road.")
# What the description may add around the incident, placed by the system (app.scenario.scene), never part of it.
BACKGROUND = ("On request only: up to {n} vehicles parked at the roadside and up to {n} people standing still on the "
              "pavement, along the ego's way. They never move.").format(n=MAX_BACKGROUND)
WeatherCondition = Literal["rain", "fog", "cloudy", "sunny", "wet", "dust"]  # app.scenario.environment.preset
# Everyday words users write for each actor kind and behaviour (Vietnamese and English): a description may use any of
# them, or others meaning the same.
KIND_NAMES = {
    "car": ["ô tô", "ô tô con", "xe con", "xe hơi", "xe 4 bánh", "car", "sedan", "SUV"],
    "van": ["xe van", "xe bán tải", "xe 16 chỗ", "van", "minivan", "pickup"],
    "truck": ["xe tải", "xe container", "xe ben", "truck", "lorry"],
    "bus": ["xe buýt", "xe khách", "bus", "coach"],
    "motorcycle": ["xe máy", "mô tô", "xe mô tô", "xe gắn máy", "motorbike", "motorcycle", "scooter"],
    "bicycle": ["xe đạp", "người đi xe đạp", "bicycle", "bike", "cyclist"],
    "pedestrian": ["người đi bộ", "người đi đường", "người qua đường", "trẻ em", "em bé", "học sinh", "cụ già",
                   "pedestrian", "child", "walker"],
}
BEHAVIOUR_NAMES = {
    "cut_in": ["tạt đầu", "chèn làn", "cắt đầu", "cắt mặt", "chuyển làn ngay trước", "cuts in", "merges in front"],
    "cut_in_brake": ["tạt đầu rồi phanh", "chèn làn rồi phanh gấp", "cuts in and brakes"],
    "overtake_cut_in": ["vượt lên rồi tạt đầu", "vượt rồi chèn làn", "overtakes and cuts in"],
    "occluded_cut_in": ["bị che khuất rồi lao ra", "khuất sau xe lớn rồi chuyển làn", "hidden behind a truck cuts in"],
    "weaving": ["lạng lách", "đánh võng", "luồn lách", "chạy zig-zag", "weaves", "swerves in and out"],
    "sudden_brake": ["phanh gấp", "phanh đột ngột", "dừng đột ngột", "thắng gấp", "brakes hard", "emergency stop"],
    "slow_vehicle": ["chạy chậm", "chạy rất chậm", "slow vehicle", "crawls"],
    "stopped_vehicle": ["đỗ giữa làn", "dừng giữa làn", "chết máy", "đỗ hỏng", "parked", "broken down", "stalled"],
    "cut_out_reveal": ["chuyển làn để lộ ra", "né sang làn khác để lộ", "cuts out and reveals"],
    "pedestrian_crossing": ["băng qua đường", "sang đường", "qua đường", "lao ra đường", "chạy qua đường", "crosses the road",
                            "runs into the road"],
    "occluded_pedestrian": ["lao ra từ sau xe đỗ", "chạy ra từ sau ô tô đỗ", "bị xe đỗ che khuất", "khuất sau xe đỗ",
                            "steps out from behind a parked car"],
}


def capabilities() -> dict[str, Any]:
    return {
        "placement": PLACEMENT,
        "background": BACKGROUND,
        "actor_kinds": {kind: {"also_called": KIND_NAMES[kind]} for kind in get_args(ActorKind)},
        "actor_actions": list(get_args(ActionSpec.model_fields["type"].annotation)),
        "behaviours": {key: {"label": info.label, "also_called": BEHAVIOUR_NAMES[key], "how": info.recipe,
                             "needs_adjacent_lane": info.adjacent_lane}
                       for key, info in BEHAVIOURS.items()},
        "roads": list(get_args(Road)),
        "lighting": list(get_args(Lighting)),
        "weather_conditions": list(get_args(WeatherCondition)),
        "actor_limits": {kind: {"max_speed_kmh": item.max_speed_kmh, "max_decel_mps2": item.max_decel_mps2}
                         for kind, item in LIMITS.items()},
    }
