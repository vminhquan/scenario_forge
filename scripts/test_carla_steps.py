#!/usr/bin/env python3
"""
ScenarioForge -- Step-by-Step Diagnostic Test
=============================================
This script executes CARLA operations incrementally with 1-second pauses
and clear output so you can pinpoint the exact moment of success or failure.
"""

import carla
import time
import sys

def main():
    print("=" * 60)
    print("ScenarioForge: CARLA Diagnostic Step-by-Step Test")
    print("=" * 60)
    actors = []

    try:
        # Step 1: Connect
        print("\n[Step 1/8] Connecting to CARLA at localhost:2000...")
        client = carla.Client("localhost", 2000)
        client.set_timeout(60.0)
        world = client.get_world()
        print(f"  --> Connected successfully! Server version: {client.get_server_version()}")
        time.sleep(1.0)

        # Step 2: Map check
        current_map = world.get_map().name
        print(f"\n[Step 2/8] Checking map (current: {current_map})...")
        if "Town03" not in current_map:
            print("  --> Loading Town03 (this may take 10-15 seconds)...")
            world = client.load_world("Town03")
            time.sleep(3.0)
            world.wait_for_tick()
            print("  --> Town03 loaded successfully!")
        else:
            print("  --> Town03 is already active!")
        time.sleep(1.0)

        carla_map = world.get_map()
        bp_lib = world.get_blueprint_library()

        # Step 3: Weather
        print("\n[Step 3/8] Setting weather (safe rain parameters)...")
        weather = carla.WeatherParameters(
            sun_altitude_angle=50.0,
            cloudiness=80.0,
            precipitation=30.0,
            precipitation_deposits=30.0,
            fog_density=10.0
        )
        world.set_weather(weather)
        print("  --> Weather set successfully!")
        time.sleep(1.0)

        # Step 4: Synchronous Mode & Traffic Manager
        print("\n[Step 4/8] Enabling synchronous mode and Traffic Manager...")
        settings = world.get_settings()
        settings.synchronous_mode = True
        settings.fixed_delta_seconds = 0.05
        world.apply_settings(settings)

        tm = client.get_trafficmanager()
        tm.set_synchronous_mode(True)
        world.tick()
        print("  --> Synchronous mode + TM active!")
        time.sleep(1.0)

        # Step 5: Ego Vehicle Spawn
        print("\n[Step 5/8] Spawning Ego Vehicle (Tesla Model 3)...")
        spawn_points = carla_map.get_spawn_points()
        ego_spawn = spawn_points[0]
        ego_wp = carla_map.get_waypoint(ego_spawn.location, project_to_road=True)
        ego_bp = bp_lib.find("vehicle.tesla.model3")
        ego_bp.set_attribute("role_name", "hero")
        ego_spawn.location.z += 0.8
        ego_vehicle = world.spawn_actor(ego_bp, ego_spawn)
        actors.append(ego_vehicle)
        world.tick()
        print(f"  --> Ego spawned (id={ego_vehicle.id}) at road_id={ego_wp.road_id}, lane_id={ego_wp.lane_id}")
        time.sleep(1.0)

        # Step 6: Spectator Camera Framing
        print("\n[Step 6/8] Framing Spectator Camera on Ego...")
        spectator = world.get_spectator()
        _ego_tf = ego_vehicle.get_transform()
        _fwd = _ego_tf.get_forward_vector()
        _cam_loc = carla.Location(
            x=_ego_tf.location.x - _fwd.x * 8.0,
            y=_ego_tf.location.y - _fwd.y * 8.0,
            z=_ego_tf.location.z + 4.0
        )
        _cam_rot = carla.Rotation(pitch=-15.0, yaw=_ego_tf.rotation.yaw, roll=0.0)
        spectator.set_transform(carla.Transform(_cam_loc, _cam_rot))
        world.tick()
        print("  --> Spectator camera positioned!")
        time.sleep(1.0)

        # Step 7: Actor Spawn (with Driving lane check)
        print("\n[Step 7/8] Computing valid driving lane and spawning Actor 0 (Motorcycle)...")
        _wps = ego_wp.next(15.0)
        _ahead = _wps[0] if _wps else ego_wp
        _left = _ahead.get_left_lane()
        if _left and _left.lane_type == carla.LaneType.Driving and (_left.lane_id * _ahead.lane_id > 0):
            actor_wp = _left
            print(f"  --> Found valid left driving lane: lane_id={_left.lane_id}")
        else:
            actor_wp = _ahead
            print(f"  --> No adjacent driving lane in same direction; safely using lane_id={_ahead.lane_id}")

        _bp_actor = bp_lib.find("vehicle.yamaha.yzf")
        _spawn_tf = actor_wp.transform
        _spawn_tf.location.z += 0.8
        actor_0 = world.try_spawn_actor(_bp_actor, _spawn_tf)
        if actor_0 is None:
            _spawn_tf.location.z += 1.2
            actor_0 = world.try_spawn_actor(_bp_actor, _spawn_tf)

        if actor_0:
            actors.append(actor_0)
            print(f"  --> Actor 0 (motorcycle) spawned successfully (id={actor_0.id})!")
        else:
            print("  --> [WARN] Actor 0 could not spawn at this transform, continuing.")
        world.tick()
        time.sleep(1.0)

        # Step 8: Autopilot & Running 40 ticks (2 seconds)
        print("\n[Step 8/8] Engaging autopilot and simulating 40 ticks...")
        ego_vehicle.set_autopilot(True, tm.get_port())
        tm.set_desired_speed(ego_vehicle, 30.0)
        if actor_0:
            actor_0.set_autopilot(True, tm.get_port())
            tm.set_desired_speed(actor_0, 25.0)

        for t in range(40):
            world.tick()
            if (t + 1) % 10 == 0:
                print(f"  --> Ticked {t + 1}/40 frames ok...")
            time.sleep(0.05)

        print("\n" + "=" * 60)
        print(">>> ALL 8 STEPS COMPLETED SUCCESSFULLY WITHOUT CRASH! <<<")
        print("=" * 60)

    except Exception as e:
        print(f"\n[ERROR] Exception caught at runtime: {e}")
        import traceback
        traceback.print_exc()
    finally:
        print("\n[Cleanup] Cleaning up actors and restoring asynchronous mode...")
        for act in reversed(actors):
            try:
                act.destroy()
            except Exception:
                pass
        try:
            if 'tm' in locals():
                tm.set_synchronous_mode(False)
            if 'world' in locals():
                settings = world.get_settings()
                settings.synchronous_mode = False
                settings.fixed_delta_seconds = None
                world.apply_settings(settings)
        except Exception:
            pass
        print("[Cleanup] Done.")

if __name__ == "__main__":
    import os, sys
    main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)
