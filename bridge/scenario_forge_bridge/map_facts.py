"""Các thông tin của một map CARLA đã tải, dùng cho catalog.v2.

Gồm luật làn, tốc độ đường, junction, landmark, đèn giao thông, vạch qua đường và topology. Thêm kích thước xe và
giá trị thời tiết, hai thứ không phụ thuộc map.

Chạy cạnh carla_catalog.py trong Python của Simulator Runner (3.8+): chỉ dùng thư viện chuẩn. Mỗi hàm đọc độc lập
và được bọc bởi `guarded`. API nào không có trên phiên bản CARLA của user thì ghi vào `extraction_errors`, thay vì
làm lỗi cả map.
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional

# <speed unit> của OpenDRIVE: m/s khi không ghi.
SPEED_TO_KMH = {"m/s": 3.6, "km/h": 1.0, "mph": 1.609344}
MAX_LANDMARKS = 2000
SPAWN_TRIES = 5
# Thử phanh từng blueprint xe con: từ tốc độ này, phanh hết cỡ trên đoạn thẳng dài ít nhất chừng này, ở sync mode
# với bước này. Xe chưa dừng sau BRAKE_MAX_S thì bỏ qua.
BRAKE_FROM_KMH = 60.0
BRAKE_STRAIGHT_M = 120.0
BRAKE_STEP_S = 0.05
BRAKE_MAX_S = 8.0
BRAKE_SETTLE_TICKS = 20
STOPPED_MPS = 0.3
WEATHER_FIELDS = (
    "cloudiness", "precipitation", "precipitation_deposits", "wind_intensity", "sun_azimuth_angle",
    "sun_altitude_angle", "fog_density", "fog_distance", "fog_falloff", "wetness", "scattering_intensity",
    "mie_scattering_scale", "rayleigh_scattering_scale", "dust_storm",
)


def guarded(errors: List[Dict[str, str]], part: str, read: Callable[[], Any], default: Any = None) -> Any:
    try:
        return read()
    except Exception as exc:  # noqa: BLE001 - một API không hỗ trợ không được làm lỗi cả map
        errors.append({"part": part, "error": (str(exc) or exc.__class__.__name__)[:300]})
        return default


def _try(read: Callable[[], Any], default: Any = None) -> Any:
    try:
        return read()
    except Exception:  # noqa: BLE001 - chi tiết không bắt buộc của một mục
        return default


def enum_name(value: Any) -> str:
    return str(value).rsplit(".", 1)[-1]


def norm_yaw(yaw: float) -> float:
    """Độ trong [-180, 180): CARLA trả về giá trị như -539.8 hoặc 450.7."""
    return round((float(yaw) + 180.0) % 360.0 - 180.0, 2)


def lane_ref(waypoint: Any) -> Dict[str, int]:
    return {"road_id": int(waypoint.road_id), "section_id": int(waypoint.section_id), "lane_id": int(waypoint.lane_id)}


def point(location: Any) -> Dict[str, float]:
    return {"x": round(float(location.x), 2), "y": round(float(location.y), 2), "z": round(float(location.z), 2)}


def waypoint_point(waypoint: Any) -> Dict[str, Any]:
    transform = waypoint.transform
    return {**lane_ref(waypoint), "s": round(float(waypoint.s), 2), **point(transform.location),
            "yaw": norm_yaw(transform.rotation.yaw)}


# ---------------------------------------------------------------- luật làn (theo từng waypoint)

def _marking(marking: Any) -> Optional[Dict[str, str]]:
    if marking is None:
        return None
    return {"type": enum_name(marking.type), "color": enum_name(marking.color), "lane_change": enum_name(marking.lane_change)}


def _neighbor(waypoint: Any, side: str) -> Optional[Dict[str, Any]]:
    try:
        other = getattr(waypoint, "get_%s_lane" % side)()
    except RuntimeError:
        return None
    if other is None:
        return None
    return {**lane_ref(other), "s": round(float(other.s), 2), "lane_type": enum_name(other.lane_type),
            "lane_width": round(float(other.lane_width), 2)}


def lane_rules(waypoint: Any) -> Dict[str, Any]:
    """lane_change là điều làn của chính waypoint cho phép. Làn bên cạnh có lane_id khác dấu thì chạy ngược chiều."""
    return {
        "junction_id": int(waypoint.junction_id) if waypoint.is_junction else None,
        "lane_change": enum_name(waypoint.lane_change),
        "left_marking": _marking(waypoint.left_lane_marking),
        "right_marking": _marking(waypoint.right_lane_marking),
        "left_lane": _neighbor(waypoint, "left"),
        "right_lane": _neighbor(waypoint, "right"),
    }


# ---------------------------------------------------------------- OpenDRIVE (tốc độ, kết nối junction)

def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def road_speeds(xodr: str) -> List[Dict[str, Any]]:
    """<road><type s><speed max unit/></type></road> đổi ra số km/h. Bỏ qua "no limit" / "undefined"."""
    speeds = []
    for road in ET.fromstring(xodr).iter("road"):
        road_id = _int(road.get("id"))
        for road_type in road.findall("type"):
            speed = road_type.find("speed")
            if road_id is None or speed is None:
                continue
            factor = SPEED_TO_KMH.get((speed.get("unit") or "m/s").strip().lower())
            try:
                value = float(speed.get("max") or "")
            except ValueError:
                continue
            if factor is None or not math.isfinite(value) or value <= 0:
                continue
            speeds.append({"road_id": road_id, "from_s": round(float(road_type.get("s") or 0.0), 2),
                           "max_kmh": round(value * factor, 1)})
    return sorted(speeds, key=lambda item: (item["road_id"], item["from_s"]))


def speed_at(speeds: List[Dict[str, Any]], road_id: int, s: float) -> Optional[float]:
    found = None
    for item in speeds:
        if item["road_id"] == road_id and item["from_s"] <= s + 1e-6:
            found = item["max_kmh"]
    return found


def xodr_junctions(xodr: str) -> Dict[int, Dict[str, Any]]:
    junctions: Dict[int, Dict[str, Any]] = {}
    for junction in ET.fromstring(xodr).iter("junction"):
        junction_id = _int(junction.get("id"))
        if junction_id is None:
            continue
        connections = []
        for connection in junction.findall("connection"):
            incoming, connecting = _int(connection.get("incomingRoad")), _int(connection.get("connectingRoad"))
            if incoming is None or connecting is None:
                continue
            links = [{"from_lane": _int(link.get("from")), "to_lane": _int(link.get("to"))} for link in connection.findall("laneLink")]
            connections.append({"incoming_road_id": incoming, "connecting_road_id": connecting,
                                "contact_point": connection.get("contactPoint"),
                                "lane_links": [link for link in links if link["from_lane"] is not None and link["to_lane"] is not None]})
        junctions[junction_id] = {"connections": connections}
    return junctions


# ---------------------------------------------------------------- các hàm đọc qua map API

def junctions(carla: Any, waypoints: List[Any], xodr: Optional[str]) -> List[Dict[str, Any]]:
    from_xodr = xodr_junctions(xodr) if xodr else {}
    found: Dict[int, Dict[str, Any]] = {}
    for waypoint in waypoints:
        if not waypoint.is_junction or int(waypoint.junction_id) in found:
            continue
        junction = waypoint.get_junction()
        box = junction.bounding_box
        paths = []
        for entry, exit_ in junction.get_waypoints(carla.LaneType.Driving):
            paths.append({"entry": waypoint_point(entry), "exit": waypoint_point(exit_)})
        found[int(junction.id)] = {"center": point(box.location), "extent": point(box.extent), "lane_paths": paths}
    result = []
    for junction_id in sorted(set(found) | set(from_xodr)):
        connections = from_xodr.get(junction_id, {}).get("connections", [])
        incoming = sorted({item["incoming_road_id"] for item in connections})
        result.append({
            "junction_id": junction_id,
            **found.get(junction_id, {"center": None, "extent": None, "lane_paths": []}),
            "incoming_road_ids": incoming,
            "incoming_road_count": len(incoming),
            # Bốn đường đi vào chỉ là gợi ý, không phải bằng chứng của ngã tư.
            "four_way_candidate": len(incoming) >= 4,
            "connections": connections,
        })
    return result


def landmarks(carla_map: Any) -> List[Dict[str, Any]]:
    """Đèn và biển báo trên đường (type 1000001 = đèn giao thông, 206 = stop, 205 = nhường đường, 274 = giới hạn tốc độ)."""
    return [_landmark(item) for item in list(carla_map.get_all_landmarks())[:MAX_LANDMARKS]]


def _landmark(landmark: Any) -> Dict[str, Any]:
    transform = _try(lambda: landmark.transform)
    return {
        "id": str(landmark.id), "type": str(landmark.type), "sub_type": _try(lambda: str(landmark.sub_type)),
        "name": _try(lambda: str(landmark.name)), "road_id": int(landmark.road_id), "s": round(float(landmark.s), 2),
        "value": _try(lambda: float(landmark.value)), "unit": _try(lambda: str(landmark.unit)),
        "text": _try(lambda: str(landmark.text)),
        **(dict(point(transform.location), yaw=norm_yaw(transform.rotation.yaw)) if transform is not None else {}),
        "affected_lanes": [[int(first), int(last)] for first, last in _try(landmark.get_lane_validities, [])],
    }


def traffic_lights(world: Any) -> List[Dict[str, Any]]:
    """Thông tin tĩnh của các actor đèn giao thông. Trạng thái đèn lúc sync là dữ liệu runtime nên không giữ."""
    lights = [_traffic_light(item) for item in world.get_actors().filter("traffic.traffic_light")]
    return sorted(lights, key=lambda item: item["actor_id"])


def _traffic_light(light: Any) -> Dict[str, Any]:
    affected = {tuple(lane_ref(item).values()): lane_ref(item) for item in _try(light.get_affected_lane_waypoints, [])}
    return {
        "actor_id": int(light.id),
        "opendrive_id": _try(lambda: str(light.get_opendrive_id())),
        **point(light.get_transform().location),
        "pole_index": _try(lambda: int(light.get_pole_index())),
        "group_actor_ids": sorted(int(item.id) for item in _try(light.get_group_traffic_lights, [])),
        "stop_waypoints": [waypoint_point(item) for item in _try(light.get_stop_waypoints, [])],
        "affected_lanes": [affected[key] for key in sorted(affected)],
        "green_s": _try(lambda: round(float(light.get_green_time()), 2)),
        "yellow_s": _try(lambda: round(float(light.get_yellow_time()), 2)),
        "red_s": _try(lambda: round(float(light.get_red_time()), 2)),
    }


def crosswalks(carla: Any, carla_map: Any) -> List[Dict[str, Any]]:
    """get_crosswalks() liệt kê đỉnh của mọi vùng. Mỗi vùng khép lại bằng cách lặp lại đỉnh đầu tiên."""
    polygons, current = [], []
    for location in carla_map.get_crosswalks():
        vertex = point(location)
        if len(current) > 2 and math.dist((vertex["x"], vertex["y"]), (current[0]["x"], current[0]["y"])) < 0.05:
            polygons.append(current)
            current = []
        else:
            current.append(vertex)
    if len(current) > 2:
        polygons.append(current)
    return [_crosswalk(carla, carla_map, polygon) for polygon in polygons]


def _crosswalk(carla: Any, carla_map: Any, polygon: List[Dict[str, float]]) -> Dict[str, Any]:
    center = {axis: round(sum(item[axis] for item in polygon) / len(polygon), 2) for axis in ("x", "y", "z")}
    nearest = _try(lambda: carla_map.get_waypoint(carla.Location(x=center["x"], y=center["y"], z=center["z"]),
                                                  project_to_road=True, lane_type=carla.LaneType.Driving))
    return {"polygon": polygon, "center": center, "nearest_driving_lane": lane_ref(nearest) if nearest is not None else None}


def topology(carla_map: Any) -> List[Dict[str, Any]]:
    edges = []
    for start, end in carla_map.get_topology():
        edges.append({"start": {**lane_ref(start), "s": round(float(start.s), 2)},
                      "end": {**lane_ref(end), "s": round(float(end.s), 2)}})
    return edges


# ---------------------------------------------------------------- thông tin không phụ thuộc map

def vehicle_sizes(world: Any) -> Dict[str, Dict[str, float]]:
    """Bounding box của mọi blueprint xe: spawn từng xe ở một spawn point trống, đọc rồi xoá ngay."""
    spawn_points = list(world.get_map().get_spawn_points())[:SPAWN_TRIES]
    sizes = {}
    for blueprint in world.get_blueprint_library():
        if not blueprint.id.startswith("vehicle."):
            continue
        actor = None
        for transform in spawn_points:
            actor = world.try_spawn_actor(blueprint, transform)
            if actor is not None:
                break
        if actor is None:
            continue
        try:
            extent = actor.bounding_box.extent
            sizes[blueprint.id] = {"length_m": round(2 * float(extent.x), 2), "width_m": round(2 * float(extent.y), 2),
                                   "height_m": round(2 * float(extent.z), 2)}
        finally:
            actor.destroy()
    return sizes


def _straight_start(carla_map: Any) -> Any:
    """Transform của một waypoint trên làn Driving, phía trước có BRAKE_STRAIGHT_M làn thẳng, nằm ngoài junction."""
    for start in carla_map.generate_waypoints(10.0):
        if start.is_junction or "Driving" not in str(start.lane_type):
            continue
        point, travelled = start, 0.0
        while travelled < BRAKE_STRAIGHT_M:
            ahead = point.next(5.0)
            if len(ahead) != 1 or ahead[0].is_junction or abs(norm_yaw(ahead[0].transform.rotation.yaw - start.transform.rotation.yaw)) > 2.0:
                break
            point, travelled = ahead[0], travelled + 5.0
        if travelled >= BRAKE_STRAIGHT_M:
            return start.transform
    return None


def _speed(actor: Any) -> float:
    velocity = actor.get_velocity()
    return math.sqrt(velocity.x ** 2 + velocity.y ** 2 + velocity.z ** 2)


def braking(carla: Any, world: Any, blueprint_ids: List[str]) -> Dict[str, float]:
    """Gia tốc giảm tốc trung bình (m/s²) của từng blueprint khi phanh hết cỡ từ BRAKE_FROM_KMH tới khi dừng.

    Mỗi xe được spawn trên làn thẳng, chờ đứng vững trên bánh, cho chạy tới tốc độ, phanh rồi xoá. Trong lúc đó world
    chạy ở sync mode, và luôn được trả lại settings ban đầu khi xong, dù có chuyện gì xảy ra.
    """
    start = _straight_start(world.get_map())
    if start is None:
        raise RuntimeError(f"no straight lane of {BRAKE_STRAIGHT_M:g} m on this map for the brake test")
    lifted = carla.Transform(carla.Location(x=start.location.x, y=start.location.y, z=start.location.z + 0.5), start.rotation)
    forward = start.get_forward_vector()
    speed = BRAKE_FROM_KMH / 3.6
    library = world.get_blueprint_library()
    original = world.get_settings()
    settings = world.get_settings()
    settings.synchronous_mode, settings.fixed_delta_seconds = True, BRAKE_STEP_S
    world.apply_settings(settings)
    results = {}
    try:
        for blueprint_id in blueprint_ids:
            actor = world.try_spawn_actor(library.find(blueprint_id), lifted)
            if actor is None:
                continue
            try:
                for _ in range(BRAKE_SETTLE_TICKS):
                    world.tick()
                actor.set_target_velocity(carla.Vector3D(x=forward.x * speed, y=forward.y * speed, z=0.0))
                world.tick()
                actor.apply_control(carla.VehicleControl(throttle=0.0, brake=1.0))
                initial, elapsed = _speed(actor), 0.0
                while elapsed < BRAKE_MAX_S and _speed(actor) > STOPPED_MPS:
                    world.tick()
                    elapsed += BRAKE_STEP_S
                if elapsed and _speed(actor) <= STOPPED_MPS:
                    results[blueprint_id] = round(initial / elapsed, 2)
            finally:
                actor.destroy()
                world.tick()
    finally:
        world.apply_settings(original)
    return results


def weather_parameters(carla: Any, names: List[str]) -> Dict[str, Dict[str, float]]:
    values = {}
    for name in names:
        preset = getattr(carla.WeatherParameters, name)
        values[name] = {field: round(float(getattr(preset, field)), 3) for field in WEATHER_FIELDS if hasattr(preset, field)}
    return values
