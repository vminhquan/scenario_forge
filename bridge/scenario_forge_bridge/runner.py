"""Simulator Runner: chạy các test case của một run.assign trên CARLA của máy này bằng ScenarioRunner.

Hợp đồng: docs/07-bridge-va-chay-kich-ban.md. Mỗi test case chạy trong một tiến trình con riêng
(`<runner_python> scenario_runner.py --openscenario …`). Lý do: bản Bridge đóng gói không có gói `carla`, còn
ScenarioRunner gọi sys.exit và giữ state của py_trees, nên không được chạy chung tiến trình với Bridge.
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

# Ai lái ego trong một test run: trường `ads` của run.assign, chọn ở màn hình Test Suite (ADS_OPTIONS của backend;
# None với các run cũ). Các lần chạy kiểm tra cho agent luôn dùng NO_BRAIN: ego giữ làn, giữ đúng tốc độ của kịch bản
# và không bao giờ phản ứng (NO_BRAIN_CONTROLLER).
# ScenarioRunner v0.9.15/16 từ chối --agent khi dùng --openscenario ("Agents are currently only compatible with route
# scenarios"), nên ADS là một OpenSCENARIO controller của nó, gắn cho ego trong Init (ControllerAction).
NO_BRAIN = "no-brain"
# scenario_forge_vehicle_control.py: vật lý CARLA dọc làn (NpcVehicleControl), đặt lại vận tốc ngang khi lệch khỏi tốc
# độ kế hoạch; không bao giờ phản ứng. Mọi xe khác trong kịch bản cũng chạy bằng controller này, giảm tốc theo mức XOSC
# cho (max_deceleration). ScenarioRunner import module được truyền dưới dạng đường dẫn .py.
NO_BRAIN_CONTROLLER = {"module": str(Path(__file__).with_name("scenario_forge_vehicle_control.py"))}
ADS_CONTROLLERS: dict[str, dict[str, str]] = {
    # srunner/scenariomanager/actorcontrols/simple_vehicle_control.py: bám làn ở tốc độ của kịch bản và phanh khi có
    # xe, xe đạp, người đi bộ phía trước (sensor.other.obstacle, chỉ kênh phía trước, không đánh lái tránh).
    # Bỏ qua đèn giao thông: pha đèn không thuộc kịch bản và sẽ làm các lần chạy khác nhau.
    "simple": {"module": "simple_vehicle_control", "consider_obstacles": "true", "max_deceleration": "8.0"},
    # No-brain xuất phát từ đứng yên: tăng tốc 2 m/s² tới tốc độ của kịch bản và không bao giờ phản ứng. Chạy với nó
    # cho thấy xuất phát đứng yên vẫn khớp prompt tại gate (đâm vào critical actor như kế hoạch).
    "cruise": {**NO_BRAIN_CONTROLLER, "max_acceleration": "2.0"},
}
ADS_CHOICES = (NO_BRAIN, *ADS_CONTROLLERS)
# ADS cần điểm xuất phát đứng yên của XOSC (sf_ads): không chạy được theo timeline của no-brain.
ADS_NEED_START = frozenset({"cruise"})
# scenario_forge_ads_gate.py bọc ADS của lần chạy xuất phát từ đứng yên: bắt đầu timeline của kịch bản khi ego qua gate
# với tốc độ của prompt (tham số toàn cục ADS_ELAPSED, số giây kể từ lúc đó).
ADS_GATE_MODULE = str(Path(__file__).with_name("scenario_forge_ads_gate.py"))
ADS_ELAPSED = "sf_t0_elapsed"
# Thời gian thêm, ngoài hai lần thời gian chạy đà ở tốc độ prompt, để lần chạy từ đứng yên tới được gate.
ADS_GATE_GRACE_S = 30.0

# Không có điều kiện criteria_* trong StopTrigger thì ScenarioRunner in "Nothing to analyze" và cho qua.
CRITERIA = ("CollisionTest",)
# --timeout của scenario_runner.py: CARLA client chờ simulator bao lâu (tải map chậm).
CARLA_CLIENT_TIMEOUT_S = 60
# Thời điểm kết thúc Act khi XOSC không cho (giây mô phỏng).
END_AFTER_S = 60
KILL_GRACE_S = 10
# Khi kịch bản đang chạy, cứ chừng này lại log thời gian đã chạy và dòng output cuối (cho thấy đang kẹt ở đâu).
PROGRESS_EVERY_S = 30
# ScenarioRunner in dòng này khi xong; sau một exception, watchdog thread của nó có thể giữ tiến trình sống.
EXIT_MARKER = "No more scenarios .... Exiting"
EXIT_GRACE_S = 15
POLL_S = 5
# Khi có cancel event, vòng chờ thức dậy theo chu kỳ này, để run.cancel dừng ScenarioRunner trong khoảng một giây.
CANCEL_POLL_S = 0.5
LOG_TAIL_CHARS = 3000
CLEANUP_TIMEOUT_S = 20
# Trace recorder (TRACE_CODE): số mẫu mỗi giây mô phỏng, và thời gian nó được phép dùng để tự nhận ra ego đã mất và
# ghi trace.json sau khi ScenarioRunner thoát, trước khi bị SIGTERM.
TRACE_HZ = 100
TRACE_SELF_EXIT_S = 3
TRACE_FILE = "trace.json"
# Tiếp xúc với mesh mặt đường/mặt đất, hoặc rung của physics solver dưới ngưỡng, không phải va chạm với xe/vật cản.
IGNORED_COLLISION_TYPES = frozenset({"static.road", "static.ground", "static.roadline"})
MIN_COLLISION_IMPULSE = 5.0

# Chạy trong Python của runner khi kịch bản đang chạy: giữ camera cửa sổ CARLA theo ego ("hero" / "Ego"), và lùi ra
# để thấy cả hai xe khi có actor khác tới gần trong 30 m. Thoát khi ego không còn.
# Camera đặt thấp (cao hơn mặt đường của ego vài mét, nhìn gần như ngang): đặt cao hơn thì trong hầm camera nằm trên
# trần và không thấy gì.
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

# Chạy trong Python của runner trước mỗi test case và mỗi lần kiểm tra. Một case bị huỷ hoặc quá giờ (hoặc
# ScenarioRunner bị crash) có thể để world ở sync mode, khi đó không gì chuyển động cho tới khi có client tick, và để
# lại xe, người đi bộ, sensor trên map. Không động vào traffic manager: nó sống trong tiến trình ScenarioRunner và mất
# theo tiến trình đó (lần chạy sau tạo cái mới), nên hỏi tới nó ở đây chỉ làm khởi động thêm một cái mới.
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

# Chạy trong Python của runner, song song với ScenarioRunner trong test run, và ghi trace.v1
# (docs/07-bridge-va-chay-kich-ban.md) vào argv[3]. Script chờ ego (role_name hero / ego), lấy mẫu mọi xe và người đi
# bộ trong world.on_tick cứ mỗi round(1 / (hz * fixed_delta)) tick, ghi các va chạm của ego bằng sensor.other.collision
# riêng, rồi ghi file khi ego biến mất (ScenarioRunner dọn dẹp) hoặc khi nhận SIGTERM (Bridge dừng nó), sau đó thoát.
# Các giá trị xấp xỉ trong summary (vị trí là gốc của actor, không phải tâm bounding box):
# - min_distance_m: khoảng cách tâm trừ nửa chiều dài của cả hai, nhỏ nhất là 0.
# - min_ttc_s: với actor phía trước ego (theo hướng của ego) và lệch ngang trong 2.5 m, lấy khoảng hở (khoảng cách
#   dọc trừ nửa chiều dài) chia cho tốc độ tiếp cận dọc hướng ego; chỉ tính khi tiếp cận nhanh hơn 0.1 m/s.
# Vị trí actor lấy từ WorldSnapshot của tick (không gọi RPC trong callback); vòng chính tìm actor mới. Lấy mẫu giữ
# `lock`, vòng chính cũng lấy lock này để thêm actor và ghi file.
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
    """Không chạy được test case: báo về dạng job.failed với mã lỗi này."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code, self.message = code, message


@dataclass
class Outcome:
    verdict: str
    exit_code: int | None
    duration_ms: int
    metrics: dict


# ---------------------------------------------------------------- môi trường


def runner_problems(cfg: BridgeConfig) -> list[str]:
    """Những gì còn thiếu để chạy kịch bản (danh sách rỗng = sẵn sàng). Bản thân CARLA được kiểm tra theo từng test case."""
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
    """CARLA server đang chạy bản `actual`: trỏ cfg vào runner đã cài cho bản đó (một máy có thể có cả 0.9.15 và 0.9.16).

    Trả về message khi bản đó chưa có runner (None = ổn hoặc không xác định).
    """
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
    """Chuyển sang runner của phiên bản CARLA server đang chạy. Trả về message khi không có (None = ổn hoặc không xác định)."""
    if not cfg.carla_version or not cfg.runner_python:
        return None
    actual = runtime.server_version(cfg.runner_python, cfg.carla_host, cfg.carla_port, cfg.carla_root or None)
    return match_runtime(cfg, actual, log)


def child_env(cfg: BridgeConfig) -> dict[str, str]:
    env = runtime.runner_env(cfg.carla_root or None, cfg.runner_root)
    # ScenarioRunner import pkg_resources / distutils: DeprecationWarning của chúng từng là những dòng duy nhất trong log
    # của một lần chạy bị crash, trông như nguyên nhân. Thực ra chỉ là nhiễu.
    env["PYTHONWARNINGS"] = "ignore::DeprecationWarning"
    return env


# Các lần kiểm tra kết nối lặp lại đi qua CARLA client (RPC handshake, rồi ngắt kết nối gọn): CARLA 0.9.15 chạy dưới
# systemd bị crash ("close: Bad file descriptor", Signal 11) trong vòng một phút khi Bridge probe bằng TCP mở rồi đóng
# trần, và chạy được nhiều phút khi không có các probe đó.
RPC_PROBE_CODE = r"""
import sys
import carla
client = carla.Client(sys.argv[1], int(sys.argv[2]))
client.set_timeout(float(sys.argv[3]))
print(client.get_server_version())
"""
RPC_PROBE_TIMEOUT_S = 10


def probe_carla_rpc(cfg: BridgeConfig) -> CarlaProbe:
    """Chặn. Kiểm tra kết nối CARLA qua `carla` client của runner; dùng probe TCP cho tới khi cài runner."""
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


# ---------------------------------------------------------------- XOSC và kết quả


def prepare_xosc(xosc: str, names: tuple[str, ...] = CRITERIA, ads: str = NO_BRAIN) -> str:
    """Sửa XOSC của Scenario Forge để kịch bản kết thúc và được chấm điểm dưới ScenarioRunner v0.9.16:

    - ScenarioRunner bỏ qua StopTrigger của Storyboard, trừ các điều kiện criteria_* (open_scenario.py:581).
      Chỉ StopTrigger của Act mới kết thúc kịch bản (open_scenario.py:492). Mỗi Act chưa có thì nhận
      SimulationTimeCondition của Storyboard (nếu không có thì END_AFTER_S). Nếu không, một maneuver không bao giờ
      xong sẽ chạy tới timeout của Bridge. Act cũng kết thúc khi các maneuver của nó xong, nên mỗi Act được thêm một
      event tại thời điểm dừng để giữ Act mở tới lúc đó.
    - RoutingAction trong Init giữ init behavior của ScenarioRunner ở RUNNING tới khi actor tới waypoint cuối, và kịch
      bản không thể kết thúc trước đó (Parallel "behavior" là SUCCESS_ON_ALL, open_scenario.py:513). Các route này
      được chuyển vào Act đầu tiên thành một event bắt đầu ngay, để StopTrigger của Act huỷ được chúng.
    - ScenarioRunner hiểu RelativeTargetLane là số lần đổi làn tính từ làn của chính actor (> 0 = trái) và bỏ qua
      entityRef (openscenario_parser.py:1383); "0" gây chia cho 0. Giá trị "0" được đổi thành ±1 về phía entity được
      tham chiếu.
    - Các điều kiện criteria_<Name> được đưa vào StopTrigger của Storyboard: thiếu chúng thì mọi lần chạy đều "pass".
    - `ads` khác NO_BRAIN: ego nhận controller đó trong Init, thay cho controller cũ (ADS_CONTROLLERS). Event giữ Act
      khi đó bắt đầu sau giới hạn thời gian của Act, nên không SpeedAction nào điều khiển ego đó.
    - ScenarioRunner chỉ tạo các criteria đó cho xe ego, và ego là một Vehicle có Property `type` là `ego_vehicle`
      (openscenario_configuration.py). Không có ego thì nó in "Nothing to analyze" và không ghi báo cáo: xe đóng vai
      hero (role_name hero, hoặc tên Ego) được đánh dấu là ego.
    """
    root = ET.fromstring(xosc)
    header = root.find("FileHeader")
    if header is not None and header.get("description"):
        # ScenarioRunner đặt tên báo cáo JSON theo FileHeader.description: tiêu đề UTF-8 dài gặp Errno 36 trên Linux.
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
    end_after = _time_limit(trigger) or str(END_AFTER_S)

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
            # OpenSCENARIO 1.0: Act = ManeuverGroup+, StartTrigger, StopTrigger? (StopTrigger đứng cuối).
            _time_condition(ET.SubElement(act, "StopTrigger"), "ActEndAfterTime", end_after)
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


def _is_ego(item: ET.Element) -> bool:
    return any(prop.get("name") == "type" and prop.get("value") == "ego_vehicle" for prop in item.iter("Property"))


def _ego_name(root: ET.Element) -> str | None:
    """Tên ScenarioObject đầu tiên được đánh dấu là ego (Property `type` = `ego_vehicle`)."""
    return next((item.get("name") for item in root.findall("Entities/ScenarioObject") if _is_ego(item)), None)


def _time_limit(trigger: ET.Element | None) -> str | None:
    """Giá trị của SimulationTimeCondition đầu tiên có value trong `trigger`."""
    if trigger is None:
        return None
    return next((item.get("value") for item in trigger.iter("SimulationTimeCondition") if item.get("value")), None)


def _time_condition(parent: ET.Element, name: str, value: str) -> None:
    """Thêm vào `parent` một ConditionGroup với điều kiện SimulationTime > `value`."""
    condition = ET.SubElement(ET.SubElement(parent, "ConditionGroup"), "Condition",
                              {"name": name, "delay": "0", "conditionEdge": "rising"})
    ET.SubElement(ET.SubElement(condition, "ByValueCondition"), "SimulationTimeCondition", {"value": value, "rule": "greaterThan"})


def _event_group(group_attrs: dict[str, str], entity: str, maneuver: str, event_attrs: dict[str, str]) -> tuple[ET.Element, ET.Element]:
    """ManeuverGroup của `entity` với một Maneuver và một Event. Trả về (group, event)."""
    group = ET.Element("ManeuverGroup", group_attrs)
    ET.SubElement(ET.SubElement(group, "Actors", {"selectTriggeringEntities": "false"}), "EntityRef", {"entityRef": entity})
    event = ET.SubElement(ET.SubElement(group, "Maneuver", {"name": maneuver}), "Event", event_attrs)
    return group, event


def _speed_action(event: ET.Element, name: str, value: str) -> None:
    """Thêm vào `event` một Action đặt ngay tốc độ `value` (SpeedAction dạng step)."""
    speed = ET.SubElement(ET.SubElement(ET.SubElement(ET.SubElement(event, "Action", {"name": name}),
                                                      "PrivateAction"), "LongitudinalAction"), "SpeedAction")
    ET.SubElement(speed, "SpeedActionDynamics", {"dynamicsShape": "step", "value": "0", "dynamicsDimension": "time"})
    ET.SubElement(ET.SubElement(speed, "SpeedActionTarget"), "AbsoluteTargetSpeed", {"value": value})


def _stop_on_ego_collision(root: ET.Element, act: ET.Element) -> None:
    """Cho XOSC đã lưu và XOSC import cùng điều kiện kết thúc khi va chạm như kịch bản mới sinh."""
    ego = _ego_name(root)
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
    """StandStillCondition dành cho ADS đã phanh tới dừng sau khi tình huống nguy hiểm bắt đầu.

    Không bao giờ kết thúc lần chạy baseline no-brain vì đứng yên. Với ADS, chỉ tính đứng yên khi
    SimulationTime > incident_start_s.
    """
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
    """ScenarioRunner kết thúc Act khi các maneuver group của nó xong, trước StopTrigger của Act: một cut-in từng dừng
    ngay khi xe máy đổi làn xong. Một group có event bắt đầu tại thời điểm dừng sẽ giữ Act chạy tiếp; action của nó
    đặt lại tốc độ ban đầu của ego (không có tác dụng gì).
    """
    seconds = _time_limit(act.find("StopTrigger"))
    if seconds is None or any(event.get("name") == "HoldUntilEnd" for event in act.iter("Event")):
        return
    names = [item.get("name", "") for item in root.findall("Entities/ScenarioObject")]
    ego = next((name for name in names if name.lower() in ("hero", "ego", "ego_vehicle")), names[0] if names else None)
    if ego is None:
        return
    speed = next((node.get("value") for private in root.findall("Storyboard/Init/Actions/Private")
                  if private.get("entityRef") == ego for node in private.iter("AbsoluteTargetSpeed")), "0")
    group, event = _event_group({"name": "Timeline", "maximumExecutionCount": "1"}, ego, "HoldUntilEnd",
                                {"name": "HoldUntilEnd", "priority": "parallel"})
    _speed_action(event, "KeepEgoSpeed", speed)
    _time_condition(ET.SubElement(event, "StartTrigger"), "ScenarioEnd", seconds)
    # Các ManeuverGroup đứng trước StartTrigger của Act.
    children = list(act)
    position = next((index for index, child in enumerate(children) if child.tag == "StartTrigger"), len(children))
    act.insert(position, group)


# Khi có ADS, event giữ Act mở bắt đầu muộn chừng này sau giới hạn thời gian của Act: StopTrigger kết thúc Act trước,
# nên KeepEgoSpeed của nó không bao giờ tác động lên ego do ADS lái.
HOLD_AFTER_STOP_S = 1.0


def _hold_after_stop(act: ET.Element) -> None:
    limit = _time_limit(act.find("StopTrigger"))
    if limit is None:
        return
    for event in act.iter("Event"):
        if event.get("name") == "HoldUntilEnd":
            for condition in event.iter("SimulationTimeCondition"):
                condition.set("value", format(float(limit) + HOLD_AFTER_STOP_S, "g"))


def _ensure_ego(root: ET.Element) -> None:
    objects = root.findall("Entities/ScenarioObject")
    if any(_is_ego(item) for item in objects):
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
    """Giao ego cho controller ADS (NO_BRAIN: NO_BRAIN_CONTROLLER).

    Thêm một ControllerAction trong Init của ego (ScenarioRunner đọc ở đó), thay cho mọi controller XOSC đã gắn. Trong
    lần chạy từ đứng yên, ADS chạy bên trong ADS_GATE_MODULE, module này bắt đầu timeline tại gate; ADS tăng tốc tối
    đa 2 m/s², trừ khi tham số riêng của nó nói khác.
    """
    if ads != NO_BRAIN and ads not in ADS_CONTROLLERS:
        raise CaseFailed("UNKNOWN_ADS", f"Không có ADS '{ads}'. Chọn một trong: {', '.join(ADS_CHOICES)}")
    ego = _ego_name(root)
    actions = storyboard.find("Init/Actions")
    if ego is None or actions is None:
        if ads == NO_BRAIN:
            return  # không có gì để lái: ScenarioRunner chạy file như cũ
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
    """Một PrivateAction gắn controller của ScenarioRunner (module và các tham số)."""
    control = ET.Element("ControllerAction")
    controller = ET.SubElement(ET.SubElement(control, "AssignControllerAction"), "Controller", {"name": name})
    listed = ET.SubElement(controller, "Properties")
    for key, value in properties.items():
        ET.SubElement(listed, "Property", {"name": key, "value": value})
    # ScenarioRunner luôn duyệt phần tử này (openscenario_parser.get_controller): bắt buộc phải có.
    override = ET.SubElement(control, "OverrideControllerValueAction")
    for tag in ("Throttle", "Brake", "Clutch", "ParkingBrake", "SteeringWheel"):
        ET.SubElement(override, tag, {"value": "0", "active": "false"})
    ET.SubElement(override, "Gear", {"number": "0", "active": "false"})
    action = ET.Element("PrivateAction")
    action.append(control)
    return action


def _drive_actors_exactly(root: ET.Element, storyboard: ET.Element, ads_start: dict | None = None) -> None:
    """Mọi xe trừ ego, nếu XOSC chưa gắn controller, sẽ chạy bằng NO_BRAIN_CONTROLLER.

    Xe chạy đúng tốc độ của nó, giảm tốc theo mức mạnh nhất mà các SpeedAction cho (tuyến tính theo thời gian: mức
    giảm / thời gian đó). Bản thân ScenarioRunner đặt target speed mới ngay lập tức và để controller lo mức thay đổi.
    Trong lần chạy từ đứng yên, mỗi xe trong ads_start chạy theo nhịp ego tới gate (tham số sync_*).
    """
    pace = (ads_start or {}).get("actors") or {}
    actions = storyboard.find("Init/Actions")
    if actions is None:
        return
    egos = {item.get("name") for item in root.findall("Entities/ScenarioObject") if _is_ego(item)}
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
    """sf_ads của XOSC (agent app.scenario.ads: điểm xuất phát đứng yên, gate, nhịp của từng xe).

    None với file cũ, và khi làn phía sau quá ngắn.
    """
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
    """Toạ độ world của CARLA dưới dạng WorldPosition của OpenSCENARIO (hệ tay phải: đổi dấu y và heading)."""
    x, y, z, yaw = (pose["x"], pose["y"], pose.get("z", 0.0), pose.get("yaw", 0.0)) if isinstance(pose, dict) else (*pose[:3], 0.0)
    ET.SubElement(parent, "WorldPosition", {"x": _text(x), "y": _text(-y), "z": _text(z),
                                            "h": _text(-math.radians(yaw)), "p": "0", "r": "0"})


def _route(points: list) -> ET.Element:
    """Một PrivateAction chạy dọc `points` (các route trong Init được chuyển vào Act đầu tiên, xem prepare_xosc)."""
    action = ET.Element("PrivateAction")
    route = ET.SubElement(ET.SubElement(ET.SubElement(action, "RoutingAction"), "AssignRouteAction"), "Route",
                          {"name": "ScenarioForgeRoute", "closed": "false"})
    for point in points:
        _world_position(ET.SubElement(ET.SubElement(route, "Waypoint", {"routeStrategy": "shortest"}), "Position"), point)
    return action


def _start_standing(root: ET.Element, storyboard: ET.Element, ads_start: dict) -> None:
    """Lần chạy từ đứng yên: ego đứng ở điểm xuất phát, lùi về sau gate một đoạn chạy đà, có route và lấy tốc độ của
    prompt làm tốc độ cần chạy.

    Tốc độ này được đặt khi kịch bản đã chạy: nếu đặt trong Init thì ScenarioRunner sẽ cho ego tốc độ đó ngay lập tức.
    Mọi xe chạy theo nhịp ego xuất phát lùi về sau theo cùng tỉ lệ, kèm route của nó.
    """
    actions = storyboard.find("Init/Actions")
    ego = _ego_name(root)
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
    group, event = _event_group({"name": "AdsSetSpeed", "maximumExecutionCount": "1"}, ego, "AdsSetSpeedManeuver",
                                {"name": "AdsSetSpeedEvent", "priority": "parallel"})
    _speed_action(event, "AdsSetSpeed", _text(ads_start["speed_mps"]))
    _time_condition(ET.SubElement(event, "StartTrigger"), "AdsSetSpeedStart", "0")
    act.insert(0, group)


def _play_from_gate(act: ET.Element, ads_start: dict) -> None:
    """Lần chạy từ đứng yên phát timeline của kịch bản tính từ lúc ego qua gate.

    Mọi điều kiện thời gian t > 0 của Act (các event, điểm kết thúc, event giữ Act mở) thành ADS_ELAPSED > t - gate_time.
    Act cũng kết thúc sau hai lần thời gian chạy đà cộng ADS_GATE_GRACE_S nếu ego không tới được gate (lần chạy không
    hợp lệ). Act không bao giờ kết thúc vì ego đứng yên: ego đứng yên ở điểm xuất phát, và ScenarioRunner AND các
    điều kiện theo nghĩa "mỗi điều kiện đã đúng một lần", nên không điều kiện nào loại được lúc đứng yên đó.
    """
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
    _time_condition(stop, "AdsNeverAtGate", _text(limit))


def _start_poses(storyboard: ET.Element) -> dict[str, tuple[float, float, float]]:
    """entity -> (x, y, h) lấy từ WorldPosition của TeleportAction trong Init (hệ toạ độ OpenSCENARIO)."""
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
            value = "1"  # trái khi không rõ phía: giá trị khác 0 nào cũng chạy được thay vì crash
            if actor and reference:
                # OpenSCENARIO là hệ tay phải: bên trái của reference là (-sin h, cos h).
                dx, dy, heading = actor[0] - reference[0], actor[1] - reference[1], reference[2]
                left = dx * -math.sin(heading) + dy * math.cos(heading)
                value = "1" if left < 0 else "-1"
            target.set("value", value)


def _insert_route_event(act: ET.Element, entity: str, action: ET.Element) -> None:
    """ManeuverGroup chạy `action` ngay lập tức, đặt đầu Act (OpenSCENARIO xếp ManeuverGroup trước StartTrigger)."""
    group, event = _event_group({"maximumExecutionCount": "1", "name": f"MG_{entity}_route"}, entity,
                                f"Maneuver_{entity}_route", {"name": f"Event_{entity}_route", "priority": "overwrite"})
    ET.SubElement(event, "Action", {"name": f"Action_{entity}_route"}).append(action)
    _time_condition(ET.SubElement(event, "StartTrigger"), f"{entity}RouteStart", "0")
    act.insert(0, group)


def parse_result(workdir: Path, exit_code: int | None, wall_ms: int) -> Outcome:
    """Đọc báo cáo --json của ScenarioRunner:
    {"scenario", "success", "criteria": [{"name", "actor", "optional", "expected", "actual", "success"}, …, {"name": "Duration", …}]}
    """
    # trace.json (TRACE_CODE) được ghi sau báo cáo: không bao giờ coi nó là báo cáo.
    reports = sorted((path for path in workdir.glob("*.json") if path.name != TRACE_FILE), key=lambda path: path.stat().st_mtime)
    if "Traceback (most recent call last)" in log_tail(workdir):
        # Exception bên trong kịch bản (ví dụ action ScenarioRunner không thực hiện được): báo cáo nào cũng chỉ là một phần.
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
    # Lần chạy này đánh giá an toàn của ego theo va chạm. Các criteria khác của ScenarioRunner vẫn để trong metrics
    # để chẩn đoán. Exit code không đáng tin (120 khi không flush được stdout).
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
    """(critical_actor, incident_start_s) lấy từ tham số toàn cục của XOSC (agent render.py); None với file cũ."""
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
    """Verdict chung cho trường hợp có và không có va chạm:

    - Bỏ qua tiếp xúc với mesh mặt đường/mặt đất (static.road/ground/roadline) và các xung lực nhỏ dưới ngưỡng.
    - Va chạm hợp lệ đầu tiên xảy ra trước `incident_start_s` (T0, lúc bắt đầu nguy hiểm) là INVALID: corner case
      chưa bắt đầu, dù đâm vào cái gì.
    - Baseline (no-brain): FAIL (va chạm hợp lệ) chỉ khi va chạm hợp lệ đầu tiên là với `critical`; đâm vào thứ khác
      trước là INVALID.
    - Test run có ADS: FAIL khi ego va chạm với `critical`, HOẶC va chạm với bất kỳ vật cản/xe nào từ
      `incident_start_s` trở đi (ví dụ đánh lái tránh rồi đâm vào lan can).
    - PASS: không có va chạm hợp lệ và kịch bản chạy tới hoặc quá `incident_start_s` (chạy ngắn hơn là INVALID).
    """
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
        return
    if non_road:
        # Chỉ có các xung lực nhỏ dưới ngưỡng: coi như không va chạm.
        outcome.metrics["collision"] = False
        outcome.metrics["collision_count"] = 0
    elif outcome.metrics["collision"]:
        # CollisionTest của ScenarioRunner đếm được một va chạm thật (không phải mặt đường) mà trace bỏ sót: giữ FAIL.
        return
    if incident_start_s is not None and scenario_s is not None and scenario_s < incident_start_s:
        outcome.verdict = "INVALID"
        outcome.metrics["invalid_reason"] = (f"Kịch bản kết thúc lúc {scenario_s:g} s, trước khi {critical} bắt đầu "
                                             f"sự cố ({incident_start_s:g} s).")
    else:
        outcome.verdict = "PASS"


def gate_crossing(trace: dict, ads_start: dict) -> dict | None:
    """Thời điểm ego qua gate trong trace (đo dọc route, giống cách gate controller đo).

    Trả về {"t_s", "speed_mps", "max_before_mps"}, nội suy giữa hai frame quanh thời điểm đó; None khi ego không tới.
    """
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
                return None  # đã qua gate ngay frame đầu: không phải lần chạy từ đứng yên
            t0, ahead0, speed0 = before
            share = ahead0 / (ahead0 - ahead) if ahead0 > ahead else 1.0
            return {"t_s": round(t0 + share * (t - t0), 3), "speed_mps": round(speed0 + share * (speed - speed0), 2),
                    "max_before_mps": round(top, 2)}
        before, top = (t, ahead, speed), max(top, speed)
    return None


def _kmh(mps: float) -> str:
    return f"{mps * 3.6:.1f} km/h"


def judge_gate(outcome: Outcome, trace: dict | None, ads_start: dict) -> float | None:
    """Lần chạy từ đứng yên chỉ được tính khi ego qua gate với tốc độ của prompt (± dung sai).

    Thời điểm đó là T0 của kịch bản, và hàm trả về thời điểm này. Ngược lại lần chạy là INVALID (invalid_code): ADS
    không tới được (hoặc không có trace để biết), tới quá chậm hoặc quá nhanh, hoặc đã giảm tốc trước gate.
    """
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


# "file.py:31: DeprecationWarning: …" cùng dòng mã nguồn Python in ngay dưới (thụt lề).
_WARNING_LINE = re.compile(r"^\S+:\d+: \w*(?:Deprecation|Pending|User|Future)Warning: ")


def log_tail(workdir: Path) -> str:
    """Phần cuối log của ScenarioRunner, đã bỏ các Python warning (runner cũ vẫn in ra)."""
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
    """Lý do ScenarioRunner chết mà không có báo cáo khi bị signal giết (exit code âm); ngược lại trả về None."""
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


# ---------------------------------------------------------------- một test case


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
    """Đưa CARLA về chế độ bất đồng bộ, không còn xe, người đi bộ hay sensor (CLEANUP_CODE).

    Không bao giờ ném lỗi: dọn lỗi thì ghi log và case vẫn chạy.
    """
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
    """trace.json, hoặc None khi recorder không ghi (hoặc ghi file không đọc được)."""
    try:
        data = json.loads((workdir / TRACE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# Trace của lần kiểm tra đi kèm validate.result (một WebSocket frame): bản ghi dài hơn thì bỏ.
VALIDATION_TRACE_MAX_BYTES = 4_000_000


def validation_trace(workdir: Path) -> str | None:
    """trace.json của lần kiểm tra, nén gzip + base64 cho câu trả lời JSON; None khi không có, không đọc được hoặc quá lớn."""
    try:
        raw = (workdir / TRACE_FILE).read_bytes()
        json.loads(raw)
    except (OSError, ValueError):
        return None
    packed = gzip.compress(raw, compresslevel=6)
    return base64.b64encode(packed).decode("ascii") if len(packed) <= VALIDATION_TRACE_MAX_BYTES else None


def _start_helper(cfg: BridgeConfig, code: str, args: list[str], workdir: Path, env: dict[str, str],
                  log_name: str) -> subprocess.Popen | None:
    """Chạy `code` trong Python của runner, output ghi vào `log_name`. None khi không khởi động được."""
    try:
        with open(workdir / log_name, "wb") as output:
            return subprocess.Popen([cfg.runner_python, "-c", code, cfg.carla_host, str(cfg.carla_port), *args],
                                    cwd=workdir, env=env, stdout=output, stderr=subprocess.STDOUT)
    except OSError:
        return None


def _wait_runner(process: subprocess.Popen, case: dict, workdir: Path, started: float, log: Log | None,
                 cancel: threading.Event | None) -> int:
    """Chờ ScenarioRunner thoát và trả về exit code. Ném CaseFailed khi bị huỷ hoặc quá giờ."""
    limit = int(case.get("timeout_s") or 300)
    poll = POLL_S if cancel is None else CANCEL_POLL_S
    exited_at, next_progress = None, PROGRESS_EVERY_S
    while True:
        elapsed = time.monotonic() - started
        if cancel is not None and cancel.is_set():
            _stop(process)
            raise CaseFailed("CANCELLED", "Phiên chạy đã bị huỷ")
        if elapsed >= limit:
            _stop(process)
            raise CaseFailed("TIMEOUT", f"Quá {limit} giây.\n{log_tail(workdir)}")
        try:
            return process.wait(timeout=min(poll, limit - elapsed))
        except subprocess.TimeoutExpired:
            elapsed = time.monotonic() - started
            if exited_at is None and EXIT_MARKER in log_tail(workdir):
                exited_at = elapsed
            if exited_at is not None and elapsed - exited_at >= EXIT_GRACE_S:
                # Đã xong (thường sau một Python exception) nhưng không thoát: không giữ hàng đợi tới timeout.
                _stop(process)
                return process.returncode
            if log and elapsed >= next_progress:
                next_progress += PROGRESS_EVERY_S
                log(f"    … {case.get('case_key')} đang chạy {int(elapsed)} s · {last_line(workdir)}")


def run_case(cfg: BridgeConfig, case: dict, workdir: Path, log: Log | None = None, ads: str = NO_BRAIN, *,
             trace: bool = False, cancel: threading.Event | None = None) -> Outcome:
    """Chặn: chạy một test case (gọi trong thread), ego do `ads` lái. Ném CaseFailed khi không có kết quả.

    `trace`: ghi thêm trace.json (TRACE_CODE). `cancel` được set: dừng ScenarioRunner và ném CANCELLED.
    """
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
    # Máy mặc định (shared) render off screen: không ai xem camera của nó.
    # Camera và trace chỉ là phần phụ: không khởi động được thì test case vẫn chạy.
    if cfg.camera == "follow" and not cfg.shared:
        camera = _start_helper(cfg, CAMERA_CODE, [], workdir, env, "camera.log")
    recorder = None
    if trace:
        recorder = _start_helper(cfg, TRACE_CODE, [str(workdir / TRACE_FILE), str(TRACE_HZ), str(case.get("map_name") or ""), ads],
                                 workdir, env, "trace.log")

    command = [cfg.runner_python, "scenario_runner.py", "--openscenario", str(scenario),
               "--host", cfg.carla_host, "--port", str(cfg.carla_port),
               "--trafficManagerPort", str(_free_port()), "--timeout", str(CARLA_CLIENT_TIMEOUT_S),
               # Sync mode với bước cố định: mọi controller, gate và trace đều thấy từng bước 1/sim_hz s, bất kể máy
               # tải nặng hay nhẹ (CARLA bất đồng bộ từng chạy các bước cách nhau 11-95 ms).
               "--sync", "--frameRate", str(cfg.sim_hz),
               "--json", "--outputDir", str(workdir)]
    started = time.monotonic()
    exit_code = None
    try:
        # Output ghi ra file, không bao giờ qua pipe: pipe đầy hoặc bị đóng làm ScenarioRunner treo hoặc hỏng.
        with open(workdir / "runner.log", "wb") as runner_log:
            process = subprocess.Popen(command, cwd=cfg.runner_root, env=env, stdout=runner_log, stderr=subprocess.STDOUT)
            exit_code = _wait_runner(process, case, workdir, started, log, cancel)
    except OSError as exc:
        raise CaseFailed("SCENARIO_RUNNER_ERROR", f"Không chạy được {cfg.runner_python}: {exc}") from exc
    finally:
        if exit_code is None:
            # Bridge đã dừng nó (timeout, cancel): ScenarioRunner để CARLA ở sync mode, đứng yên tới case sau.
            cleanup_world(cfg, log)
        if camera is not None:
            _stop(camera)
        if recorder is not None:
            # Recorder ghi trace.json khi ScenarioRunner đã xoá ego; nếu không thì SIGTERM khiến nó ghi rồi thoát.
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


# ---------------------------------------------------------------- các run


def _check_hash(xosc: str, expected: str | None) -> None:
    if hashlib.sha256(xosc.encode("utf-8")).hexdigest() != expected:
        raise CaseFailed("XOSC_HASH_MISMATCH", "Nội dung XOSC nhận được không khớp xosc_sha256")


class RunExecutor:
    """Xếp hàng các message run.assign và chạy lần lượt từng test case của chúng.

    Sống suốt lệnh `run` (không phải một phiên socket): kết nối lại không làm dừng case đang chạy, và `send` đi qua
    socket nào đang mở lúc đó.
    """

    def __init__(self, cfg: BridgeConfig, send: Send, log: Log, token: str | None = None) -> None:
        self.cfg, self.send, self.log, self.token = cfg, send, log, token
        self.queue: asyncio.Queue[dict] = asyncio.Queue()
        self.seen: set[int] = set()
        # run.cancel: các run không bao giờ báo cáo nữa. Event của run đang chạy dùng để dừng ScenarioRunner của nó.
        self.cancelled: set[int] = set()
        self.cancel_events: dict[int, threading.Event] = {}
        self.uploads: set[asyncio.Task] = set()
        # Các báo cáo backend chưa xác nhận, theo thứ tự gửi: gửi lại sau mỗi lần kết nối lại để rớt socket không làm
        # mất kết quả (backend xử lý bản gửi lặp idempotent).
        self.unacked: dict[tuple, dict] = {}
        # Mỗi lúc một kịch bản trên CARLA này: test run (hàng đợi) và validate.request của agent dùng chung.
        self.carla = asyncio.Lock()

    @staticmethod
    def _key(kind: str, message: dict) -> tuple:
        return kind, message.get("run_id"), message.get("test_case_id")

    async def report(self, message: dict) -> None:
        if message.get("run_id") in self.cancelled:
            return  # backend đã huỷ run này: không gửi kết quả muộn, không run.completed
        self.unacked[self._key(message["type"], message)] = message
        await self.send(message)

    def acknowledged(self, frame: dict) -> None:
        """Backend gửi ack (hoặc lỗi cuối cùng) cho một báo cáo: ngừng gửi lại báo cáo đó."""
        self.unacked.pop(self._key(str(frame.get("ref")), frame), None)

    async def resend_unacked(self) -> None:
        if self.unacked:
            self.log(f"Gửi lại {len(self.unacked)} kết quả chưa được máy chủ xác nhận.")
        for message in list(self.unacked.values()):
            await self.send(message)

    def cancel(self, message: dict) -> None:
        """run.cancel: dừng case đang chạy của run, bỏ các case còn lại, bỏ run khỏi hàng đợi và bỏ các báo cáo chưa gửi."""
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

    async def _check_carla(self) -> None:
        """Ném CaseFailed khi không kết nối được CARLA hoặc không có runner cho phiên bản đang chạy.

        CARLA có thể đã được khởi động lại với phiên bản khác từ case trước: khi đó dùng runner của phiên bản đó.
        """
        probe = await asyncio.to_thread(probe_carla_rpc, self.cfg)
        if not probe.reachable:
            raise CaseFailed("CARLA_UNREACHABLE", f"Không kết nối được CARLA {probe.host}:{probe.port}: {probe.error}")
        mismatch = await asyncio.to_thread(match_runtime, self.cfg, probe.version, self.log)
        if mismatch:
            raise CaseFailed("CARLA_VERSION_MISMATCH", mismatch)

    def stop_all(self) -> None:
        """Bridge đang thoát: dừng ScenarioRunner đang chạy thay vì chờ nó xong."""
        for event in self.cancel_events.values():
            event.set()

    async def accept(self, message: dict) -> None:
        run_id = message["run_id"]
        if run_id in self.cancelled:
            self.log(f"Bỏ qua phiên chạy {run_id}: máy chủ đã huỷ phiên này.")
            return
        if run_id in self.seen:
            # Backend gửi lại run.assign tới khi nhận run.accepted, và gửi lại sau mỗi lần kết nối lại.
            await self.send({"type": "run.accepted", "run_id": run_id})
            return
        self.seen.add(run_id)
        ads = message.get("ads") or NO_BRAIN
        if ads not in ADS_CHOICES:
            # Backend đưa ra một ADS mà Bridge này chưa có: cần cập nhật Bridge.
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
            except Exception as exc:  # noqa: BLE001 - một run lỗi không được làm dừng hàng đợi
                self.log(f"Lỗi khi chạy phiên {message.get('run_id')}: {exc}")

    async def _run(self, message: dict) -> None:
        run_id = message["run_id"]
        if run_id in self.cancelled:
            return  # bị huỷ khi còn trong hàng đợi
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
            return  # stop_all: Bridge đang thoát, run chưa hoàn tất
        await self.report({"type": "run.completed", "run_id": run_id})
        self.log(f"[{run_id}] Xong phiên chạy.")

    @staticmethod
    def _workdir(run_id: int, case: dict) -> Path:
        return config_store.config_dir() / "runs" / str(run_id) / str(case.get("case_key") or case["test_case_id"])

    def _upload_trace_later(self, run_id: int, case: dict) -> None:
        """Gửi trace.json ở nền sau job.completed (backend cần có kết quả trước)."""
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
            _check_hash(case.get("xosc") or "", case.get("xosc_sha256"))
            async with self.carla:
                await self._check_carla()
                if cancel is not None and cancel.is_set():
                    raise CaseFailed("CANCELLED", "Phiên chạy đã bị huỷ")
                await self.report({"type": "job.started", **base})
                workdir = self._workdir(run_id, case)
                outcome = await asyncio.to_thread(run_case, self.cfg, case, workdir, self.log, ads, trace=True, cancel=cancel)
        except CaseFailed as exc:
            if exc.code != "CANCELLED":
                self.log(f"  ✗ {case.get('case_key')}: {exc.code}")
            return {"type": "job.failed", **base, "error_code": exc.code, "error_message": (exc.message or None) and exc.message[-4000:]}
        except Exception as exc:  # noqa: BLE001 - báo lỗi thay vì làm mất case
            self.log(f"  ✗ {case.get('case_key')}: {exc}")
            return {"type": "job.failed", **base, "error_code": "BRIDGE_ERROR", "error_message": f"{type(exc).__name__}: {exc}"[:4000]}
        collision = f", {outcome.metrics['collision_count']} va chạm" if outcome.metrics["collision"] else ""
        self.log(f"  ✓ {case.get('case_key')}: {outcome.verdict}{collision} ({outcome.duration_ms / 1000:.1f} s, ego: {ads})")
        return {"type": "job.completed", **base, "revision": case["revision"], "xosc_sha256": case["xosc_sha256"],
                "map_name": case.get("map_name"), "verdict": outcome.verdict, "exit_code": outcome.exit_code,
                "duration_ms": outcome.duration_ms, "metrics": outcome.metrics}

    async def validate(self, message: dict) -> dict:
        """validate.request từ agent: chạy một lần XOSC vừa sinh với ego no-brain (chỉ giữ làn và tốc độ) và báo có va
        chạm hay không.

        Không bao giờ ném lỗi: sự cố được trả về với status "error".
        """
        request_id = str(message.get("request_id") or "")
        name = re.sub(r"[^A-Za-z0-9_-]", "", request_id)[:32] or "request"
        try:
            xosc = message.get("xosc") or ""
            _check_hash(xosc, message.get("xosc_sha256"))
            problems = runner_problems(self.cfg)
            if problems:
                raise CaseFailed("RUNNER_NOT_READY", "; ".join(problems))
            if self.carla.locked():
                self.log(f"Kiểm tra kịch bản {name[:8]} cho agent: đợi lượt chạy đang dùng CARLA…")
            async with self.carla:
                await self._check_carla()
                self.log(f"Kiểm tra kịch bản {name[:8]} cho agent (ego không phản ứng)…")
                case = {"case_key": "validate", "test_case_id": name, "xosc": xosc, "timeout_s": message.get("timeout_s") or 120}
                # Mỗi lúc chỉ một lần kiểm tra: một thư mục giữ lần chạy gần nhất để chẩn đoán mà không bị dồn đống.
                workdir = config_store.config_dir() / "validations" / "latest"
                # Camera giống test run (cfg.camera): cửa sổ CARLA bám theo ego trừ khi đặt off.
                # Luôn dùng ego no-brain, dù test run dùng ADS nào: kịch bản chỉ hợp lệ nếu khi đó có va chạm.
                # Cũng ghi trace: trang test case phát lại lần chạy này làm bản xem trước.
                outcome = await asyncio.to_thread(run_case, self.cfg, case, workdir, self.log, NO_BRAIN, trace=True)
        except CaseFailed as exc:
            self.log(f"  ✗ kiểm tra {name[:8]}: {exc.code}")
            return {"status": "error", "error_code": exc.code, "error_message": (exc.message or None) and exc.message[-4000:]}
        except Exception as exc:  # noqa: BLE001 - agent đang chờ câu trả lời
            self.log(f"  ✗ kiểm tra {name[:8]}: {exc}")
            return {"status": "error", "error_code": "BRIDGE_ERROR", "error_message": f"{type(exc).__name__}: {exc}"[:4000]}
        # Chỉ hợp lệ khi ego no-brain va chạm với critical actor (judge: FAIL), không phải với lan can.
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
