"""Simulator Runner: run the test cases of a run.assign on this machine's CARLA with ScenarioRunner.

Contract: docs/07-bridge-va-chay-kich-ban.md. Every test case runs in its own child process
(`<runner_python> scenario_runner.py --openscenario …`): the packaged Bridge has no `carla` package, and
ScenarioRunner calls sys.exit and keeps py_trees state, so it must not share the Bridge process.
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import hashlib
import json
import math
import re
import shutil
import signal
import socket
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from scenario_forge_bridge import api, runtime
from scenario_forge_bridge import config as config_store
from scenario_forge_bridge.carla_probe import CarlaProbe, probe_carla
from scenario_forge_bridge.config import BridgeConfig
from scenario_forge_bridge.scenario_forge_route import Ruler

Log = Callable[[str], None]
Send = Callable[[dict], Awaitable[None]]

# Who drives the ego in a test run: run.assign's `ads`, picked on the Test Suite screen (backend ADS_OPTIONS; None for
# older runs). Validation runs for agent always use NO_BRAIN: the ego keeps its lane and exactly the scenario's speed
# and never reacts (NO_BRAIN_CONTROLLER).
# ScenarioRunner v0.9.15/16 refuses --agent with --openscenario ("Agents are currently only compatible with route
# scenarios"), so an ADS is one of its OpenSCENARIO controllers, assigned to the ego in the Init (ControllerAction).
NO_BRAIN = "no-brain"
# scenario_forge_vehicle_control.py: CARLA physics along the lane (NpcVehicleControl), the horizontal velocity put back
# when it drifts from the planned speed; it never reacts. Every other vehicle of a scenario drives with it too, slowing
# down at the rate the XOSC gives (max_deceleration). ScenarioRunner imports a module given as a .py path.
NO_BRAIN_CONTROLLER = {"module": str(Path(__file__).with_name("scenario_forge_vehicle_control.py"))}
ADS_CONTROLLERS: dict[str, dict[str, str]] = {
    # srunner/scenariomanager/actorcontrols/simple_vehicle_control.py: follows the lane at the scenario's speed and
    # brakes for vehicles, bikes and pedestrians ahead (sensor.other.obstacle, forward channel only, no swerving).
    # Traffic lights are ignored: their phase is not part of the scenario and would make runs differ.
    "simple": {"module": "simple_vehicle_control", "consider_obstacles": "true", "max_deceleration": "8.0"},
    # No-brain from standstill: gets going at 2 m/s² up to the scenario's speed and never reacts. A run with it shows
    # that the standing start still meets the prompt at the gate (it hits the critical actor as planned).
    "cruise": {**NO_BRAIN_CONTROLLER, "max_acceleration": "2.0"},
}
ADS_CHOICES = (NO_BRAIN, *ADS_CONTROLLERS)
# An ADS that needs the XOSC's standing start (sf_ads): it cannot play the no-brain timeline.
ADS_NEED_START = frozenset({"cruise"})
# scenario_forge_ads_gate.py wraps the ADS of a run from standstill: it starts the scenario's timeline when the ego
# passes the gate at the prompt's speed (global parameter ADS_ELAPSED, seconds since then).
ADS_GATE_MODULE = str(Path(__file__).with_name("scenario_forge_ads_gate.py"))
ADS_ELAPSED = "sf_t0_elapsed"
# How long a run from standstill may take to reach the gate beyond twice the run-up at the prompt's speed.
ADS_GATE_GRACE_S = 30.0

# Without criteria_* conditions in the StopTrigger, ScenarioRunner prints "Nothing to analyze" and passes.
CRITERIA = ("CollisionTest",)
# --timeout of scenario_runner.py: how long the CARLA client waits for the simulator (map loads are slow).
CARLA_CLIENT_TIMEOUT_S = 60
# Act end time when the XOSC gives none (seconds of simulation).
END_AFTER_S = 60
KILL_GRACE_S = 10
# While a scenario runs, log its elapsed time and last output line this often (shows where it is stuck).
PROGRESS_EVERY_S = 30
# ScenarioRunner prints this when it is done; after an exception its watchdog thread can keep the process alive.
EXIT_MARKER = "No more scenarios .... Exiting"
EXIT_GRACE_S = 15
POLL_S = 5
# With a cancel event the wait loop wakes this often, so run.cancel stops ScenarioRunner within about a second.
CANCEL_POLL_S = 0.5
LOG_TAIL_CHARS = 3000
CLEANUP_TIMEOUT_S = 20
# Trace recorder (TRACE_CODE): samples per simulated second, and how long it may take to notice the ego is gone
# and write trace.json on its own after ScenarioRunner exits before it gets SIGTERM.
TRACE_HZ = 100
TRACE_SELF_EXIT_S = 3
TRACE_FILE = "trace.json"
# Contacts with road/ground meshes or sub-threshold physics solver jitter are not vehicle/obstacle collisions.
IGNORED_COLLISION_TYPES = frozenset({"static.road", "static.ground", "static.roadline"})
MIN_COLLISION_IMPULSE = 5.0

# Runs in the runner Python while a scenario plays: keeps the CARLA window camera on the ego ("hero" / "Ego"),
# and pulls back to frame both vehicles when another actor comes within 30 m. Exits when the ego is gone.
# The camera stays low (a few metres above the ego's road, looking almost level): from higher up it ended above
# the ceiling in tunnels and showed nothing.
CAMERA_CODE = r"""
import math, sys, time
import carla
client = carla.Client(sys.argv[1], int(sys.argv[2])); client.set_timeout(10)
seen, deadline = False, time.time() + 600
while time.time() < deadline:
    try:
        world = client.get_world()
        actors = list(world.get_actors().filter("vehicle.*")) + list(world.get_actors().filter("walker.*"))
    except RuntimeError:
        time.sleep(0.5); continue
    # ScenarioRunner names actors after their ScenarioObject: "hero", or "Ego" in older Scenario Forge files.
    hero = next((a for a in actors if a.attributes.get("role_name", "").lower() in ("hero", "ego", "ego_vehicle")), None)
    if hero is None:
        if seen:
            break
        time.sleep(0.2); continue
    seen = True
    h = hero.get_transform(); yaw = math.radians(h.rotation.yaw)
    others = [a for a in actors if a.id != hero.id]
    near = min(others, key=lambda a: a.get_location().distance(h.location), default=None)
    dist = near.get_location().distance(h.location) if near else 1e9
    if dist < 30:
        mid = (h.location + near.get_location()) * 0.5
        back = 7 + dist * 0.5
        loc = carla.Location(mid.x - back * math.cos(yaw), mid.y - back * math.sin(yaw), h.location.z + 2.8)
        rot = carla.Rotation(pitch=-10, yaw=h.rotation.yaw)
    else:
        loc = h.location + carla.Location(x=-8 * math.cos(yaw), y=-8 * math.sin(yaw), z=2.5)
        rot = carla.Rotation(pitch=-8, yaw=h.rotation.yaw)
    try:
        world.get_spectator().set_transform(carla.Transform(loc, rot))
    except RuntimeError:
        pass
    time.sleep(0.02)
"""

# Runs in the runner Python before every test case and validation: a cancelled or timed-out case (or a crashed
# ScenarioRunner) can leave the world in synchronous mode, where nothing moves until some client ticks, and leave its
# vehicles, walkers and sensors on the map. The traffic manager is not touched: it lives in the ScenarioRunner process
# and goes away with it (a new one is created by the next run), so asking for it here would only start a new one.
CLEANUP_CODE = r"""
import sys
import carla
client = carla.Client(sys.argv[1], int(sys.argv[2])); client.set_timeout(10)
world = client.get_world()
settings = world.get_settings()
was_sync = settings.synchronous_mode
if was_sync:
    settings.synchronous_mode = False
    settings.fixed_delta_seconds = None
    world.apply_settings(settings)
left = [a for a in world.get_actors() if a.type_id.startswith(("vehicle.", "walker.", "sensor.", "controller.ai.walker"))]
for actor in left:
    if actor.type_id.startswith(("sensor.", "controller.ai.walker")):
        try:
            actor.stop()
        except RuntimeError:
            pass
if left:
    client.apply_batch_sync([carla.command.DestroyActor(a) for a in left], False)
print(f"removed={len(left)} was_sync={was_sync}")
"""

# Runs in the runner Python next to ScenarioRunner during a test run and writes trace.v1 (docs/07-bridge-va-chay-kich-ban.md)
# to argv[3]: waits for the ego (role_name hero / ego), samples every vehicle and walker on world.on_tick every
# round(1 / (hz * fixed_delta)) ticks, records ego collisions with its own sensor.other.collision, and writes the file
# when the ego disappears (ScenarioRunner cleans up) or on SIGTERM (the Bridge stops it), then exits.
# Approximations in the summary (positions are actor origins, not bounding-box centres):
# - min_distance_m: centre distance minus half of both lengths, floored at 0.
# - min_ttc_s: actors ahead of the ego (along its heading) within 2.5 m laterally, gap (longitudinal distance minus
#   half lengths) divided by the closing speed along the ego heading; only while closing faster than 0.1 m/s.
# Actor positions come from the tick's WorldSnapshot (no RPC inside the callback); new actors are found by the main
# loop. Samples hold `lock`, which the main loop also takes to add actors and to write the file.
TRACE_CODE = r"""
import json, math, os, signal, sys, threading, time
import carla
host, port, out, hz, map_name, ads = sys.argv[1], int(sys.argv[2]), sys.argv[3], float(sys.argv[4]), sys.argv[5], sys.argv[6]
stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
client = carla.Client(host, port); client.set_timeout(10)
lock = threading.Lock()
known, frames, events, last_hit = {}, [], [], {}
s = {"t0": None, "t": 0.0, "last_ts": None, "vmax": 0.0, "dmin": None, "ttc": None}
interval = 1.0 / max(hz, 1.0)
COLLISION_GRACE_S = 0.5
IGNORED = ("static.road", "static.ground", "static.roadline")

def info(a):
    e = a.bounding_box.extent
    return {"role": a.attributes.get("role_name", ""), "type_id": a.type_id,
            "kind": "walker" if a.type_id.startswith("walker.") else "vehicle",
            "length": round(e.x * 2, 2), "width": round(e.y * 2, 2)}

def discover(world):
    for a in world.get_actors():
        if a.id not in known and a.type_id.startswith(("vehicle.", "walker.")):
            with lock:
                known[a.id] = info(a)

world, ego, deadline = None, None, time.time() + 600
while ego is None and not stop.is_set() and time.time() < deadline:
    try:
        world = client.get_world()
        ego = next((a for a in world.get_actors().filter("vehicle.*")
                    if a.attributes.get("role_name", "").lower() in ("hero", "ego", "ego_vehicle")), None)
    except RuntimeError:
        pass
    if ego is None:
        stop.wait(0.2)
if ego is None:
    sys.exit(0)
ego_id = ego.id
known[ego_id] = info(ego)

def measure(states):
    ex, ey, eyaw, evx, evy, elen = states[ego_id]
    s["vmax"] = max(s["vmax"], math.hypot(evx, evy))
    fx, fy = math.cos(math.radians(eyaw)), math.sin(math.radians(eyaw))
    for aid, (x, y, _, vx, vy, length) in states.items():
        if aid == ego_id:
            continue
        dx, dy = x - ex, y - ey
        half = (elen + length) / 2
        gap = max(0.0, math.hypot(dx, dy) - half)
        s["dmin"] = gap if s["dmin"] is None else min(s["dmin"], gap)
        ahead, lateral = dx * fx + dy * fy, abs(-dx * fy + dy * fx)
        closing = (evx - vx) * fx + (evy - vy) * fy
        if ahead > 0 and lateral <= 2.5 and closing > 0.1:
            ttc = max(0.0, ahead - half) / closing
            s["ttc"] = ttc if s["ttc"] is None else min(s["ttc"], ttc)

def sample(snap):
    ts = snap.timestamp.elapsed_seconds
    if s["last_ts"] is not None and ts - s["last_ts"] < interval * 0.9:
        return
    if snap.find(ego_id) is None:
        stop.set()
        return
    with lock:
        s["last_ts"] = ts
        if s["t0"] is None:
            s["t0"] = ts
        t = round(ts - s["t0"], 4)
        s["t"] = t
        rows, states = [], {}
        for aid, meta in known.items():
            a = snap.find(aid)
            if a is None:
                continue
            tr, v = a.get_transform(), a.get_velocity()
            states[aid] = (tr.location.x, tr.location.y, tr.rotation.yaw, v.x, v.y, meta["length"])
            rows.append([aid, round(tr.location.x, 2), round(tr.location.y, 2), round(tr.rotation.yaw, 1),
                         round(math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z), 2)])
        frames.append({"t": t, "a": rows})
        if ego_id in states:
            measure(states)

def on_tick(snap):
    try:
        sample(snap)
    except Exception as exc:
        print(f"sample: {exc}", flush=True)

def on_hit(event):
    oa = event.other_actor
    kind = (oa.type_id if oa is not None else "") or ""
    if kind.lower() in IGNORED:
        return
    imp = getattr(event, "normal_impulse", None)
    impulse = round(math.sqrt(imp.x * imp.x + imp.y * imp.y + imp.z * imp.z), 1) if imp is not None else None
    if impulse is not None and impulse < 5.0:
        return
    other = oa.id if oa is not None else 0
    role = (oa.attributes.get("role_name", "") if oa is not None and getattr(oa, "attributes", None) else "") or ""
    with lock:
        if oa is not None and other not in known and kind.startswith(("vehicle.", "walker.")):
            try:
                known[other] = info(oa)
            except Exception:
                known[other] = {"role": role, "type_id": kind, "kind": "walker" if kind.startswith("walker.") else "vehicle",
                                "length": 0.0, "width": 0.0}
        t = round(event.timestamp - s["t0"], 4) if s["t0"] is not None else 0.0
        # The sensor reports every physics frame in contact: one event per other actor until 1 s without contact.
        previous = last_hit.get(other)
        last_hit[other] = t
        if previous is not None and 0 <= t - previous < 1.0:
            return
        loc = event.transform.location
        events.append({"t": t, "type": "collision", "actor": ego_id, "other": other, "other_type": kind,
                       "other_role": role, "impulse": impulse, "x": round(loc.x, 2), "y": round(loc.y, 2)})

def write():
    with lock:
        if s["t0"] is None:
            return
        data = {"schema": "trace.v1", "map_name": map_name, "ads": ads, "hz": int(hz) if hz == int(hz) else hz,
                "actors": {str(k): v for k, v in known.items()}, "frames": frames, "events": events,
                "summary": {"duration_s": s["t"], "ego_max_speed": round(s["vmax"], 2),
                            "min_ttc_s": None if s["ttc"] is None else round(s["ttc"], 2),
                            "min_distance_m": None if s["dmin"] is None else round(s["dmin"], 2)}}
        text = json.dumps(data, separators=(",", ":"))
    with open(out + ".tmp", "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(out + ".tmp", out)

sensor = None
try:
    sensor = world.spawn_actor(world.get_blueprint_library().find("sensor.other.collision"), carla.Transform(), attach_to=ego)
    sensor.listen(on_hit)
except RuntimeError as exc:
    print(f"collision sensor: {exc}", flush=True)
handle = world.on_tick(on_tick)
try:
    while not stop.is_set():
        try:
            discover(world)
        except RuntimeError:
            pass
        stop.wait(0.5)
finally:
    # A synchronous ScenarioRunner ends on the very tick of the collision: its event is still on the way, give it time.
    time.sleep(COLLISION_GRACE_S)
    try:
        world.remove_on_tick(handle)
    except Exception:
        pass
    if sensor is not None:
        try:
            sensor.stop()
            sensor.destroy()
        except Exception:
            pass
    write()
"""


class CaseFailed(Exception):
    """A test case could not be run: reported as job.failed with this error code."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code, self.message = code, message


@dataclass
class Outcome:
    verdict: str
    exit_code: int | None
    duration_ms: int
    metrics: dict


# ---------------------------------------------------------------- environment


def runner_problems(cfg: BridgeConfig) -> list[str]:
    """What is missing to run scenarios (empty list = ready). CARLA itself is checked per test case."""
    problems = []
    if not cfg.runner_python:
        problems.append("Chưa cài môi trường chạy test: chạy `scenario-forge-bridge setup-runner`")
    elif not Path(cfg.runner_python).is_file():
        problems.append(f"Không thấy runner_python: {cfg.runner_python}")
    if not cfg.runner_root:
        problems.append("Chưa có ScenarioRunner: chạy `scenario-forge-bridge setup-runner`")
    elif not Path(cfg.runner_root, "scenario_runner.py").is_file():
        problems.append(f"Không thấy scenario_runner.py trong {cfg.runner_root}")
    if not cfg.carla_root:
        problems.append("Chưa biết thư mục CARLA (cần PythonAPI/carla/agents): chạy `scenario-forge-bridge setup-runner --carla-root <thư mục>`")
    elif not Path(cfg.carla_root, "PythonAPI", "carla", "agents").is_dir():
        problems.append(f"Không thấy PythonAPI/carla/agents trong carla_root {cfg.carla_root}")
    return problems


def match_runtime(cfg: BridgeConfig, actual: str | None, log: Log | None = None) -> str | None:
    """The CARLA server runs `actual`: points cfg at the runner set up for that version (one machine may have both
    0.9.15 and 0.9.16). Returns a message when that version has no runner (None = fine or unknown)."""
    if not actual or not cfg.carla_version or actual == cfg.carla_version:
        return None
    installed = runtime.installed_runner(actual)
    root = cfg.carla_roots.get(actual)
    if not root:
        running = runtime.running_carla_root()
        root = str(running) if running and runtime.carla_version_of(running) == actual else None
    if installed is None or not root:
        return (f"Máy đang chạy CARLA {actual} nhưng Bridge chưa có môi trường cho bản này (đang có: "
                f"{', '.join(runtime.installed_versions()) or cfg.carla_version}). "
                f"Chạy `scenario-forge-bridge setup-runner --carla {actual}` rồi chạy lại.")
    previous = cfg.carla_version
    cfg.runner_python, cfg.runner_root = installed
    cfg.carla_version, cfg.carla_root = actual, root
    cfg.carla_roots[actual] = root
    config_store.save(cfg)
    if log:
        log(f"CARLA đang chạy là {actual}: chuyển từ môi trường {previous} sang {actual}.")
    return None


def version_mismatch(cfg: BridgeConfig, log: Log | None = None) -> str | None:
    """Switches to the runner of the running CARLA server's version; message when there is none (None = fine or unknown)."""
    if not cfg.carla_version or not cfg.runner_python:
        return None
    actual = runtime.server_version(cfg.runner_python, cfg.carla_host, cfg.carla_port, cfg.carla_root or None)
    return match_runtime(cfg, actual, log)


def child_env(cfg: BridgeConfig) -> dict[str, str]:
    env = runtime.runner_env(cfg.carla_root or None, cfg.runner_root)
    # ScenarioRunner imports pkg_resources / distutils: their DeprecationWarnings were the only lines in the log of a
    # crashed run and read like the cause. They are noise.
    env["PYTHONWARNINGS"] = "ignore::DeprecationWarning"
    return env


# Repeated reachability checks go through the CARLA client (RPC handshake, then a clean disconnect): CARLA 0.9.15 under
# systemd crashed ("close: Bad file descriptor", Signal 11) within a minute of the Bridge's bare TCP connect-and-close
# probes, and ran for minutes without them.
RPC_PROBE_CODE = r"""
import sys
import carla
client = carla.Client(sys.argv[1], int(sys.argv[2]))
client.set_timeout(float(sys.argv[3]))
print(client.get_server_version())
"""
RPC_PROBE_TIMEOUT_S = 10


def probe_carla_rpc(cfg: BridgeConfig) -> CarlaProbe:
    """Blocking. CARLA reachability through the runner's `carla` client; the TCP probe until the runner is set up."""
    if not cfg.runner_python or not Path(cfg.runner_python).is_file():
        return probe_carla(cfg.carla_host, cfg.carla_port)
    try:
        done = subprocess.run(
            [cfg.runner_python, "-c", RPC_PROBE_CODE, cfg.carla_host, str(cfg.carla_port), str(RPC_PROBE_TIMEOUT_S)],
            env=child_env(cfg), capture_output=True, text=True, timeout=RPC_PROBE_TIMEOUT_S + 20,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return CarlaProbe(cfg.carla_host, cfg.carla_port, False, f"{type(exc).__name__}: {exc}"[:300])
    if done.returncode == 0:
        found = re.search(r"\d+\.\d+\.\d+", done.stdout or "")
        return CarlaProbe(cfg.carla_host, cfg.carla_port, True, version=found.group(0) if found else None)
    lines = (done.stderr or done.stdout or "").strip().splitlines()
    return CarlaProbe(cfg.carla_host, cfg.carla_port, False, (lines[-1] if lines else f"exit {done.returncode}")[:300])


# ---------------------------------------------------------------- XOSC and results


def prepare_xosc(xosc: str, names: tuple[str, ...] = CRITERIA, ads: str = NO_BRAIN) -> str:
    """Makes a Scenario Forge XOSC end and get judged under ScenarioRunner v0.9.16:

    - ScenarioRunner ignores the Storyboard StopTrigger except its criteria_* conditions (open_scenario.py:581);
      only an Act StopTrigger ends the scenario (open_scenario.py:492). Every Act without one gets the
      Storyboard's SimulationTimeCondition (else END_AFTER_S), otherwise a maneuver that never completes
      runs until the Bridge timeout. An Act also ends once its maneuvers are done, so each gets an event at its
      stop time that holds it open until then.
    - An Init RoutingAction keeps ScenarioRunner's init behavior RUNNING until the actor reaches the last waypoint,
      and the scenario cannot end before that (the "behavior" Parallel is SUCCESS_ON_ALL, open_scenario.py:513).
      Such routes move into the first Act as an event starting at once, so the Act StopTrigger cancels them.
    - ScenarioRunner reads RelativeTargetLane as lane changes from the actor's own lane (> 0 = left) and ignores
      entityRef (openscenario_parser.py:1383); "0" divides by zero. A "0" becomes ±1 toward the referenced entity.
    - criteria_<Name> conditions go into the Storyboard StopTrigger: without any, every run "passes".
    - `ads` other than NO_BRAIN: the ego gets that controller in the Init instead of any it had (ADS_CONTROLLERS).
      Its Act's hold event then starts after the Act's time limit, so no SpeedAction ever drives that ego.
    - ScenarioRunner builds those criteria for its ego vehicles only, and an ego is a Vehicle whose Property
      `type` is `ego_vehicle` (openscenario_configuration.py). With none, it prints "Nothing to analyze" and
      writes no report: the vehicle playing the hero (role_name hero, or named Ego) is marked as the ego.
    """
    root = ET.fromstring(xosc)
    header = root.find("FileHeader")
    if header is not None and header.get("description"):
        # ScenarioRunner names its JSON report after FileHeader.description: long UTF-8 titles hit Errno 36 on Linux.
        header.set("description", "ScenarioForge")
    _, incident_start_s = incident_facts(xosc)
    _ensure_ego(root)
    ads_start = parse_ads_start(xosc) if ads != NO_BRAIN else None
    if ads in ADS_NEED_START and ads_start is None:
        raise CaseFailed("ADS_START_UNAVAILABLE", (
            "Test case này chưa có điểm xuất phát đứng yên cho ADS: nó được sinh trước khi hệ thống hỗ trợ, hoặc làn phía "
            "sau ego quá ngắn để tăng tốc tới tốc độ của prompt. Sinh lại test case (chọn vị trí có đoạn đường dài hơn)."))
    storyboard = root.find("Storyboard")
    if storyboard is None:
        raise CaseFailed("INVALID_XOSC", "XOSC không có Storyboard")
    trigger = storyboard.find("StopTrigger")
    if trigger is None:
        trigger = ET.SubElement(storyboard, "StopTrigger")
    end_after = next((item.get("value") for item in trigger.iter("SimulationTimeCondition") if item.get("value")), None) or str(END_AFTER_S)

    _fix_lane_changes(storyboard)
    _assign_ads(root, storyboard, ads, ads_start)
    _drive_actors_exactly(root, storyboard, ads_start)
    if ads_start is not None:
        _start_standing(root, storyboard, ads_start)

    first_act = next(storyboard.iter("Act"), None)
    init_actions = storyboard.find("Init/Actions")
    if first_act is not None and init_actions is not None:
        for private in init_actions.findall("Private"):
            for action in [item for item in private.findall("PrivateAction") if item.find("RoutingAction") is not None]:
                private.remove(action)
                _insert_route_event(first_act, private.get("entityRef", ""), action)

    for act in storyboard.iter("Act"):
        if act.find("StopTrigger") is None:
            # OpenSCENARIO 1.0: Act = ManeuverGroup+, StartTrigger, StopTrigger? (StopTrigger comes last).
            cond = ET.SubElement(ET.SubElement(ET.SubElement(act, "StopTrigger"), "ConditionGroup"), "Condition",
                                 {"name": "ActEndAfterTime", "delay": "0", "conditionEdge": "rising"})
            ET.SubElement(ET.SubElement(cond, "ByValueCondition"), "SimulationTimeCondition", {"value": end_after, "rule": "greaterThan"})
        _stop_on_ego_collision(root, act)
        _guard_stand_still(act, ads, incident_start_s)
        _hold_until_stop(root, act)
        if ads != NO_BRAIN:
            _hold_after_stop(act)
        if ads_start is not None:
            _play_from_gate(act, ads_start)

    existing = {cond.get("name") for cond in trigger.iter("Condition")}
    missing = [name for name in names if f"criteria_{name}" not in existing]
    if missing:
        group = ET.SubElement(trigger, "ConditionGroup")
        for name in missing:
            cond = ET.SubElement(group, "Condition", {"name": f"criteria_{name}", "delay": "0", "conditionEdge": "rising"})
            ET.SubElement(ET.SubElement(cond, "ByValueCondition"), "ParameterCondition", {"parameterRef": "", "value": "", "rule": "lessThan"})
    ET.indent(root)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _stop_on_ego_collision(root: ET.Element, act: ET.Element) -> None:
    """Give saved and imported XOSC the same collision end condition as newly generated scenarios."""
    ego = next((item.get("name") for item in root.findall("Entities/ScenarioObject")
                if any(prop.get("name") == "type" and prop.get("value") == "ego_vehicle"
                       for prop in item.iter("Property"))), None)
    stop = act.find("StopTrigger")
    if ego is None or stop is None:
        return
    for condition in stop.findall("./ConditionGroup/Condition"):
        collision = condition.find("./ByEntityCondition/EntityCondition/CollisionCondition")
        refs = condition.findall("./ByEntityCondition/TriggeringEntities/EntityRef")
        if collision is not None and len(collision) == 0 and any(ref.get("entityRef") == ego for ref in refs):
            return
    condition = ET.SubElement(ET.SubElement(stop, "ConditionGroup"), "Condition", {
        "name": "EndActOnCollision", "delay": "0", "conditionEdge": "rising",
    })
    by_entity = ET.SubElement(condition, "ByEntityCondition")
    ET.SubElement(ET.SubElement(by_entity, "TriggeringEntities", {"triggeringEntitiesRule": "any"}),
                  "EntityRef", {"entityRef": ego})
    ET.SubElement(ET.SubElement(by_entity, "EntityCondition"), "CollisionCondition")


def _guard_stand_still(act: ET.Element, ads: str, incident_start_s: float | None) -> None:
    """StandStillCondition is for an ADS that braked to a stop after the hazard started. Never end a no-brain baseline
    run on standstill, and gate ADS standstill on SimulationTime > incident_start_s."""
    stop = act.find("StopTrigger")
    if stop is None:
        return
    for group in list(stop.findall("ConditionGroup")):
        if group.find(".//StandStillCondition") is None:
            continue
        if ads == NO_BRAIN:
            stop.remove(group)
            continue
        if incident_start_s and incident_start_s > 0 and group.find(".//SimulationTimeCondition") is None:
            after = ET.Element("Condition", {"name": "StandStillAfterIncident", "delay": "0", "conditionEdge": "rising"})
            ET.SubElement(ET.SubElement(after, "ByValueCondition"), "SimulationTimeCondition", {
                "value": format(incident_start_s, ".6f").rstrip("0").rstrip(".") or "0", "rule": "greaterThan",
            })
            group.insert(0, after)


def _hold_until_stop(root: ET.Element, act: ET.Element) -> None:
    """ScenarioRunner ends an Act once its maneuver groups are done, before the Act StopTrigger: a cut-in stopped
    as soon as the motorcycle changed lanes. A group whose event starts at the stop time keeps the Act running;
    its action re-sets the ego's initial speed (no effect)."""
    stop = act.find("StopTrigger")
    seconds = next((item.get("value") for item in stop.iter("SimulationTimeCondition") if item.get("value")), None) if stop is not None else None
    if seconds is None or any(event.get("name") == "HoldUntilEnd" for event in act.iter("Event")):
        return
    names = [item.get("name", "") for item in root.findall("Entities/ScenarioObject")]
    ego = next((name for name in names if name.lower() in ("hero", "ego", "ego_vehicle")), names[0] if names else None)
    if ego is None:
        return
    speed = next((node.get("value") for private in root.findall("Storyboard/Init/Actions/Private")
                  if private.get("entityRef") == ego for node in private.iter("AbsoluteTargetSpeed")), "0")
    group = ET.Element("ManeuverGroup", {"name": "Timeline", "maximumExecutionCount": "1"})
    ET.SubElement(ET.SubElement(group, "Actors", {"selectTriggeringEntities": "false"}), "EntityRef", {"entityRef": ego})
    event = ET.SubElement(ET.SubElement(group, "Maneuver", {"name": "HoldUntilEnd"}), "Event",
                          {"name": "HoldUntilEnd", "priority": "parallel"})
    speed_action = ET.SubElement(ET.SubElement(ET.SubElement(ET.SubElement(event, "Action", {"name": "KeepEgoSpeed"}),
                                                             "PrivateAction"), "LongitudinalAction"), "SpeedAction")
    ET.SubElement(speed_action, "SpeedActionDynamics", {"dynamicsShape": "step", "value": "0", "dynamicsDimension": "time"})
    ET.SubElement(ET.SubElement(speed_action, "SpeedActionTarget"), "AbsoluteTargetSpeed", {"value": speed})
    start = ET.SubElement(ET.SubElement(ET.SubElement(event, "StartTrigger"), "ConditionGroup"), "Condition",
                          {"name": "ScenarioEnd", "delay": "0", "conditionEdge": "rising"})
    ET.SubElement(ET.SubElement(start, "ByValueCondition"), "SimulationTimeCondition", {"value": seconds, "rule": "greaterThan"})
    # ManeuverGroups come before the Act's StartTrigger.
    children = list(act)
    position = next((index for index, child in enumerate(children) if child.tag == "StartTrigger"), len(children))
    act.insert(position, group)


# With an ADS, the event that holds an Act open starts this long after the Act's time limit: the StopTrigger ends the
# Act first, so its KeepEgoSpeed never acts on the ADS's ego.
HOLD_AFTER_STOP_S = 1.0


def _hold_after_stop(act: ET.Element) -> None:
    stop = act.find("StopTrigger")
    limit = next((item.get("value") for item in stop.iter("SimulationTimeCondition") if item.get("value")), None) if stop is not None else None
    if limit is None:
        return
    for event in act.iter("Event"):
        if event.get("name") == "HoldUntilEnd":
            for condition in event.iter("SimulationTimeCondition"):
                condition.set("value", format(float(limit) + HOLD_AFTER_STOP_S, "g"))


def _ensure_ego(root: ET.Element) -> None:
    objects = root.findall("Entities/ScenarioObject")
    if any(prop.get("name") == "type" and prop.get("value") == "ego_vehicle"
           for item in objects for prop in item.iter("Property")):
        return

    def is_hero(item: ET.Element) -> bool:
        return any(prop.get("name") == "role_name" and prop.get("value") == "hero" for prop in item.iter("Property"))

    hero = next((item for item in objects if item.find("Vehicle") is not None and is_hero(item)), None)
    hero = hero or next((item for item in objects if item.find("Vehicle") is not None
                         and (item.get("name") or "").lower() in ("ego", "hero", "ego_vehicle")), None)
    if hero is None:
        return
    vehicle = hero.find("Vehicle")
    properties = vehicle.find("Properties")
    if properties is None:
        properties = ET.SubElement(vehicle, "Properties")
    kind = next((prop for prop in properties.findall("Property") if prop.get("name") == "type"), None)
    if kind is None:
        ET.SubElement(properties, "Property", {"name": "type", "value": "ego_vehicle"})
    else:
        kind.set("value", "ego_vehicle")


def _assign_ads(root: ET.Element, storyboard: ET.Element, ads: str, ads_start: dict | None = None) -> None:
    """Hand the ego to the ADS controller (NO_BRAIN: NO_BRAIN_CONTROLLER): a ControllerAction in its Init
    (ScenarioRunner reads it there), replacing any controller the XOSC assigned. In a run from standstill the ADS
    runs inside ADS_GATE_MODULE, which starts the timeline at the gate; it gets going at 2 m/s² at most unless its
    own arguments say otherwise."""
    if ads != NO_BRAIN and ads not in ADS_CONTROLLERS:
        raise CaseFailed("UNKNOWN_ADS", f"Không có ADS '{ads}'. Chọn một trong: {', '.join(ADS_CHOICES)}")
    ego = next((item.get("name") for item in root.findall("Entities/ScenarioObject")
                if any(prop.get("name") == "type" and prop.get("value") == "ego_vehicle" for prop in item.iter("Property"))), None)
    actions = storyboard.find("Init/Actions")
    if ego is None or actions is None:
        if ads == NO_BRAIN:
            return  # nothing to drive: ScenarioRunner plays the file as it is
        raise CaseFailed("INVALID_XOSC", "XOSC không có xe ego hoặc Init để gắn ADS")
    private = next((item for item in actions.findall("Private") if item.get("entityRef") == ego), None)
    if private is None:
        private = ET.SubElement(actions, "Private", {"entityRef": ego})
    for action in [item for item in private.findall("PrivateAction") if item.find("ControllerAction") is not None]:
        private.remove(action)
    controller = NO_BRAIN_CONTROLLER if ads == NO_BRAIN else ADS_CONTROLLERS[ads]
    if ads_start is not None:
        gate = ads_start["gate"]
        inner = {"max_acceleration": "2.0", **controller}
        controller = {"module": ADS_GATE_MODULE, "gate_x": _text(gate["x"]), "gate_y": _text(gate["y"]),
                      "gate_yaw": _text(gate["yaw"]), "gate_speed": _text(ads_start["speed_mps"]),
                      "gate_tolerance": _text(ads_start["tolerance_mps"]),
                      **{f"inner_{key}": value for key, value in inner.items()}}
    private.insert(0, _controller_action(f"ScenarioForgeADS_{ads}", controller))


def _controller_action(name: str, properties: dict[str, str]) -> ET.Element:
    """A PrivateAction assigning a ScenarioRunner controller (module and its arguments)."""
    control = ET.Element("ControllerAction")
    controller = ET.SubElement(ET.SubElement(control, "AssignControllerAction"), "Controller", {"name": name})
    listed = ET.SubElement(controller, "Properties")
    for key, value in properties.items():
        ET.SubElement(listed, "Property", {"name": key, "value": value})
    # ScenarioRunner iterates this element unconditionally (openscenario_parser.get_controller): it must be present.
    override = ET.SubElement(control, "OverrideControllerValueAction")
    for tag in ("Throttle", "Brake", "Clutch", "ParkingBrake", "SteeringWheel"):
        ET.SubElement(override, tag, {"value": "0", "active": "false"})
    ET.SubElement(override, "Gear", {"number": "0", "active": "false"})
    action = ET.Element("PrivateAction")
    action.append(control)
    return action


def _drive_actors_exactly(root: ET.Element, storyboard: ET.Element, ads_start: dict | None = None) -> None:
    """Every vehicle but the ego, unless the XOSC gives it a controller, drives with NO_BRAIN_CONTROLLER: at exactly
    its speeds, slowing down at the strongest rate its SpeedActions give (linear over a time: the drop / that time).
    ScenarioRunner itself sets a new target speed at once and leaves the rate to the controller. In a run from
    standstill each vehicle of ads_start keeps pace with the ego until the gate (sync_* arguments)."""
    pace = (ads_start or {}).get("actors") or {}
    actions = storyboard.find("Init/Actions")
    if actions is None:
        return
    egos = {item.get("name") for item in root.findall("Entities/ScenarioObject")
            if any(prop.get("name") == "type" and prop.get("value") == "ego_vehicle" for prop in item.iter("Property"))}
    for item in root.findall("Entities/ScenarioObject"):
        name = item.get("name")
        if item.find("Vehicle") is None or name in egos:
            continue
        private = next((entry for entry in actions.findall("Private") if entry.get("entityRef") == name), None)
        if private is None or private.find("PrivateAction/ControllerAction") is not None:
            continue
        speed = _number(next((node.get("value") for node in private.iter("AbsoluteTargetSpeed")), "0"))
        changes = []
        for group in storyboard.iter("ManeuverGroup"):
            if [ref.get("entityRef") for ref in group.findall("Actors/EntityRef")] != [name]:
                continue
            for event in group.iter("Event"):
                action = event.find(".//SpeedAction")
                start = event.find("StartTrigger//SimulationTimeCondition")
                target = action.find(".//AbsoluteTargetSpeed") if action is not None else None
                if target is not None and start is not None:
                    changes.append((_number(start.get("value")), action.find("SpeedActionDynamics"), _number(target.get("value"))))
        rates = []
        for _, dynamics, target in sorted(changes, key=lambda change: change[0]):
            seconds = _number(dynamics.get("value")) if dynamics is not None and dynamics.get("dynamicsDimension") == "time" else 0
            if target < speed and seconds > 0:
                rates.append((speed - target) / seconds)
            speed = target
        controller = dict(NO_BRAIN_CONTROLLER)
        if rates:
            controller["max_deceleration"] = format(round(max(rates), 2), "g")
        if name in pace:
            gate = pace[name]["gate"]
            controller.update({"sync_ratio": _text(pace[name]["ratio"]), "sync_x": _text(gate["x"]),
                               "sync_y": _text(gate["y"])})
        private.insert(0, _controller_action(f"ScenarioForgeActor_{name}", controller))


def _text(value: float) -> str:
    text = format(float(value), ".6f").rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def parse_ads_start(xosc: str) -> dict | None:
    """The XOSC's sf_ads (agent app.scenario.ads: standing start, gate, pace of every vehicle); None in older files
    and when the lanes behind were too short for it."""
    try:
        root = ET.fromstring(xosc)
    except ET.ParseError:
        return None
    value = next((item.get("value") for item in root.iterfind("ParameterDeclarations/ParameterDeclaration")
                  if item.get("name") == "sf_ads"), None)
    try:
        found = json.loads(value) if value else None
    except ValueError:
        return None
    return found if isinstance(found, dict) and {"gate", "ego", "route", "speed_mps"} <= found.keys() else None


def _world_position(parent: ET.Element, pose: dict | list) -> None:
    """CARLA world coordinates as an OpenSCENARIO WorldPosition (right-handed: y and the heading negated)."""
    x, y, z, yaw = (pose["x"], pose["y"], pose.get("z", 0.0), pose.get("yaw", 0.0)) if isinstance(pose, dict) else (*pose[:3], 0.0)
    ET.SubElement(parent, "WorldPosition", {"x": _text(x), "y": _text(-y), "z": _text(z),
                                            "h": _text(-math.radians(yaw)), "p": "0", "r": "0"})


def _route(points: list) -> ET.Element:
    """A PrivateAction driving along `points` (the Init's routes move into the first Act, see prepare_xosc)."""
    action = ET.Element("PrivateAction")
    route = ET.SubElement(ET.SubElement(ET.SubElement(action, "RoutingAction"), "AssignRouteAction"), "Route",
                          {"name": "ScenarioForgeRoute", "closed": "false"})
    for point in points:
        _world_position(ET.SubElement(ET.SubElement(route, "Waypoint", {"routeStrategy": "shortest"}), "Position"), point)
    return action


def _start_standing(root: ET.Element, storyboard: ET.Element, ads_start: dict) -> None:
    """A run from standstill: the ego stands at its start, a run-up back from the gate, with its route and the prompt's
    speed as the speed to drive (set once the scenario runs: in the Init ScenarioRunner would give it that speed at
    once); every vehicle keeping pace with it starts as far back in proportion, with its route."""
    actions = storyboard.find("Init/Actions")
    ego = next((item.get("name") for item in root.findall("Entities/ScenarioObject")
                if any(prop.get("name") == "type" and prop.get("value") == "ego_vehicle" for prop in item.iter("Property"))), None)
    if actions is None or ego is None:
        return
    starts = {ego: (ads_start["ego"], ads_start["route"])}
    starts.update({name: (item["start"], item["route"]) for name, item in (ads_start.get("actors") or {}).items()})
    for private in actions.findall("Private"):
        found = starts.get(private.get("entityRef"))
        if found is None:
            continue
        position = private.find("PrivateAction/TeleportAction/Position")
        if position is not None:
            for child in list(position):
                position.remove(child)
            _world_position(position, found[0])
        if private.get("entityRef") == ego:
            for action in [item for item in private.findall("PrivateAction") if item.find("LongitudinalAction") is not None]:
                private.remove(action)
        private.append(_route(found[1]))
    act = next(storyboard.iter("Act"), None)
    if act is None:
        return
    group = ET.Element("ManeuverGroup", {"name": "AdsSetSpeed", "maximumExecutionCount": "1"})
    ET.SubElement(ET.SubElement(group, "Actors", {"selectTriggeringEntities": "false"}), "EntityRef", {"entityRef": ego})
    event = ET.SubElement(ET.SubElement(group, "Maneuver", {"name": "AdsSetSpeedManeuver"}), "Event",
                          {"name": "AdsSetSpeedEvent", "priority": "parallel"})
    speed = ET.SubElement(ET.SubElement(ET.SubElement(ET.SubElement(event, "Action", {"name": "AdsSetSpeed"}),
                                                      "PrivateAction"), "LongitudinalAction"), "SpeedAction")
    ET.SubElement(speed, "SpeedActionDynamics", {"dynamicsShape": "step", "value": "0", "dynamicsDimension": "time"})
    ET.SubElement(ET.SubElement(speed, "SpeedActionTarget"), "AbsoluteTargetSpeed", {"value": _text(ads_start["speed_mps"])})
    condition = ET.SubElement(ET.SubElement(ET.SubElement(event, "StartTrigger"), "ConditionGroup"), "Condition",
                              {"name": "AdsSetSpeedStart", "delay": "0", "conditionEdge": "rising"})
    ET.SubElement(ET.SubElement(condition, "ByValueCondition"), "SimulationTimeCondition", {"value": "0", "rule": "greaterThan"})
    act.insert(0, group)


def _play_from_gate(act: ET.Element, ads_start: dict) -> None:
    """A run from standstill plays the scenario's timeline from when the ego passes the gate: every time condition
    t > 0 of the Act (its events, its end, the event holding it open) becomes ADS_ELAPSED > t - gate_time. The Act
    also ends ADS_GATE_GRACE_S past twice the run-up time when the ego never gets there (an invalid run). It never
    ends on the ego standing still: it stands at the start, and ScenarioRunner AND-s conditions as "each was true
    once", so no condition can keep that standstill out."""
    gate_time = float(ads_start.get("gate_time_s") or 0.0)
    for condition in act.iter("Condition"):
        by_value = condition.find("ByValueCondition")
        timer = by_value.find("SimulationTimeCondition") if by_value is not None else None
        if timer is None or _number(timer.get("value")) <= 0:
            continue
        by_value.remove(timer)
        ET.SubElement(by_value, "ParameterCondition", {"parameterRef": ADS_ELAPSED, "rule": "greaterThan",
                                                       "value": _text(_number(timer.get("value")) - gate_time)})
    stop = act.find("StopTrigger")
    if stop is None:
        return
    for group in list(stop.findall("ConditionGroup")):
        if group.find(".//StandStillCondition") is not None:
            stop.remove(group)
    ego, gate = ads_start["ego"], ads_start["gate"]
    run_up = math.hypot(gate["x"] - ego["x"], gate["y"] - ego["y"])
    after_gate = max((_number(item.get("value")) for item in stop.iter("ParameterCondition")
                      if item.get("parameterRef") == ADS_ELAPSED), default=0.0)
    limit = 2 * run_up / max(float(ads_start["speed_mps"]), 0.1) + ADS_GATE_GRACE_S + after_gate
    condition = ET.SubElement(ET.SubElement(stop, "ConditionGroup"), "Condition",
                              {"name": "AdsNeverAtGate", "delay": "0", "conditionEdge": "rising"})
    ET.SubElement(ET.SubElement(condition, "ByValueCondition"), "SimulationTimeCondition",
                  {"value": _text(limit), "rule": "greaterThan"})


def _start_poses(storyboard: ET.Element) -> dict[str, tuple[float, float, float]]:
    """entity -> (x, y, h) of its Init TeleportAction WorldPosition (OpenSCENARIO frame)."""
    poses = {}
    for private in storyboard.findall("Init/Actions/Private"):
        position = private.find("PrivateAction/TeleportAction/Position/WorldPosition")
        if position is not None:
            poses[private.get("entityRef", "")] = tuple(float(position.get(key, 0) or 0) for key in ("x", "y", "h"))
    return poses


def _fix_lane_changes(storyboard: ET.Element) -> None:
    poses = _start_poses(storyboard)
    for group in storyboard.iter("ManeuverGroup"):
        mover = group.find("Actors/EntityRef")
        for target in group.iter("RelativeTargetLane"):
            if _number(target.get("value")) != 0:
                continue
            actor, reference = poses.get(mover.get("entityRef", "") if mover is not None else ""), poses.get(target.get("entityRef", ""))
            value = "1"  # left when the side is unknown: any non-zero value runs instead of crashing
            if actor and reference:
                # OpenSCENARIO is right-handed: the reference's left is (-sin h, cos h).
                dx, dy, heading = actor[0] - reference[0], actor[1] - reference[1], reference[2]
                left = dx * -math.sin(heading) + dy * math.cos(heading)
                value = "1" if left < 0 else "-1"
            target.set("value", value)


def _insert_route_event(act: ET.Element, entity: str, action: ET.Element) -> None:
    """ManeuverGroup (first in the Act, as OpenSCENARIO orders ManeuverGroup before StartTrigger) running `action` at once."""
    group = ET.Element("ManeuverGroup", {"maximumExecutionCount": "1", "name": f"MG_{entity}_route"})
    ET.SubElement(ET.SubElement(group, "Actors", {"selectTriggeringEntities": "false"}), "EntityRef", {"entityRef": entity})
    event = ET.SubElement(ET.SubElement(group, "Maneuver", {"name": f"Maneuver_{entity}_route"}), "Event",
                          {"name": f"Event_{entity}_route", "priority": "overwrite"})
    ET.SubElement(event, "Action", {"name": f"Action_{entity}_route"}).append(action)
    start = ET.SubElement(ET.SubElement(ET.SubElement(event, "StartTrigger"), "ConditionGroup"), "Condition",
                          {"name": f"{entity}RouteStart", "delay": "0", "conditionEdge": "rising"})
    ET.SubElement(ET.SubElement(start, "ByValueCondition"), "SimulationTimeCondition", {"value": "0", "rule": "greaterThan"})
    act.insert(0, group)


def parse_result(workdir: Path, exit_code: int | None, wall_ms: int) -> Outcome:
    """Reads the --json report of ScenarioRunner:
    {"scenario", "success", "criteria": [{"name", "actor", "optional", "expected", "actual", "success"}, …, {"name": "Duration", …}]}
    """
    # trace.json (TRACE_CODE) is written after the report: never take it for one.
    reports = sorted((path for path in workdir.glob("*.json") if path.name != TRACE_FILE), key=lambda path: path.stat().st_mtime)
    if "Traceback (most recent call last)" in log_tail(workdir):
        # An exception inside the scenario (e.g. an action ScenarioRunner cannot execute): any report is partial.
        raise CaseFailed("SCENARIO_RUNNER_ERROR", f"ScenarioRunner gặp lỗi khi chạy kịch bản (exit {exit_code}).\n{log_tail(workdir)}")
    if not reports:
        crashed = crash_message(exit_code)
        if crashed:
            raise CaseFailed("SCENARIO_RUNNER_CRASHED", f"{crashed}\n{log_tail(workdir)}".strip())
        raise CaseFailed("SCENARIO_RUNNER_ERROR", f"ScenarioRunner không tạo báo cáo (exit {exit_code}).\n{log_tail(workdir)}")
    data = json.loads(reports[-1].read_text(encoding="utf-8"))
    entries = data.get("criteria") or []
    criteria = [item for item in entries if item.get("name") != "Duration"]
    duration = next((item for item in entries if item.get("name") == "Duration"), None)
    collision_tests = [item for item in criteria if item.get("name") == "CollisionTest"]
    if not collision_tests:
        raise CaseFailed("SCENARIO_RUNNER_ERROR", "Báo cáo ScenarioRunner thiếu CollisionTest nên không thể đánh giá kết quả.")
    try:
        counts = [float(item["actual"]) for item in collision_tests]
    except (KeyError, TypeError, ValueError) as exc:
        raise CaseFailed("SCENARIO_RUNNER_ERROR", "CollisionTest không có số lần va chạm hợp lệ.") from exc
    if any(not math.isfinite(count) or count < 0 for count in counts):
        raise CaseFailed("SCENARIO_RUNNER_ERROR", "CollisionTest không có số lần va chạm hợp lệ.")
    collisions = sum(counts)
    scenario_s = _number(duration.get("actual")) if duration else None
    # This run judges ego safety by collision. Other ScenarioRunner criteria remain in metrics for diagnosis.
    # The exit code is not reliable (120 when stdout cannot be flushed).
    return Outcome(
        verdict="FAIL" if collisions > 0 else "PASS",
        exit_code=exit_code,
        duration_ms=int(scenario_s * 1000) if scenario_s else wall_ms,
        metrics={
            "collision": collisions > 0,
            "collision_count": int(collisions),
            "criteria": criteria,
            "scenario_duration_s": round(scenario_s, 3) if scenario_s else None,
            "wall_time_ms": wall_ms,
            "runner": "scenario_runner",
            "runner_success": bool(data.get("success")),
        },
    )


def incident_facts(xosc: str) -> tuple[str | None, float | None]:
    """(critical_actor, incident_start_s) from the XOSC's global parameters (agent render.py); None in older files."""
    try:
        root = ET.fromstring(xosc)
    except ET.ParseError:
        return None, None
    values = {item.get("name"): item.get("value") for item in root.iterfind("ParameterDeclarations/ParameterDeclaration")}
    try:
        start = float(values["incident_start_s"])
    except (KeyError, TypeError, ValueError):
        start = None
    return values.get("critical_actor") or None, start


def _is_valid_collision(event: dict) -> bool:
    if event.get("type") != "collision":
        return False
    kind = str(event.get("other_type") or "").lower()
    if kind in IGNORED_COLLISION_TYPES:
        return False
    impulse = event.get("impulse")
    if isinstance(impulse, (int, float)) and impulse < MIN_COLLISION_IMPULSE:
        return False
    return True


def judge(outcome: Outcome, trace: dict, critical: str, incident_start_s: float | None, ads: str = NO_BRAIN) -> None:
    """Unified collision & non-collision verdict:
    - Road/ground mesh contacts (static.road/ground/roadline) and sub-threshold micro-impulses are ignored.
    - Any first valid collision before `incident_start_s` (T0, the hazard) is INVALID: the corner case had not
      started, whatever was hit.
    - Baseline (no-brain): FAIL (valid collision) only when the first valid collision is with `critical`; hitting
      anything else first is INVALID.
    - ADS test run: FAIL when the ego collides with `critical`, OR collides with any obstacle/vehicle at or after
      `incident_start_s` (e.g. swerving into a guardrail).
    - PASS: zero valid collisions and the scenario ran up to or past `incident_start_s` (shorter runs are INVALID)."""
    actors = trace.get("actors") or {}
    raw_collisions = [event for event in (trace.get("events") or []) if event.get("type") == "collision"]
    non_road = [event for event in raw_collisions
                if str(event.get("other_type") or "").lower() not in IGNORED_COLLISION_TYPES]
    hits = [event for event in non_road if _is_valid_collision(event)]
    scenario_s = outcome.metrics.get("scenario_duration_s")
    outcome.metrics["critical_actor"] = critical
    if hits:
        first = hits[0]
        other = actors.get(str(first.get("other"))) or {}
        role = first.get("other_role") or other.get("role") or ""
        hit_name = role or other.get("type_id") or first.get("other_type") or "unknown"
        hit_t = first.get("t")
        outcome.metrics["collision"] = True
        outcome.metrics["collision_count"] = max(int(outcome.metrics.get("collision_count") or 0), len(hits))
        outcome.metrics["collision_with"] = hit_name
        before_hazard = incident_start_s is not None and isinstance(hit_t, (int, float)) and hit_t < incident_start_s
        if before_hazard:
            outcome.verdict = "INVALID"
            outcome.metrics["invalid_reason"] = (f"Ego va chạm {hit_name} lúc {hit_t:g} s, trước khi {critical} "
                                                 f"bắt đầu sự cố ({incident_start_s:g} s).")
        elif role == critical or ads != NO_BRAIN:
            outcome.verdict = "FAIL"
        else:
            outcome.verdict = "INVALID"
            outcome.metrics["invalid_reason"] = f"Ego va chạm {hit_name} trước, không phải {critical}."
    elif non_road and not hits:
        # Only sub-threshold micro-impulses occurred: treat as non-collision.
        outcome.metrics["collision"] = False
        outcome.metrics["collision_count"] = 0
        if incident_start_s is not None and scenario_s is not None and scenario_s < incident_start_s:
            outcome.verdict = "INVALID"
            outcome.metrics["invalid_reason"] = (f"Kịch bản kết thúc lúc {scenario_s:g} s, trước khi {critical} bắt đầu "
                                                 f"sự cố ({incident_start_s:g} s).")
        else:
            outcome.verdict = "PASS"
    elif outcome.metrics["collision"]:
        # ScenarioRunner's CollisionTest counted a real (non-road) collision that the trace missed: keep FAIL.
        return
    elif incident_start_s is not None and scenario_s is not None and scenario_s < incident_start_s:
        outcome.verdict = "INVALID"
        outcome.metrics["invalid_reason"] = (f"Kịch bản kết thúc lúc {scenario_s:g} s, trước khi {critical} bắt đầu "
                                             f"sự cố ({incident_start_s:g} s).")
    else:
        outcome.verdict = "PASS"


def gate_crossing(trace: dict, ads_start: dict) -> dict | None:
    """When the ego passed the gate (along its route, as the gate controller measures) in the trace: {"t_s", "speed_mps",
    "max_before_mps"} interpolated between the two frames around it; None when it never got there."""
    actors = trace.get("actors") or {}
    ego = next((key for key, item in actors.items() if str(item.get("role", "")).lower() in ("hero", "ego", "ego_vehicle")), None)
    gate = ads_start["gate"]
    yaw = math.radians(float(gate.get("yaw", 0.0)))
    route = [point[:2] for point in ads_start.get("route") or []]
    ruler = Ruler(route, (gate["x"], gate["y"])) if len(route) >= 2 else None
    before, top = None, 0.0
    for frame in trace.get("frames") or []:
        row = next((row for row in frame.get("a") or [] if str(row[0]) == ego), None)
        if row is None:
            continue
        if ruler is not None:
            ahead = ruler.to_mark(row[1], row[2])
        else:
            ahead = (gate["x"] - row[1]) * math.cos(yaw) + (gate["y"] - row[2]) * math.sin(yaw)
        t, speed = float(frame["t"]), float(row[4])
        if ahead <= 0:
            if before is None:
                return None  # already past it at the first frame: not a run from the standing start
            t0, ahead0, speed0 = before
            share = ahead0 / (ahead0 - ahead) if ahead0 > ahead else 1.0
            return {"t_s": round(t0 + share * (t - t0), 3), "speed_mps": round(speed0 + share * (speed - speed0), 2),
                    "max_before_mps": round(top, 2)}
        before, top = (t, ahead, speed), max(top, speed)
    return None


def _kmh(mps: float) -> str:
    return f"{mps * 3.6:.1f} km/h"


def judge_gate(outcome: Outcome, trace: dict | None, ads_start: dict) -> float | None:
    """A run from standstill counts only when the ego passed the gate at the prompt's speed (± the tolerance): that
    moment is T0 of the scenario, and its time is returned. Otherwise the run is INVALID (invalid_code): the ADS never
    got there (or there is no trace to tell), got there too slow or too fast, or slowed down before it."""
    target, tolerance = float(ads_start["speed_mps"]), float(ads_start.get("tolerance_mps") or 0.0)
    crossing = gate_crossing(trace, ads_start) if trace is not None else None
    if crossing is not None:
        outcome.metrics.update({"t0_s": crossing["t_s"], "ego_speed_at_t0_mps": crossing["speed_mps"]})
        if abs(crossing["speed_mps"] - target) <= tolerance:
            return crossing["t_s"]
        if crossing["max_before_mps"] >= target - tolerance and crossing["speed_mps"] < target - tolerance:
            code, reason = "INVALID_ADS_EARLY_SLOWDOWN", (
                f"ADS đã đạt {_kmh(crossing['max_before_mps'])} rồi giảm tốc trước T0: qua điểm bắt đầu với "
                f"{_kmh(crossing['speed_mps'])}, prompt yêu cầu {_kmh(target)} (± {_kmh(tolerance)}).")
        else:
            code, reason = "INVALID_ADS_SPEED", (
                f"Ego qua điểm bắt đầu (T0) với {_kmh(crossing['speed_mps'])}, prompt yêu cầu {_kmh(target)} "
                f"(± {_kmh(tolerance)}).")
    elif trace is None:
        code, reason = "INVALID_NO_TRACE", "Không có trace để xác định thời điểm ego qua điểm bắt đầu (T0)."
    else:
        code, reason = "INVALID_TIMEOUT", "Ego không tới được điểm bắt đầu (T0) của kịch bản."
    outcome.verdict = "INVALID"
    outcome.metrics.update({"invalid_code": code, "invalid_reason": reason})
    return None


def _number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def last_line(workdir: Path) -> str:
    try:
        lines = [line.strip() for line in log_tail(workdir).splitlines() if line.strip()]
    except OSError:
        return ""
    return lines[-1][:200] if lines else "(chưa có output)"


# "file.py:31: DeprecationWarning: …" plus the source line Python prints under it (indented).
_WARNING_LINE = re.compile(r"^\S+:\d+: \w*(?:Deprecation|Pending|User|Future)Warning: ")


def log_tail(workdir: Path) -> str:
    """Last part of ScenarioRunner's log, without Python warnings (older runners still print them)."""
    path = workdir / "runner.log"
    if not path.is_file():
        return ""
    kept: list[str] = []
    skip_source = False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if _WARNING_LINE.match(line):
            skip_source = True
            continue
        if skip_source and line.startswith((" ", "\t")):
            skip_source = False
            continue
        skip_source = False
        kept.append(line)
    return "\n".join(kept)[-LOG_TAIL_CHARS:]


def crash_message(exit_code: int | None) -> str | None:
    """Why ScenarioRunner died without a report when a signal killed it (negative exit code), else None."""
    if exit_code is None or exit_code >= 0:
        return None
    try:
        name = signal.Signals(-exit_code).name
    except ValueError:
        name = f"tín hiệu {-exit_code}"
    if name == "SIGSEGV":
        return ("ScenarioRunner bị dừng đột ngột (SIGSEGV, exit -11) trước khi tạo báo cáo: lỗi bộ nhớ trong thư viện CARLA. "
                "Thường do CARLA server vừa bị crash hoặc khởi động lại giữa lượt chạy, hoặc thư viện client carla không cùng "
                "phiên bản với server. Kiểm tra: scenario-forge-bridge check-carla, scenario-forge-bridge status (phiên bản CARLA "
                "của runner) và log của CARLA quanh thời điểm này.")
    return f"ScenarioRunner bị dừng bởi {name} (exit {exit_code}) trước khi tạo báo cáo."


# ---------------------------------------------------------------- one test case


def _free_port(default: int = 8050) -> int:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])
    except OSError:
        return default


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(KILL_GRACE_S)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def cleanup_world(cfg: BridgeConfig, log: Log | None = None) -> None:
    """Leaves CARLA asynchronous and without vehicles, walkers or sensors (CLEANUP_CODE). Never raises: a failed
    cleanup is logged and the case runs anyway."""
    problem = None
    try:
        done = subprocess.run([cfg.runner_python, "-c", CLEANUP_CODE, cfg.carla_host, str(cfg.carla_port)], env=child_env(cfg),
                              capture_output=True, text=True, timeout=CLEANUP_TIMEOUT_S)
        if done.returncode != 0:
            lines = [line for line in (done.stderr or done.stdout or "").splitlines() if line.strip()]
            problem = lines[-1][:200] if lines else f"exit {done.returncode}"
    except subprocess.TimeoutExpired:
        problem = f"quá {CLEANUP_TIMEOUT_S} giây"
    except OSError as exc:
        problem = str(exc)
    if problem and log:
        log(f"    ! Không dọn được world CARLA trước khi chạy ({problem}); vẫn chạy tiếp.")


def read_trace(workdir: Path) -> dict | None:
    """trace.json, or None when the recorder wrote none (or an unreadable one)."""
    try:
        data = json.loads((workdir / TRACE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# A validation trace travels inside validate.result (one WebSocket frame): longer recordings are left out.
VALIDATION_TRACE_MAX_BYTES = 4_000_000


def validation_trace(workdir: Path) -> str | None:
    """trace.json of a validation run, gzip + base64 for the JSON answer; None when absent, unreadable or too big."""
    try:
        raw = (workdir / TRACE_FILE).read_bytes()
        json.loads(raw)
    except (OSError, ValueError):
        return None
    packed = gzip.compress(raw, compresslevel=6)
    return base64.b64encode(packed).decode("ascii") if len(packed) <= VALIDATION_TRACE_MAX_BYTES else None


def run_case(cfg: BridgeConfig, case: dict, workdir: Path, log: Log | None = None, ads: str = NO_BRAIN, *,
             trace: bool = False, cancel: threading.Event | None = None) -> Outcome:
    """Blocking: runs one test case (call it in a thread), the ego driven by `ads`. Raises CaseFailed when there is
    no result. `trace`: also record trace.json (TRACE_CODE). `cancel` set: stop ScenarioRunner and raise CANCELLED."""
    if cancel is not None and cancel.is_set():
        raise CaseFailed("CANCELLED", "Phiên chạy đã bị huỷ")
    if workdir.exists():
        shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True)
    scenario = workdir / f"{case.get('case_key') or case['test_case_id']}.xosc"
    scenario.write_text(prepare_xosc(case["xosc"], ads=ads), encoding="utf-8")
    env = child_env(cfg)
    cleanup_world(cfg, log)

    camera = None
    # The default (shared) machine renders off screen: nobody watches its camera.
    if cfg.camera == "follow" and not cfg.shared:
        try:
            with open(workdir / "camera.log", "wb") as camera_log:
                camera = subprocess.Popen([cfg.runner_python, "-c", CAMERA_CODE, cfg.carla_host, str(cfg.carla_port)],
                                          cwd=workdir, env=env, stdout=camera_log, stderr=subprocess.STDOUT)
        except OSError:
            camera = None  # the camera is a convenience: the test case runs without it

    recorder = None
    if trace:
        try:
            with open(workdir / "trace.log", "wb") as trace_log:
                recorder = subprocess.Popen([cfg.runner_python, "-c", TRACE_CODE, cfg.carla_host, str(cfg.carla_port),
                                             str(workdir / TRACE_FILE), str(TRACE_HZ), str(case.get("map_name") or ""), ads],
                                            cwd=workdir, env=env, stdout=trace_log, stderr=subprocess.STDOUT)
        except OSError:
            recorder = None  # the trace is optional: the test case runs without it

    command = [cfg.runner_python, "scenario_runner.py", "--openscenario", str(scenario),
               "--host", cfg.carla_host, "--port", str(cfg.carla_port),
               "--trafficManagerPort", str(_free_port()), "--timeout", str(CARLA_CLIENT_TIMEOUT_S),
               # Synchronous at a fixed step: every controller, the gate and the trace see each 1/sim_hz s, whatever
               # the machine's load (asynchronous CARLA stepped 11-95 ms apart).
               "--sync", "--frameRate", str(cfg.sim_hz),
               "--json", "--outputDir", str(workdir)]
    started = time.monotonic()
    exit_code = None
    try:
        # Output goes to a file, never a pipe: a full or closed pipe hangs or breaks ScenarioRunner.
        with open(workdir / "runner.log", "wb") as runner_log:
            process = subprocess.Popen(command, cwd=cfg.runner_root, env=env, stdout=runner_log, stderr=subprocess.STDOUT)
            limit = int(case.get("timeout_s") or 300)
            poll = POLL_S if cancel is None else CANCEL_POLL_S
            exit_code, exited_at, next_progress = None, None, PROGRESS_EVERY_S
            while exit_code is None:
                elapsed = time.monotonic() - started
                if cancel is not None and cancel.is_set():
                    _stop(process)
                    raise CaseFailed("CANCELLED", "Phiên chạy đã bị huỷ")
                if elapsed >= limit:
                    _stop(process)
                    raise CaseFailed("TIMEOUT", f"Quá {limit} giây.\n{log_tail(workdir)}")
                try:
                    exit_code = process.wait(timeout=min(poll, limit - elapsed))
                except subprocess.TimeoutExpired:
                    elapsed = time.monotonic() - started
                    if exited_at is None and EXIT_MARKER in log_tail(workdir):
                        exited_at = elapsed
                    if exited_at is not None and elapsed - exited_at >= EXIT_GRACE_S:
                        # Done (usually after a Python exception) but not exiting: do not hold the queue until timeout.
                        _stop(process)
                        exit_code = process.returncode
                        break
                    if log and elapsed >= next_progress:
                        next_progress += PROGRESS_EVERY_S
                        log(f"    … {case.get('case_key')} đang chạy {int(elapsed)} s · {last_line(workdir)}")
    except OSError as exc:
        raise CaseFailed("SCENARIO_RUNNER_ERROR", f"Không chạy được {cfg.runner_python}: {exc}") from exc
    finally:
        if exit_code is None:
            # Stopped by the Bridge (timeout, cancel): ScenarioRunner left CARLA synchronous, frozen until the next case.
            cleanup_world(cfg, log)
        if camera is not None:
            _stop(camera)
        if recorder is not None:
            # It writes trace.json once ScenarioRunner has removed the ego; otherwise SIGTERM makes it write and exit.
            try:
                recorder.wait(0 if cancel is not None and cancel.is_set() else TRACE_SELF_EXIT_S)
            except subprocess.TimeoutExpired:
                _stop(recorder)
    outcome = parse_result(workdir, exit_code, int((time.monotonic() - started) * 1000))
    outcome.metrics["ego_driver"] = ads
    critical, incident_start_s = incident_facts(case["xosc"])
    recorded = read_trace(workdir) if trace else None
    ads_start = parse_ads_start(case["xosc"]) if ads != NO_BRAIN else None
    if ads_start is not None and trace:
        t0_s = judge_gate(outcome, recorded, ads_start)
        if t0_s is None:
            return outcome
        if incident_start_s is not None:
            incident_start_s = round(t0_s + incident_start_s - float(ads_start.get("gate_time_s") or 0.0), 3)
    if critical and recorded is not None:
        judge(outcome, recorded, critical, incident_start_s, ads=ads)
    min_ttc = ((recorded or {}).get("summary") or {}).get("min_ttc_s")
    if isinstance(min_ttc, (int, float)):
        outcome.metrics["min_ttc_seconds"] = min_ttc
    return outcome


# ---------------------------------------------------------------- runs


class RunExecutor:
    """Queues run.assign messages and runs their test cases one at a time.

    Lives for the whole `run` command (not one socket session): a reconnect does not stop a running case,
    and `send` goes through whichever socket is open at that moment.
    """

    def __init__(self, cfg: BridgeConfig, send: Send, log: Log, token: str | None = None) -> None:
        self.cfg, self.send, self.log, self.token = cfg, send, log, token
        self.queue: asyncio.Queue[dict] = asyncio.Queue()
        self.seen: set[int] = set()
        # run.cancel: runs never to report again. The event of the run in progress stops its ScenarioRunner.
        self.cancelled: set[int] = set()
        self.cancel_events: dict[int, threading.Event] = {}
        self.uploads: set[asyncio.Task] = set()
        # Reports not yet acknowledged by the backend, in send order: re-sent after every reconnect so a
        # dropped socket never loses a result (the backend handles repeats idempotently).
        self.unacked: dict[tuple, dict] = {}
        # One scenario at a time on this CARLA: test runs (queue) and agent's validate.request share it.
        self.carla = asyncio.Lock()

    @staticmethod
    def _key(kind: str, message: dict) -> tuple:
        return kind, message.get("run_id"), message.get("test_case_id")

    async def report(self, message: dict) -> None:
        if message.get("run_id") in self.cancelled:
            return  # the backend cancelled this run: no late results, no run.completed
        self.unacked[self._key(message["type"], message)] = message
        await self.send(message)

    def acknowledged(self, frame: dict) -> None:
        """ack (or a final error) from the backend for a report: stop re-sending it."""
        self.unacked.pop(self._key(str(frame.get("ref")), frame), None)

    async def resend_unacked(self) -> None:
        if self.unacked:
            self.log(f"Gửi lại {len(self.unacked)} kết quả chưa được máy chủ xác nhận.")
        for message in list(self.unacked.values()):
            await self.send(message)

    def cancel(self, message: dict) -> None:
        """run.cancel: stop the run's case in progress, skip the rest, drop it from the queue and its unsent reports."""
        run_id = message.get("run_id")
        if run_id is None or run_id in self.cancelled:
            return
        self.cancelled.add(run_id)
        self.unacked = {key: value for key, value in self.unacked.items() if key[1] != run_id}
        event = self.cancel_events.get(run_id)
        reason = f" ({message['reason']})" if message.get("reason") else ""
        if event is not None:
            event.set()
            self.log(f"[{run_id}] Máy chủ huỷ phiên chạy{reason}: dừng test case đang chạy, bỏ các case còn lại.")
        else:
            self.log(f"Máy chủ huỷ phiên chạy {run_id}{reason}: bỏ khỏi hàng đợi.")

    async def _match_runtime(self, probe: CarlaProbe) -> None:
        """CARLA may have been restarted as the other version since the last case: use that version's runner."""
        mismatch = await asyncio.to_thread(match_runtime, self.cfg, probe.version, self.log)
        if mismatch:
            raise CaseFailed("CARLA_VERSION_MISMATCH", mismatch)

    def stop_all(self) -> None:
        """The Bridge is exiting: stop the ScenarioRunner in progress instead of waiting for it."""
        for event in self.cancel_events.values():
            event.set()

    async def accept(self, message: dict) -> None:
        run_id = message["run_id"]
        if run_id in self.cancelled:
            self.log(f"Bỏ qua phiên chạy {run_id}: máy chủ đã huỷ phiên này.")
            return
        if run_id in self.seen:
            # The backend re-sends run.assign until it sees run.accepted, and again on every reconnect.
            await self.send({"type": "run.accepted", "run_id": run_id})
            return
        self.seen.add(run_id)
        ads = message.get("ads") or NO_BRAIN
        if ads not in ADS_CHOICES:
            # A backend offering an ADS this Bridge does not have yet: update the Bridge.
            self.log(f"Không chạy được phiên {run_id}: Bridge này chưa có ADS '{ads}'.")
            await self.report({"type": "run.rejected", "run_id": run_id, "reason": "UNKNOWN_ADS",
                               "message": f"Bridge chưa có ADS '{ads}' (có: {', '.join(ADS_CHOICES)}). Cập nhật Bridge rồi chạy lại."})
            return
        problems = runner_problems(self.cfg)
        if problems:
            self.log("Không chạy được phiên " + str(run_id) + ": " + "; ".join(problems))
            await self.report({"type": "run.rejected", "run_id": run_id, "reason": "RUNNER_NOT_READY", "message": "\n".join(problems)[:4000]})
            return
        mismatch = await asyncio.to_thread(version_mismatch, self.cfg, self.log)
        if mismatch:
            self.log(f"Không chạy được phiên {run_id}: {mismatch}")
            await self.report({"type": "run.rejected", "run_id": run_id, "reason": "CARLA_VERSION_MISMATCH", "message": mismatch})
            return
        await self.send({"type": "run.accepted", "run_id": run_id})
        count = len(message.get("test_cases") or [])
        self.log(f"Nhận phiên chạy {run_id}: {count} test case · ego: {ads}"
                 + (f" (đợi {self.queue.qsize()} phiên trước)" if self.queue.qsize() else ""))
        await self.queue.put(message)

    async def serve(self) -> None:
        while True:
            message = await self.queue.get()
            try:
                await self._run(message)
            except Exception as exc:  # noqa: BLE001 - one broken run must not stop the queue
                self.log(f"Lỗi khi chạy phiên {message.get('run_id')}: {exc}")

    async def _run(self, message: dict) -> None:
        run_id = message["run_id"]
        if run_id in self.cancelled:
            return  # cancelled while queued
        ads = message.get("ads") or NO_BRAIN
        cases = message.get("test_cases") or []
        self.cancel_events[run_id] = cancel = threading.Event()
        try:
            for index, case in enumerate(cases, 1):
                if cancel.is_set():
                    break
                self.log(f"[{run_id}] {index}/{len(cases)} {case.get('case_key')} · {case.get('map_name')} · ego: {ads}")
                result = await self._run_one(run_id, case, ads, cancel)
                if cancel.is_set():
                    break
                await self.report(result)
                if result["type"] == "job.completed":
                    self._upload_trace_later(run_id, case)
        finally:
            self.cancel_events.pop(run_id, None)
        if run_id in self.cancelled:
            self.log(f"[{run_id}] Đã dừng phiên chạy bị huỷ.")
            return
        if cancel.is_set():
            return  # stop_all: the Bridge is exiting, the run is not complete
        await self.report({"type": "run.completed", "run_id": run_id})
        self.log(f"[{run_id}] Xong phiên chạy.")

    @staticmethod
    def _workdir(run_id: int, case: dict) -> Path:
        return config_store.config_dir() / "runs" / str(run_id) / str(case.get("case_key") or case["test_case_id"])

    def _upload_trace_later(self, run_id: int, case: dict) -> None:
        """Sends trace.json after job.completed (the backend needs the result first), in the background."""
        path = self._workdir(run_id, case) / TRACE_FILE
        if not self.token or not path.is_file():
            return
        task = asyncio.create_task(self._upload_trace(run_id, case, path))
        self.uploads.add(task)
        task.add_done_callback(self.uploads.discard)

    async def _upload_trace(self, run_id: int, case: dict, path: Path) -> None:
        key = case.get("case_key") or case["test_case_id"]
        try:
            compressed = await asyncio.to_thread(lambda: gzip.compress(path.read_bytes(), compresslevel=6))
            if run_id in self.cancelled:
                return
            await asyncio.to_thread(
                api.upload_trace, self.cfg.server, self.token, run_id, case["test_case_id"], compressed,
                on_retry=lambda n, wait, why: self.log(f"    ↻ Gửi lại trace {key} (lần {n}) sau {wait} giây: {why}"),
            )
        except (api.BridgeApiError, OSError) as exc:
            self.log(f"    ! Không gửi được trace {key}: {exc}")
            return
        self.log(f"    Đã gửi trace {key}.")

    async def _run_one(self, run_id: int, case: dict, ads: str = NO_BRAIN, cancel: threading.Event | None = None) -> dict:
        base = {"run_id": run_id, "test_case_id": case["test_case_id"]}
        try:
            xosc = case.get("xosc") or ""
            if hashlib.sha256(xosc.encode("utf-8")).hexdigest() != case.get("xosc_sha256"):
                raise CaseFailed("XOSC_HASH_MISMATCH", "Nội dung XOSC nhận được không khớp xosc_sha256")
            async with self.carla:
                probe = await asyncio.to_thread(probe_carla_rpc, self.cfg)
                if not probe.reachable:
                    raise CaseFailed("CARLA_UNREACHABLE", f"Không kết nối được CARLA {probe.host}:{probe.port}: {probe.error}")
                await self._match_runtime(probe)
                if cancel is not None and cancel.is_set():
                    raise CaseFailed("CANCELLED", "Phiên chạy đã bị huỷ")
                await self.report({"type": "job.started", **base})
                workdir = self._workdir(run_id, case)
                outcome = await asyncio.to_thread(run_case, self.cfg, case, workdir, self.log, ads, trace=True, cancel=cancel)
        except CaseFailed as exc:
            if exc.code != "CANCELLED":
                self.log(f"  ✗ {case.get('case_key')}: {exc.code}")
            return {"type": "job.failed", **base, "error_code": exc.code, "error_message": (exc.message or None) and exc.message[-4000:]}
        except Exception as exc:  # noqa: BLE001 - report instead of losing the case
            self.log(f"  ✗ {case.get('case_key')}: {exc}")
            return {"type": "job.failed", **base, "error_code": "BRIDGE_ERROR", "error_message": f"{type(exc).__name__}: {exc}"[:4000]}
        collision = f", {outcome.metrics['collision_count']} va chạm" if outcome.metrics["collision"] else ""
        self.log(f"  ✓ {case.get('case_key')}: {outcome.verdict}{collision} ({outcome.duration_ms / 1000:.1f} s, ego: {ads})")
        return {"type": "job.completed", **base, "revision": case["revision"], "xosc_sha256": case["xosc_sha256"],
                "map_name": case.get("map_name"), "verdict": outcome.verdict, "exit_code": outcome.exit_code,
                "duration_ms": outcome.duration_ms, "metrics": outcome.metrics}

    async def validate(self, message: dict) -> dict:
        """validate.request from agent: run a just-generated XOSC once with the no-brain ego (it only keeps its lane
        and speed) and report whether it collided. Never raises: problems come back as status "error"."""
        request_id = str(message.get("request_id") or "")
        name = re.sub(r"[^A-Za-z0-9_-]", "", request_id)[:32] or "request"
        try:
            xosc = message.get("xosc") or ""
            if hashlib.sha256(xosc.encode("utf-8")).hexdigest() != message.get("xosc_sha256"):
                raise CaseFailed("XOSC_HASH_MISMATCH", "Nội dung XOSC nhận được không khớp xosc_sha256")
            problems = runner_problems(self.cfg)
            if problems:
                raise CaseFailed("RUNNER_NOT_READY", "; ".join(problems))
            if self.carla.locked():
                self.log(f"Kiểm tra kịch bản {name[:8]} cho agent: đợi lượt chạy đang dùng CARLA…")
            async with self.carla:
                probe = await asyncio.to_thread(probe_carla_rpc, self.cfg)
                if not probe.reachable:
                    raise CaseFailed("CARLA_UNREACHABLE", f"Không kết nối được CARLA {probe.host}:{probe.port}: {probe.error}")
                await self._match_runtime(probe)
                self.log(f"Kiểm tra kịch bản {name[:8]} cho agent (ego không phản ứng)…")
                case = {"case_key": "validate", "test_case_id": name, "xosc": xosc, "timeout_s": message.get("timeout_s") or 120}
                # Validations run one at a time: one folder keeps the last run for diagnosis without piling up.
                workdir = config_store.config_dir() / "validations" / "latest"
                # Same camera setting as test runs (cfg.camera): the CARLA window follows the ego unless set to off.
                # Always the no-brain ego, whatever ADS test runs use: the scenario is valid only if it then collides.
                # Recorded too: the test case page replays this run as its preview.
                outcome = await asyncio.to_thread(run_case, self.cfg, case, workdir, self.log, NO_BRAIN, trace=True)
        except CaseFailed as exc:
            self.log(f"  ✗ kiểm tra {name[:8]}: {exc.code}")
            return {"status": "error", "error_code": exc.code, "error_message": (exc.message or None) and exc.message[-4000:]}
        except Exception as exc:  # noqa: BLE001 - agent is waiting for an answer
            self.log(f"  ✗ kiểm tra {name[:8]}: {exc}")
            return {"status": "error", "error_code": "BRIDGE_ERROR", "error_message": f"{type(exc).__name__}: {exc}"[:4000]}
        # Valid only when the no-brain ego collides with the critical actor (judge: FAIL), not with a guard rail.
        collided = outcome.verdict == "FAIL"
        hit = outcome.metrics.get("collision_with")
        self.log(f"  ✓ kiểm tra {name[:8]}: {'va chạm' if collided else 'KHÔNG va chạm'}{f' ({hit})' if hit else ''} "
                 f"({outcome.duration_ms / 1000:.1f} s)")
        answer = {"status": "ok", "collision": collided, "collision_count": outcome.metrics["collision_count"],
                  "collision_with": hit, "scenario_duration_s": outcome.metrics["scenario_duration_s"],
                  "wall_time_ms": outcome.metrics["wall_time_ms"], "invalid_reason": outcome.metrics.get("invalid_reason")}
        packed = validation_trace(workdir)
        if packed is not None:
            answer["trace_gz_b64"] = packed
        return answer
