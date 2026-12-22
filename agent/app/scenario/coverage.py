"""Các test case của một session, do code chọn: một bảng pairwise trên những gì mô tả còn để ngỏ.

Các factor: family (map, behaviour, loại critical actor), thời tiết (điều kiện của preset CARLA), ánh sáng, dải tốc độ
ego và mức khó. Những gì mô tả nêu (ngữ cảnh được trích dẫn) hoặc form chọn sẽ thu hẹp factor về các giá trị đó.
Phần còn lại được phủ theo cặp: mọi cặp giá trị của hai factor bất kỳ gặp nhau trong ít nhất một case. Các case được
nhóm theo family. Case đầu tiên của family là anchor: case mà LLM soạn.

Dải tốc độ là các tỉ lệ của giới hạn tốc độ OpenDRIVE tại nơi ego xuất phát (không có giới hạn: dùng các khoảng km/h
cố định). Tốc độ mà mô tả nêu sẽ giữ mọi case ở đúng tốc độ đó. Khoảng cách, tốc độ của actor mà mô tả nêu, và
background mà mô tả yêu cầu (xe đỗ, người đứng xung quanh) cũng vậy.
"""

from __future__ import annotations

import itertools
import random
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.catalog.models import CatalogV1, SelectedSnapshot
from app.scenario.environment import preset
from app.scenario.lanes import LaneGraph
from app.scenario.physics import LIMITS, kind_of
from app.scenario.plan import (
    ADVERSARY_KINDS, BEHAVIOURS, MAX_BACKGROUND, OCCLUDER_KINDS, PEDESTRIAN_BEHAVIOURS, CaseObjective, CasePlan, behaviour_tags,
    environment_matches, has_location,
)

SPEED_BANDS = {"slow": (0.5, 0.7), "legal": (0.9, 1.0), "over": (1.1, 1.2)}
NO_LIMIT_KMH = {"slow": (30.0, 45.0), "legal": (50.0, 70.0), "over": (80.0, 110.0)}
LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
DEFAULT_LEVELS = ["HIGH"]
LARGE_KINDS = ("truck", "bus", "van")

# Từ tiếng Việt dùng trong tiêu đề case (người dùng đọc chúng).
KIND_VI = {"car": "Ô tô", "van": "Xe van", "truck": "Xe tải", "bus": "Xe buýt", "motorcycle": "Xe máy", "bicycle": "Xe đạp",
           "pedestrian": "Người đi bộ"}
BEHAVIOUR_VI = {"cut_in": "tạt đầu", "cut_in_brake": "tạt đầu rồi phanh gấp", "overtake_cut_in": "vượt rồi tạt đầu",
                "occluded_cut_in": "bị che khuất lao ra", "weaving": "lạng lách", "sudden_brake": "phía trước phanh gấp",
                "slow_vehicle": "phía trước chạy chậm", "stopped_vehicle": "dừng giữa làn",
                "cut_out_reveal": "lộ ra sau xe đổi làn", "pedestrian_crossing": "băng qua đường",
                "occluded_pedestrian": "lao ra từ sau xe đỗ"}
LIGHTING_VI = {"day": "ban ngày", "sunset": "hoàng hôn", "night": "ban đêm"}
WEATHER_VI = {"sunny": "nắng", "cloudy": "nhiều mây", "wet": "đường ướt", "rain": "mưa", "fog": "sương mù", "dust": "bão bụi"}
BAND_VI = {"slow": "chậm", "legal": "đúng tốc độ", "over": "quá tốc độ", "stated": "tốc độ theo mô tả"}
LEVEL_VI = {"LOW": "Trung bình", "MEDIUM": "Khó", "HIGH": "Rất khó", "CRITICAL": "Vượt người lái"}


@dataclass(frozen=True)
class Family:
    map_name: str
    behaviour: str
    actor_kind: str


def pairwise(factors: dict[str, list[Any]], valid: Callable[[dict[str, Any]], bool], seed: int) -> list[dict[str, Any]]:
    """Các hàng (mỗi factor một giá trị, đều `valid`) chứa mọi cặp giá trị có xuất hiện trong một hàng hợp lệ nào đó.

    Tham lam: mỗi bước lấy hàng hợp lệ phủ được nhiều cặp chưa phủ nhất; khi hoà thì theo thứ tự đã xáo bằng seed."""
    names = list(factors)
    rows = [dict(zip(names, values, strict=True)) for values in itertools.product(*factors.values())]
    rows = [row for row in rows if valid(row)]
    random.Random(seed).shuffle(rows)

    def pairs(row: dict[str, Any]) -> set[tuple]:
        return {((a, row[a]), (b, row[b])) for a, b in itertools.combinations(names, 2)}

    uncovered = set().union(*map(pairs, rows)) if rows else set()
    table: list[dict[str, Any]] = []
    while uncovered:
        best = max(rows, key=lambda row: len(pairs(row) & uncovered))
        table.append(best)
        uncovered -= pairs(best)
    return table or rows[:1]


def reference_limit(catalog: CatalogV1) -> float | None:
    """Giới hạn tốc độ OpenDRIVE phổ biến nhất của map; None khi map không đặt giới hạn nào."""
    found = Counter(item.max_kmh for item in catalog.road_speeds or [])
    return found.most_common(1)[0][0] if found else None


def speed_range(band: str, limit_kmh: float | None, stated_kmh: float | None = None) -> tuple[float, float]:
    if band == "stated":
        return stated_kmh, stated_kmh
    if limit_kmh is None:
        return NO_LIMIT_KMH[band]
    low, high = SPEED_BANDS[band]
    top = LIMITS["car"].max_speed_kmh
    return round(min(low * limit_kmh, top), 1), round(min(high * limit_kmh, top), 1)


def weather_groups(presets: list[str]) -> dict[str, list[str]]:
    """Các preset nhóm theo điều kiện thời tiết (không tính ánh sáng): "rain+wet" -> [...]."""
    groups: dict[str, list[str]] = {}
    for name in sorted(presets):
        if (found := preset(name)) is not None:
            groups.setdefault("+".join(sorted(found.conditions)), []).append(name)
    return groups


def _kinds(snapshot: SelectedSnapshot) -> set[str]:
    kinds = {kind for item in snapshot.catalog.vehicles if (kind := kind_of(item)) is not None}
    return kinds | ({"pedestrian"} if snapshot.catalog.walkers else set())


def _supporting(behaviour: str, kinds: set[str], occluder_kinds: list[str] | None = None) -> list[str] | None:
    """Các xe phụ mà behaviour cần (None: map không có loại nào trong số đó). Ưu tiên loại xe mà mô tả nêu để che hoặc
    làm lộ actor nếu được; nếu không thì một xe lớn để che cut-in, còn lại là một ô tô."""
    if behaviour not in OCCLUDER_KINDS:
        return []
    if occluder_kinds:
        wanted = [kind for kind in occluder_kinds if kind in OCCLUDER_KINDS[behaviour]]
    else:
        wanted = list(LARGE_KINDS) if behaviour == "occluded_cut_in" else ["car"]
    return [kind for kind in wanted if kind in kinds][:1] or None


def families(behaviours: list[str], actor_kinds: list[str], snapshots: list[SelectedSnapshot],
             graphs: dict[str, LaneGraph], form: dict[str, dict], road: str | None, side: str | None,
             occluder_kinds: list[str] | None = None) -> list[Family]:
    """Mọi bộ (map, behaviour, loại actor) mà các map dựng được cho mô tả và form này."""
    found = []
    for snapshot in snapshots:
        name = snapshot.ref.map_name
        kinds = _kinds(snapshot)
        ticked = (form.get(name) or {}).get("actor_types") or []
        allowed = set().union(*(ADVERSARY_KINDS.get(code, {code}) for code in ticked)) if ticked else None
        wanted = [kind for kind in (actor_kinds or sorted(allowed or [])) if kind in kinds
                  and (allowed is None or kind in allowed)]
        for behaviour in behaviours:
            adjacent = BEHAVIOURS[behaviour].adjacent_lane
            tags = ({road} if road else set()) | behaviour_tags(behaviour, side)
            if _supporting(behaviour, kinds, occluder_kinds) is None or not has_location(graphs[name], tags, side if adjacent else None):
                continue
            # Người đi bộ chỉ băng qua đường; xe thì không bao giờ.
            found += [Family(name, behaviour, kind) for kind in wanted
                      if (kind == "pedestrian") == (behaviour in PEDESTRIAN_BEHAVIOURS)]
    return found


def cases(*, behaviours: list[str], actor_kinds: list[str], fixed: dict[str, Any], objective_quote: str | None,
          requirement_ref: str | None, snapshots: list[SelectedSnapshot], graphs: dict[str, LaneGraph],
          form: dict[str, dict], levels: list[str] | None, seed: int,
          occluder_kinds: list[str] | None = None) -> list[CasePlan]:
    """Các case của session, đánh số 1..M, nhóm theo family (case đầu tiên là anchor). `fixed` là ngữ cảnh mà mô tả
    nêu; các trích dẫn là trích dẫn đã được xác minh."""
    by_map = {item.ref.map_name: item for item in snapshots}
    groups = {name: weather_groups(list(item.catalog.weather_presets)) for name, item in by_map.items()}
    weathers = sorted({key for found in groups.values() for key in found})
    if "weather" in fixed:
        weathers = [key for key in weathers if set(fixed["weather"]) <= set(key.split("+"))]
    stated = fixed.get("ego_speed_kmh")
    limits = {name: reference_limit(item.catalog) for name, item in by_map.items()}
    factors = {
        "family": families(behaviours, actor_kinds, snapshots, graphs, form, fixed.get("road"),
                           fixed.get("side"), occluder_kinds),
        "weather": weathers,
        "lighting": [fixed["lighting"]] if "lighting" in fixed else ["day", "sunset", "night"],
        "speed_band": ["stated"] if stated is not None else list(SPEED_BANDS),
        # Khoảng cách và tốc độ của actor mà mô tả nêu, cùng với tốc độ ego, đã quyết định sự cố khó tới đâu: một level
        # chọn thêm (của form, hoặc mặc định) có thể nằm ngoài tầm của các con số đó. Khi đó case lấy level mà nó đo
        # được. Nếu tốc độ của actor còn để ngỏ, tốc độ đó vẫn được tinh chỉnh để case đạt level đã chọn.
        "difficulty": [None] if fixed.get("hazard_gap_m") is not None and fixed.get("critical_speed_kmh") is not None
        else [level for level in LEVELS if level in (levels or DEFAULT_LEVELS)],
    }

    def presets_for(row: dict[str, Any]) -> list[str]:
        name = row["family"].map_name
        codes = (form.get(name) or {}).get("environment_codes") or []
        return [item for item in groups[name].get(row["weather"], [])
                if not codes or any(environment_matches(code, item, row["lighting"]) for code in codes)]

    def valid(row: dict[str, Any]) -> bool:
        family = row["family"]
        low, _ = speed_range(row["speed_band"], limits[family.map_name], stated)
        if family.behaviour == "overtake_cut_in" and low >= LIMITS[family.actor_kind].max_speed_kmh - 5:
            return False  # actor không thể vượt ego
        return bool(presets_for(row))

    rows = pairwise(factors, valid, seed) if all(factors.values()) else []
    order = {family: index for index, family in enumerate(factors["family"])}
    rows.sort(key=lambda row: order[row["family"]])
    rng = random.Random(seed)
    plans = []
    for number, row in enumerate(rows, start=1):
        family = row["family"]
        choices = presets_for(row)
        own = [item for item in choices if preset(item).lighting == row["lighting"]]
        weather = rng.choice(own or choices)
        low, high = speed_range(row["speed_band"], limits[family.map_name], stated)
        plans.append(CasePlan(
            case_no=number, map_name=family.map_name, title=title(family, row), behaviour=family.behaviour,
            critical_actor_kind=family.actor_kind,
            supporting_actor_kinds=_supporting(family.behaviour, _kinds(by_map[family.map_name]), occluder_kinds) or [],
            side=fixed.get("side"), road=fixed.get("road"), ego_speed_kmh=round((low + high) / 2, 1),
            weather_preset=weather, lighting=row["lighting"], details="",
            objective=objective(row, objective_quote, requirement_ref),
            speed_band=row["speed_band"], ego_speed_range_kmh=(low, high), difficulty=row["difficulty"],
            hazard_gap_m=fixed.get("hazard_gap_m"), critical_speed_kmh=fixed.get("critical_speed_kmh"),
            **background(fixed),
        ))
    return plans


def background(fixed: dict[str, Any]) -> dict[str, int]:
    """Số xe đỗ và người đứng mà mô tả yêu cầu, mỗi loại không quá MAX_BACKGROUND."""
    return {name: min(max(int(fixed.get(name) or 0), 0), MAX_BACKGROUND) for name in ("parked_vehicles", "bystanders")}


def title(family: Family, row: dict[str, Any]) -> str:
    weather = ", ".join(WEATHER_VI.get(item, item) for item in row["weather"].split("+"))
    return (f"{KIND_VI[family.actor_kind]} {BEHAVIOUR_VI[family.behaviour]} · {weather} · {LIGHTING_VI[row['lighting']]}"
            f" · {BAND_VI[row['speed_band']]} · {LEVEL_VI.get(row['difficulty'], 'độ khó theo mô tả')}")


def objective(row: dict[str, Any], objective_quote: str | None, requirement_ref: str | None) -> CaseObjective:
    """Mục tiêu kiểm thử: lấy của mô tả khi mô tả có nêu. Nằm ở biên ODD khi case khó, chạy nhanh, hoặc thời tiết hay
    ánh sáng kém."""
    family = row["family"]
    statement = objective_quote or (
        f"Kiểm tra ADS tránh được va chạm khi {KIND_VI[family.actor_kind].lower()} {BEHAVIOUR_VI[family.behaviour]}.")
    harsh = (row["difficulty"] in ("HIGH", "CRITICAL") or row["speed_band"] == "over" or row["lighting"] == "night"
             or bool({"rain", "fog", "dust"} & set(row["weather"].split("+"))))
    return CaseObjective(category="SOTIF", statement=statement, odd_position="BOUNDARY" if harsh else "INSIDE",
                         requirement_ref=requirement_ref)
