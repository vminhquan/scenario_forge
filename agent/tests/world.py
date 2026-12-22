"""Một CARLA snapshot tổng hợp nhỏ dùng cho test.

Road 0 (150 m) nối tiếp vào road 1 (300 m), và road 1 vào road 2 (200 m), dọc theo +x. Mỗi road có hai lane chạy dọc +x
(lane -1 gần vạch giữa nhất, lane -2 bên phải nó, tức y lớn hơn trong hệ tay trái của CARLA) và một lane chạy chiều
ngược lại (lane 1). Ngoài các lane chạy xe: một parking lane 2.5 m bên phải lane -2, một vỉa hè bên phải lane 1 (bên kia
vạch giữa, nhìn từ lane -1/-2: là mép trái). Waypoint cách nhau 2 m kèm neighbour, và topology nối các road.
Ngoài ra, road 10 (150 m) chạy vào junction 50 (road 11, 20 m, một ngã tư) rồi tiếp vào road 12 (100 m).
`single_lane=True` chỉ giữ lane -1 và 1: không có neighbour cùng chiều ở đâu cả.
"""

from __future__ import annotations

from app.catalog.models import SelectedSnapshot

LANE_Y = {-1: 1.75, -2: 5.25, 1: -1.75}
# road -> (x tại s=0, chiều dài, độ lệch y, junction id)
ROADS = {0: (-150.0, 150.0, 0.0, None), 1: (0.0, 300.0, 0.0, None), 2: (300.0, 200.0, 0.0, None),
         10: (0.0, 150.0, 1000.0, None), 11: (150.0, 20.0, 1000.0, 50), 12: (170.0, 100.0, 1000.0, None)}


# Lane nằm ngoài lane chạy xe ngoài cùng ở một phía: (lane id, loại, bề rộng).
ROADSIDE = {(-2, "right"): (-3, "Parking", 2.5), (1, "right"): (2, "Sidewalk", 2.0)}


def _neighbor(road: int, lane: int, s: float, side: str, lanes) -> dict | None:
    # Trái/phải tính theo chiều chạy của lane.
    order = {-2: {"left": -1}, -1: {"left": 1, "right": -2}, 1: {"left": -1}}
    other = order[lane].get(side)
    if (lane, side) in ROADSIDE and (lane == 1 or -2 in lanes):
        other, kind, width = ROADSIDE[(lane, side)]
        return {"road_id": road, "section_id": 0, "lane_id": other, "s": s, "lane_type": kind, "lane_width": width}
    if other is None or other not in lanes:
        return None
    return {"road_id": road, "section_id": 0, "lane_id": other, "s": s, "lane_type": "Driving"}


def waypoints(lanes=LANE_Y) -> list[dict]:
    points = []
    for road, (x0, length, y0, junction) in ROADS.items():
        for lane, y in lanes.items():
            for step in range(int(length // 2) + 1):
                s = step * 2.0
                points.append({
                    "x": x0 + s, "y": y0 + y, "z": 0.0, "yaw": 0.0 if lane < 0 else 180.0, "road_id": road, "section_id": 0,
                    "lane_id": lane, "s": s, "lane_width": 3.5, "lane_type": "Driving",
                    "is_junction": junction is not None, "junction_id": junction,
                    "left_lane": _neighbor(road, lane, s, "left", lanes), "right_lane": _neighbor(road, lane, s, "right", lanes),
                })
    return points


def snapshot(map_name: str = "Town01", snapshot_id: int = 1, *, presets: list[str] | None = None,
             single_lane: bool = False) -> SelectedSnapshot:
    lanes = {lane: y for lane, y in LANE_Y.items() if not single_lane or lane != -2}
    return SelectedSnapshot.model_validate({
        "ref": {"snapshot_id": snapshot_id, "map_name": map_name, "content_hash": f"{snapshot_id:064x}"},
        "catalog": {
            "format": "scenario-forge.catalog.v2", "carla_version": "0.9.16", "map_name": map_name,
            "vehicles": [
                {"id": "vehicle.tesla.model3", "base_type": "car", "number_of_wheels": 4, "length_m": 4.8, "width_m": 2.1},
                {"id": "vehicle.audi.a2", "base_type": "car", "number_of_wheels": 4},
                {"id": "vehicle.yamaha.yzf", "number_of_wheels": 2},
                {"id": "vehicle.carlamotors.carlacola", "base_type": "truck", "number_of_wheels": 4, "length_m": 5.2,
                 "width_m": 2.6},
                {"id": "vehicle.bh.crossbike", "base_type": "bicycle", "number_of_wheels": 2},
            ],
            "walkers": [{"id": "walker.pedestrian.0001"}, {"id": "walker.pedestrian.0002"}],
            "spawn_points": [{"x": 0, "y": 0}],
            "waypoints": waypoints(lanes),
            "weather_presets": presets if presets is not None else ["Default", "ClearNoon", "HardRainNight", "WetSunset"],
            "topology": [
                {"start": {"road_id": 0, "lane_id": -1, "s": 0}, "end": {"road_id": 1, "lane_id": -1, "s": 0}},
                {"start": {"road_id": 0, "lane_id": -2, "s": 0}, "end": {"road_id": 1, "lane_id": -2, "s": 0}},
                {"start": {"road_id": 1, "lane_id": 1, "s": 300}, "end": {"road_id": 0, "lane_id": 1, "s": 150}},
                {"start": {"road_id": 1, "lane_id": -1, "s": 0}, "end": {"road_id": 2, "lane_id": -1, "s": 0}},
                {"start": {"road_id": 1, "lane_id": -2, "s": 0}, "end": {"road_id": 2, "lane_id": -2, "s": 0}},
                {"start": {"road_id": 2, "lane_id": 1, "s": 200}, "end": {"road_id": 1, "lane_id": 1, "s": 300}},
                *({"start": {"road_id": a, "lane_id": lane, "s": 0}, "end": {"road_id": b, "lane_id": lane, "s": 0}}
                  for a, b in ((10, 11), (11, 12)) for lane in lanes if lane < 0),
            ],
            "junctions": [{"junction_id": 50, "incoming_road_count": 4, "four_way_candidate": True}],
            "cut_in_sites": [],
        },
    })
