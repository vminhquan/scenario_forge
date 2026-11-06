#!/usr/bin/env python3
"""
ScenarioForge -- Switch CARLA World Map Utility
===============================================
Usage:
    python scripts/switch_carla_map.py [Town03] [--host 100.80.101.62] [--port 2000]

Supported maps commonly include:
    Town01, Town02, Town03, Town03_Opt, Town04, Town05, Town06, Town07, Town10HD_Opt
"""

import argparse
import sys
import time

def switch_map(host: str, port: int, map_name: str, timeout: float = 60.0):
    print(f"Connecting to CARLA at {host}:{port} (timeout={timeout}s)...")
    try:
        import carla
    except ImportError:
        print("ERROR: 'carla' Python module not found. Run this inside an environment with carla installed (e.g. backend container or sforge conda env).")
        sys.exit(1)

    try:
        client = carla.Client(host, port)
        client.set_timeout(timeout)
        world = client.get_world()
        current_map = world.get_map().name
        print(f"Connected! Server version: {client.get_server_version()}")
        print(f"Current map: {current_map}")

        available_maps = list(client.get_available_maps())
        print(f"Available maps ({len(available_maps)}): {', '.join([m.split('/')[-1] for m in available_maps])}")

        # Find target map
        target = None
        for m in available_maps:
            if m.endswith(map_name) or m.split("/")[-1].lower() == map_name.lower():
                target = m
                break
        if not target:
            target = map_name

        if map_name.lower() in current_map.lower():
            print(f"Map '{map_name}' is ALREADY active on CARLA ({current_map})!")
            return

        print(f"Loading '{target}' into CARLA (this may take 10-20 seconds)...")
        world = client.load_world(target)
        time.sleep(2.0)
        world.wait_for_tick()
        new_map = world.get_map().name
        print(f"SUCCESS: CARLA map successfully switched to: {new_map}!")

    except Exception as exc:
        print(f"ERROR: Failed to switch map: {exc}")
        sys.exit(1)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Switch CARLA simulation map.")
    parser.add_argument("map", nargs="?", default="Town03", help="Target map name (default: Town03)")
    parser.add_argument("--host", default="100.80.101.62", help="CARLA host IP (default: 100.80.101.62)")
    parser.add_argument("--port", type=int, default=2000, help="CARLA RPC port (default: 2000)")
    parser.add_argument("--timeout", type=float, default=60.0, help="Timeout in seconds")
    args = parser.parse_args()

    switch_map(args.host, args.port, args.map, args.timeout)
