#!/usr/bin/env python3
"""
ScenarioForge — Physical CARLA 60 km/h Curve & Median Collision Experiment
==========================================================================

Initializes ego vehicle directly at 60 km/h (16.67 m/s) heading into a sharp
intersection turn / curve in Town03. Measures lateral acceleration and records
whether Traffic Manager understeers into curbs or median dividers without governor
versus successfully negotiating with governor.
"""

import math
import time
import carla

def run_physical_test():
    print("=" * 80)
    print("PHYSICAL TEST: EGO ENTERING SHARP BEND AT INITIAL SPEED 60 KM/H (16.67 M/S)")
    print("=" * 80)

    client = carla.Client("localhost", 2000)
    client.set_timeout(30.0)
    world = client.get_world()
    carla_map = world.get_map()
    bp_lib = world.get_blueprint_library()

    orig_settings = world.get_settings()
    settings = world.get_settings()
    settings.synchronous_mode = True
    settings.fixed_delta_seconds = 0.05
    world.apply_settings(settings)

    tm = client.get_trafficmanager()
    tm.set_synchronous_mode(True)

    # Find an intersection / sharp corner spawn point in Town03
    spawn_points = carla_map.get_spawn_points()
    turn_sp = None
    for sp in spawn_points:
        wp = carla_map.get_waypoint(sp.location, project_to_road=True)
        if wp and wp.lane_type == carla.LaneType.Driving:
            next_wps = wp.next(15.0)
            if next_wps and (wp.is_junction or any(nw.is_junction for nw in next_wps)):
                # Check for 90 degree turn
                turn_wps = next_wps[0].next(15.0)
                if turn_wps:
                    dyaw = abs((turn_wps[0].transform.rotation.yaw - wp.transform.rotation.yaw + 180.0) % 360.0 - 180.0)
                    if dyaw > 30.0:
                        turn_sp = sp
                        break

    if not turn_sp:
        turn_sp = spawn_points[12]

    sp_wp = carla_map.get_waypoint(turn_sp.location, project_to_road=True)
    print(f"[experiment] Test location: road_id={sp_wp.road_id}, lane_id={sp_wp.lane_id}, is_junction={sp_wp.is_junction}")

    results = {}

    for mode in ["WITHOUT_GOVERNOR", "WITH_GOVERNOR"]:
        print(f"\n--- Running Mode: {mode} at 60 km/h ---")
        actors = []
        try:
            ego_bp = bp_lib.find("vehicle.tesla.model3")
            ego_bp.set_attribute("role_name", "hero")
            sp_tf = carla.Transform(turn_sp.location, turn_sp.rotation)
            sp_tf.location.z += 0.8
            ego = world.spawn_actor(ego_bp, sp_tf)
            actors.append(ego)

            col_bp = bp_lib.find("sensor.other.collision")
            col_sensor = world.spawn_actor(col_bp, carla.Transform(), attach_to=ego)
            actors.append(col_sensor)
            collision_events = []
            col_sensor.listen(lambda event: collision_events.append(event))

            world.tick()

            # Set initial velocity to 60 km/h (16.67 m/s) in forward direction
            fwd = sp_tf.get_forward_vector()
            v_init_ms = 60.0 / 3.6
            ego.set_target_velocity(carla.Vector3D(x=fwd.x * v_init_ms, y=fwd.y * v_init_ms, z=0.0))
            world.tick()

            ego.set_autopilot(True, tm.get_port())
            tm.set_desired_speed(ego, 60.0)

            peak_alat = 0.0
            collided = False
            collision_object = "None"

            for tick in range(80):  # 4.0 seconds
                world.tick()

                vel = ego.get_velocity()
                speed_kmh = 3.6 * math.hypot(vel.x, vel.y)
                ang_vel_z = ego.get_angular_velocity().z
                a_lat = (speed_kmh / 3.6) * math.radians(abs(ang_vel_z))
                peak_alat = max(peak_alat, a_lat)

                if mode == "WITH_GOVERNOR" and tick % 3 == 0:
                    _cur_wp = carla_map.get_waypoint(ego.get_location(), project_to_road=True)
                    if _cur_wp:
                        _t_spd = 60.0
                        if _cur_wp.is_junction:
                            _t_spd = 28.0
                        _scans = []
                        _w1 = _cur_wp.next(12.0)
                        if _w1:
                            _scans.append((12.0, _w1[0]))
                            _w2 = _w1[0].next(13.0)
                            if _w2:
                                _scans.append((25.0, _w2[0]))
                        for _d, _w in _scans:
                            if _w.is_junction and _d <= 20.0:
                                _t_spd = min(_t_spd, 28.0)
                            _dy = abs((_w.transform.rotation.yaw - _cur_wp.transform.rotation.yaw + 180.0) % 360.0 - 180.0)
                            if _dy > 8.0:
                                _r = max(8.0, _d / max(0.01, math.radians(_dy)))
                                _vsafe = math.sqrt(0.8 * 9.81 * _r * 0.85) * 3.6
                                _t_spd = min(_t_spd, _vsafe)
                        tm.set_desired_speed(ego, round(_t_spd, 1))

                if len(collision_events) > 0 and not collided:
                    collided = True
                    other = collision_events[0].other_actor
                    collision_object = other.type_id if other else "median_divider/barrier"
                    print(f"  >>> COLLISION at tick {tick:02d} (t={tick*0.05:.2f}s)! Speed={speed_kmh:.1f} km/h, a_lat={a_lat:.2f} m/s^2, Collided with: {collision_object}")

                if tick % 20 == 0:
                    print(f"  Tick {tick:02d}: speed={speed_kmh:.1f} km/h | a_lat={a_lat:.2f} m/s^2")

            results[mode] = {
                "peak_alat": round(peak_alat, 2),
                "collided": collided,
                "collision_object": collision_object,
            }
            print(f"Result {mode}: Peak a_lat={peak_alat:.2f} m/s^2 | Collision={collided}")

        finally:
            for a in reversed(actors):
                try: a.destroy()
                except Exception: pass

    tm.set_synchronous_mode(False)
    orig_settings.synchronous_mode = False
    world.apply_settings(orig_settings)

    print("\n" + "=" * 80)
    print("PHYSICAL CARLA 0.9.15 TEST SUMMARY:")
    print(f"  WITHOUT GOVERNOR: Collided={results['WITHOUT_GOVERNOR']['collided']}, Peak a_lat={results['WITHOUT_GOVERNOR']['peak_alat']} m/s^2, Target={results['WITHOUT_GOVERNOR']['collision_object']}")
    print(f"  WITH GOVERNOR   : Collided={results['WITH_GOVERNOR']['collided']}, Peak a_lat={results['WITH_GOVERNOR']['peak_alat']} m/s^2")
    print("=" * 80)

if __name__ == "__main__":
    run_physical_test()
