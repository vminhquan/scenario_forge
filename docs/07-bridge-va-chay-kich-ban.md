# 07 — Bridge và chạy kịch bản

Tài liệu này trả lời: Bridge là gì, Bridge ghép với project ra sao, Backend gửi test case xuống CARLA và nhận kết quả thế nào, và phán quyết của mỗi job được tính ra sao. Tài liệu cũng mô tả trace, Run Replay, máy CARLA mặc định và các mã lỗi job.

Nguồn code: [bridge/](../bridge/) ([runner.py](../bridge/scenario_forge_bridge/runner.py), [channel.py](../bridge/scenario_forge_bridge/channel.py), [agent_link.py](../bridge/scenario_forge_bridge/agent_link.py), [api.py](../bridge/scenario_forge_bridge/api.py), [cli.py](../bridge/scenario_forge_bridge/cli.py), [runtime.py](../bridge/scenario_forge_bridge/runtime.py), [carla_catalog.py](../bridge/scenario_forge_bridge/carla_catalog.py), [map_facts.py](../bridge/scenario_forge_bridge/map_facts.py), [config.py](../bridge/scenario_forge_bridge/config.py)), [backend/app/modules/bridge/](../backend/app/modules/bridge/) ([runs.py](../backend/app/modules/bridge/runs.py), [runs_router.py](../backend/app/modules/bridge/runs_router.py), [router.py](../backend/app/modules/bridge/router.py), [verdict.py](../backend/app/modules/bridge/verdict.py), [hub.py](../backend/app/modules/bridge/hub.py), [service.py](../backend/app/modules/bridge/service.py), [schemas.py](../backend/app/modules/bridge/schemas.py)), [backend/app/modules/runtime/](../backend/app/modules/runtime/), [backend/app/modules/execution/router.py](../backend/app/modules/execution/router.py), [backend/app/register_shared_bridge.py](../backend/app/register_shared_bridge.py), [frontend/src/features/simulator-runs/](../frontend/src/features/simulator-runs/).

Liên quan: kiến trúc tổng thể [02](02-kien-truc.md), agent sinh kịch bản [06](06-agent-sinh-kich-ban.md), vòng đời test case [08](08-vong-doi-test-case.md), vận hành [09](09-van-hanh.md).

## 1. Bridge là gì

Bridge là CLI Python cài trên máy có CARLA (Ubuntu hoặc Windows). Tên lệnh là `scenario-forge-bridge`, tên ngắn là `sfbridge` ([pyproject.toml](../bridge/pyproject.toml)). Phiên bản hiện tại là `0.9.5`.

Máy có CARLA thường nằm sau NAT. Backend không gọi được vào máy đó. Vì vậy Bridge tự mở WebSocket ra ngoài tới Backend và tới agent.

| Việc Bridge làm | Kênh |
|---|---|
| Ghép máy với project bằng mã 6 số | HTTP `POST /bridge/pair` |
| Giữ kết nối, gửi heartbeat và trạng thái CARLA | WebSocket `/bridge/ws` |
| Đọc dữ liệu map CARLA, gửi lên Backend thành catalog | WebSocket (lệnh) + HTTP `POST /bridge/catalog` (dữ liệu) |
| Chạy test case của phiên chạy bằng ScenarioRunner | WebSocket `/bridge/ws` |
| Gửi trace sau mỗi job | HTTP `POST /bridge/runs/{run_id}/cases/{test_case_id}/trace` |
| Chạy kịch bản mới sinh cho agent kiểm tra | WebSocket thứ hai tới agent `/v1/bridge/ws` |

Quy tắc thiết kế:

- Bridge KHÔNG import gói `carla`. Mọi lệnh chạm CARLA (ScenarioRunner, camera, trace, dọn world, đồng bộ catalog, thăm dò RPC) chạy trong một Python riêng gọi là runner ([runtime.py](../bridge/scenario_forge_bridge/runtime.py)).
- Mỗi CARLA (host:port) chỉ một tiến trình Bridge được dùng. Lệnh `run`, `pair`, `sync` giữ khóa file `<thư mục tạm>/scenario-forge-bridge-carla-<host>-<port>.lock` ([carla_lock.py](../bridge/scenario_forge_bridge/carla_lock.py)). Bridge thứ hai dừng ngay kèm lý do.
- Mỗi lần chỉ một kịch bản chạy trên CARLA. Phiên chạy và yêu cầu kiểm tra của agent dùng chung `RunExecutor.carla` (`asyncio.Lock`).

### 1.1. Môi trường runner

Lệnh `setup-runner` tạo runner cho từng phiên bản CARLA tại `<thư mục cấu hình>/runtime/<phiên bản>/`. Bảng `RUNNERS` trong [runtime.py](../bridge/scenario_forge_bridge/runtime.py):

| CARLA | Tag ScenarioRunner | Python runner | Bản vá |
|---|---|---|---|
| 0.9.15 (mặc định, dòng đầu bảng) | `v0.9.15` | 3.8 | `self_reset` |
| 0.9.16 | `v0.9.16` | 3.10 | `times_none`, `self_reset` |

Các bước của `install()`:

1. Tìm `uv`. Không có `uv` thì dừng với `SetupFailed`.
2. Tạo `venv/` bằng `uv venv --python <bản>`.
3. Tải ScenarioRunner đúng tag từ GitHub, vá file `srunner/scenariomanager/scenarioatomics/atomic_behaviors.py` theo `PATCHES`.
4. Cài wheel `carla` từ `<CARLA>/PythonAPI/carla/dist/` của máy. Không có wheel thì cài `carla==<bản>` từ PyPI.
5. Kiểm tra `import carla, py_trees` (và `agents.navigation.global_route_planner` khi biết thư mục CARLA).
6. Ghi `runner_python`, `runner_root`, `carla_version`, `carla_root`, `carla_roots[<bản>]` vào cấu hình.

Một máy CÓ THỂ cài cả hai bản. Trước mỗi test case và mỗi lần kiểm tra cho agent, Bridge hỏi phiên bản CARLA server rồi chuyển sang runner của bản đó (`match_runtime`). Bản đang chạy chưa có runner thì Bridge báo `CARLA_VERSION_MISMATCH` kèm lệnh `setup-runner --carla <bản>`.

## 2. Cài đặt và cấu hình

| Cách cài | Lệnh | Ghi chú |
|---|---|---|
| Script trên trang Start up | `curl -LsSf https://<web>/bridge/install.sh \| SF_SITE=https://<web> sh` (Ubuntu), `$env:SF_SITE = "https://<web>"; irm https://<web>/bridge/install.ps1 \| iex` (Windows). Thiếu `SF_SITE` thì script tải wheel từ `https://c4-app-065.io.vn`. | Script ở [frontend/public/bridge/](../frontend/public/bridge/). Cài `uv`, cài wheel `scenario_forge_bridge-0.9.5-py3-none-any.whl` bằng `uv tool install --force --reinstall` (cài lại cả khi wheel build lại mà giữ số phiên bản), rồi chạy `setup-runner`. Biến `SF_CARLA` (`0.9.15`, `0.9.16`, `auto`) và `SF_CARLA_ROOT` bỏ qua menu. |
| File chạy PyInstaller | `bridge/scripts/build.sh` hoặc `bridge/scripts/build.ps1` | Build trên đúng hệ điều hành đích. Vẫn cần `uv` để tạo runner. |
| Từ mã nguồn | `uv tool install ./bridge` rồi `scenario-forge-bridge setup-runner` | |

Cấu hình (`BridgeConfig` trong [config.py](../bridge/scenario_forge_bridge/config.py)):

| Mục | Giá trị |
|---|---|
| File cấu hình | Ubuntu: `~/.config/scenario-forge-bridge/config.json`. Windows: `%LOCALAPPDATA%\ScenarioForge\scenario-forge-bridge\config.json`. |
| Máy chủ mặc định | `DEFAULT_SERVER = "http://localhost:8000/api/v1"` |
| CARLA mặc định | `127.0.0.1:2000` ([carla_probe.py](../bridge/scenario_forge_bridge/carla_probe.py)) |
| Camera | `follow` (mặc định) hoặc `off` |
| Device token | Keychain của hệ điều hành qua `keyring`. Không có keychain hoặc `SF_BRIDGE_TOKEN_STORE=file` thì lưu file `<thư mục cấu hình>/device-token`, quyền 600 ([credentials.py](../bridge/scenario_forge_bridge/credentials.py)). |
| Đổi thư mục cấu hình | Biến `SF_BRIDGE_CONFIG_DIR` |

Lệnh CLI chính ([cli.py](../bridge/scenario_forge_bridge/cli.py)):

| Lệnh | Việc làm |
|---|---|
| `pair <mã 6 số> [--server URL] [--no-run]` | Ghép với project, rồi giữ kết nối (mặc định). |
| `run [--exit-when-carla-down N]` | Giữ Bridge trực tuyến. `N > 0`: thoát mã 3 khi CARLA không phản hồi liên tục N giây. |
| `login [--token T] [--server URL]` | Dùng máy làm máy CARLA mặc định. Token lưu vào file. |
| `sync [--maps A,B] [--connection CONN-…] [--shared] [--load-opt] [--load-timeout 300]` | Đọc map CARLA, gửi lên Backend. |
| `setup-runner [--carla 0.9.15\|0.9.16\|auto] [--carla-root DIR]` | Tạo runner. |
| `status` | In máy chủ, Bridge, project đã ghép, trạng thái CARLA và runner. |
| `check-carla` | Mã thoát 0: cổng CARLA mở. Mã thoát 2: cổng đóng. |
| `unpair CONN-… \| --all` | Gỡ một project, hoặc gỡ tất cả và xóa device token. |
| `config [--server …] [--runner-python …] [--runner-root …] [--carla-root …] [--camera follow\|off]` | Xem hoặc đổi cấu hình. |

## 3. Ghép đôi (pairing) với project

```mermaid
sequenceDiagram
    participant W as Frontend (Start up)
    participant B as Backend
    participant BR as Bridge
    W->>B: POST /projects/{id}/bridges/pair-codes
    B-->>W: {id, code, expires_at, ttl_seconds}
    W->>B: WS /projects/{id}/bridges/events?token=…
    BR->>B: POST /bridge/pair {code, name, hostname, os, bridge_version, carla}
    B->>B: kiểm tra mã, tạo Bridge + device token, tạo BridgeConnection CONN-…
    B->>B: switch_mode(project, OWN)
    B-->>BR: {bridge_uid, device_token | null, connection}
    B-->>W: bridge.paired
    BR->>B: WS /bridge/ws (Authorization: Bearer <device token>)
    B-->>BR: bridge.welcome
    B-->>W: bridge.online
```

Quy tắc (nguồn: [service.py](../backend/app/modules/bridge/service.py), [router.py](../backend/app/modules/bridge/router.py)):

- Mã gồm đúng 6 chữ số (`CODE_DIGITS = 6`). Mã sống 10 phút (`PAIR_CODE_TTL`). Mã dùng một lần.
- Backend chỉ lưu HMAC-SHA256 của mã, khóa là `jwt_secret`.
- Mỗi project chỉ có một mã mở. Tạo mã mới thì Backend hủy mã cũ.
- Tài khoản khách KHÔNG ĐƯỢC tạo mã (`ensure_not_guest`).
- Nhập sai mã: tối đa 10 lần mỗi 600 giây cho mỗi địa chỉ IP (`AttemptLimiter`). Vượt giới hạn trả 429 `TOO_MANY_ATTEMPTS`. Bộ đếm nằm trong bộ nhớ tiến trình.
- Backend trả `device_token` chỉ khi lần ghép này tạo Bridge mới. Lần ghép sau, Bridge gửi token cũ trong header `Authorization` và Backend dùng lại Bridge đó.
- Một project dùng một CARLA. Ghép Bridge mới thì Backend thu hồi kết nối của project tới Bridge khác và gửi `connection.revoked` cho Bridge cũ.
- Ghép thành công thì project chuyển sang chế độ `OWN`. Các phiên chạy `SHARED` chưa xong bị hủy (mục 12).
- Token của máy CARLA mặc định KHÔNG ĐƯỢC dùng để ghép: Backend trả 409 `SHARED_BRIDGE_CANNOT_PAIR`. Khi đó CLI cất token máy mặc định sang file `shared-device-token` rồi ghép như máy riêng.
- Gỡ ghép: Frontend gọi `DELETE /projects/{pid}/bridges/{connection_uid}`. Bridge gọi `DELETE /bridge/connections/{connection_uid}`. Cả hai đặt `revoked_at`.

## 4. Đồng bộ catalog CARLA lên Backend

Catalog là dữ liệu một map của CARLA. Test Case Builder và agent dùng catalog để chọn vị trí và loại xe (xem [06](06-agent-sinh-kich-ban.md)).

```mermaid
sequenceDiagram
    participant W as Frontend
    participant B as Backend
    participant BR as Bridge
    participant R as Runner Python
    W->>B: POST /projects/{pid}/bridges/{conn}/sync {maps?}
    B-->>BR: WS catalog.sync.request {request_id, connection_uid, maps}
    BR->>R: carla_catalog.py --host --port --load-timeout
    loop mỗi map
        R-->>BR: {"event":"loading"} / {"event":"result"}
        BR-->>B: WS catalog.sync.progress
        BR->>B: POST /bridge/catalog (gzip)
        B-->>W: catalog.synced
    end
    BR-->>B: WS catalog.sync.done {synced, failed}
    B-->>W: catalog.sync.done
```

Cách Bridge đọc catalog ([carla_catalog.py](../bridge/scenario_forge_bridge/carla_catalog.py), [map_facts.py](../bridge/scenario_forge_bridge/map_facts.py), [cut_in_sites.py](../bridge/scenario_forge_bridge/cut_in_sites.py)):

1. Đọc phiên bản CARLA, danh sách map, blueprint xe và người đi bộ, preset thời tiết.
2. Bỏ map tiện ích có tiền tố `Annotation`, trừ khi người dùng ghi tên map đó trong `--maps`.
3. Gộp `TownXX` và `TownXX_Opt` thành một nhóm. Mỗi nhóm chỉ mở một lần. Bỏ gộp bằng `--load-opt`.
4. Đo phanh hết cỡ của mỗi loại ô tô trên map đang mở: từ 60 km/h (`BRAKE_FROM_KMH`), bước 0,05 s, tối đa 8 s. Kết quả ghi vào `max_brake_mps2`.
5. Mở lần lượt từng map. Chờ tối đa `LOAD_TIMEOUT_S = 300` giây mỗi map.
6. Ghi catalog `scenario-forge.catalog.v2` cho từng map.
7. Mở lại map ban đầu.

Trường của catalog v2:

| Trường | Nội dung |
|---|---|
| `format`, `carla_version`, `map_name`, `available_maps` | Định danh |
| `opendrive_hash`, `opendrive_xml` | SHA-256 và nội dung OpenDRIVE. Backend lưu OpenDRIVE riêng, không gửi cho agent. |
| `vehicles`, `walkers` | Blueprint, kích thước, `max_brake_mps2` |
| `spawn_points` | Vị trí spawn |
| `waypoints` | Waypoint làn đường cách nhau 2 m (`WAYPOINT_SPACING_M`), kèm luật làn. `left_lane`/`right_lane`: làn kề (loại làn, độ rộng `lane_width`); agent dùng để biết mép đường có lề, làn đỗ xe hay vỉa hè |
| `weather_presets`, `weather_parameters` | Thời tiết |
| `cut_in_sites` | Đoạn đường cho xe tạt đầu, dài ít nhất 60 m (`MIN_CORRIDOR_M`), kèm `speed_limit_kmh` |
| `road_speeds`, `junctions`, `landmarks`, `traffic_lights`, `crosswalks`, `topology` | Dữ kiện map |
| `extraction_errors` | Phần nào CARLA của máy không đọc được |

Backend nhận catalog tại `POST /bridge/catalog` ([router.py](../backend/app/modules/bridge/router.py)):

- Thân request tối đa `max_catalog_upload_bytes = 50 MB`, cả trước và sau giải nén gzip.
- Bridge thường: PHẢI gửi `connection_uid` còn hiệu lực, nếu không Backend trả 404. Backend lưu snapshot nguồn `WORKER` cho project của kết nối.
- Máy CARLA mặc định: không gửi `connection_uid`. Backend lưu snapshot nguồn `DEFAULT`, `project_id = NULL`.
- Backend gộp snapshot trùng nội dung. Gửi lại không tạo bản ghi mới (`created = false`).
- Backend chấp nhận cả `scenario-forge.catalog.v1` và `scenario-forge.catalog.v2` ([catalog/contract.py](../backend/app/modules/catalog/contract.py)).

Bridge thử gửi lại khi lỗi mạng hoặc HTTP 500/502/503/504. Khoảng chờ là 2 s, 5 s, 15 s (`RETRY_DELAYS_S` trong [api.py](../bridge/scenario_forge_bridge/api.py)).

Trong lúc đồng bộ, CARLA đổi map liên tục. Người dùng KHÔNG NÊN chạy test case cùng lúc. Lệnh `sync` từ terminal giữ khóa file CARLA tới khi xong, nên không chạy được cùng `run`. Yêu cầu đồng bộ qua WebSocket chạy trong tiến trình `run` và không giữ `RunExecutor.carla`, nên CÓ THỂ chạy song song với test case.

## 5. Giao thức WebSocket Backend ⇄ Bridge

Bridge mở `ws(s)://<server>/api/v1/bridge/ws` với header `Authorization: Bearer <device token>`.

| Tham số | Giá trị | Vị trí |
|---|---|---|
| Heartbeat | 15 s | `HEARTBEAT_SECONDS` trong [channel.py](../bridge/scenario_forge_bridge/channel.py) |
| Ping WebSocket | 20 s, timeout 20 s | `connect(...)` trong [channel.py](../bridge/scenario_forge_bridge/channel.py) |
| Backoff kết nối lại | 1 s, nhân đôi, tối đa 30 s, cộng ngẫu nhiên 0–0,5 s | `MAX_BACKOFF_SECONDS` |
| Cửa sổ online | 45 s kể từ lần nghe cuối | `ONLINE_WINDOW` trong [service.py](../backend/app/modules/bridge/service.py) |
| Kích thước frame | Không giới hạn (`max_size=None`), vì `run.assign` chứa XOSC | [channel.py](../bridge/scenario_forge_bridge/channel.py) |

Mã đóng kết nối:

| Mã | Bên gửi | Ý nghĩa | Bridge làm gì |
|---|---|---|---|
| 1008 | Backend | Token sai hoặc Bridge bị thu hồi | Dừng (`ChannelRejected`) |
| 4000 | Backend | Một tiến trình khác vừa kết nối bằng cùng token | Dừng |
| HTTP 401/403 khi bắt tay | Backend | Token bị từ chối | Dừng |
| Khác | — | Mất mạng | Kết nối lại |

### 5.1. Backend → Bridge

| `type` | Trường | Khi nào |
|---|---|---|
| `bridge.welcome` | `bridge_uid`, `shared`, `connections[]`, `agent?` (`{ws_url, token}`) | Ngay sau khi Backend nhận socket |
| `bridge.heartbeat.ack` | `server_time` | Trả lời mỗi heartbeat |
| `connection.added` | `connection` | Bridge đang online được ghép thêm project |
| `connection.revoked` | `connection_uid`, `project_id` | Project gỡ Bridge, ghép Bridge khác, hoặc rời `OWN` |
| `catalog.sync.request` | `request_id`, `connection_uid`, `maps` | Người dùng bấm đồng bộ |
| `run.assign` | `run_id`, `project_id`, `ads`, `test_cases[]` | Có phiên chạy cho Bridge này |
| `run.cancel` | `run_id`, `reason` | Project đổi chế độ chạy (`reason = "MODE_SWITCHED"`) |
| `ack` | `ref`, `run_id`, `test_case_id?`, `duplicate?` | Backend đã ghi một message của Bridge |
| `error` | `ref`, `code`, `message`, `run_id?`, `test_case_id?` | Backend không nhận message |

Mỗi phần tử của `run.assign.test_cases` ([runs.py](../backend/app/modules/bridge/runs.py), `build_assign`):

| Trường | Nguồn |
|---|---|
| `test_case_id`, `case_key`, `revision`, `map_name` | Bảng `test_cases` |
| `timeout_s` | `bridge_job_timeout_seconds = 300` ([config.py](../backend/app/shared/config.py)) |
| `xosc_sha256`, `xosc` | Artifact XOSC của test case, nhúng nguyên văn |

`run.assign` chỉ chứa job còn ở `QUEUED`, `CLAIMED` hoặc `RUNNING`, sắp theo `map_code` rồi `RunJob.id`.

### 5.2. Bridge → Backend

| `type` | Trường | Backend làm gì |
|---|---|---|
| `bridge.heartbeat` | `carla: {host, port, reachable}` | Cập nhật `last_seen_at`, `carla_reachable`. Phát `bridge.status` khi `reachable` đổi. |
| `catalog.sync.progress` | `request_id`, `connection_uid`, `index`, `total`, `map_name`, `status` (`loading`/`uploaded`/`failed`), `error?` | Chuyển tiếp cho Frontend |
| `catalog.sync.done` | `request_id`, `connection_uid`, `synced[]`, `failed[]` | Chuyển tiếp cho Frontend |
| `run.accepted` | `run_id` | Job `QUEUED` → `CLAIMED` |
| `run.rejected` | `run_id`, `reason`, `message` | Mọi job còn chạy → `FAILED`, `error_code = reason` |
| `job.started` | `run_id`, `test_case_id` | Job → `RUNNING` |
| `job.completed` | `run_id`, `test_case_id`, `revision`, `xosc_sha256`, `map_name`, `verdict`, `exit_code`, `duration_ms`, `metrics` | Tạo `RunResult`, job → `COMPLETED` |
| `job.failed` | `run_id`, `test_case_id`, `error_code`, `error_message` | Job → `FAILED` |
| `run.completed` | `run_id` | Job chưa có kết quả → `FAILED`, `MISSING_RESULT` |

Message khác: Backend trả `{"type": "error", "code": "UNSUPPORTED_MESSAGE"}`.

Mã `error` Backend trả cho message phiên chạy: `INVALID_MESSAGE` (sai schema), `RUN_NOT_FOUND` (phiên không có hoặc không thuộc Bridge này), `TEST_CASE_NOT_IN_RUN`. Bridge coi ba mã này là kết thúc và ngừng gửi lại.

### 5.3. Đảm bảo không mất kết quả

- Bridge giữ mọi report chưa có `ack` trong `RunExecutor.unacked`, khóa `(type, run_id, test_case_id)`. Bridge gửi lại các report này sau mỗi `bridge.welcome`.
- `unacked` nằm trong bộ nhớ. Tắt hẳn Bridge thì mất các report chưa có `ack`.
- Backend xử lý mỗi message idempotent. Job đã ở trạng thái cuối thì Backend trả `ack` với `duplicate: true`.
- Bridge nhớ `run_id` đã nhận (`seen`). Nhận lại `run.assign` cùng `run_id` thì Bridge chỉ trả lại `run.accepted`.

### 5.4. Nhiều tiến trình Backend

`BridgeHub` ([hub.py](../backend/app/modules/bridge/hub.py)) giữ socket Bridge và socket Frontend trong bộ nhớ của từng tiến trình. Các tiến trình chuyển message cho nhau qua PostgreSQL `LISTEN/NOTIFY` trên kênh `scenario_forge_hub`.

- Message lớn hơn `MAX_NOTIFY_BYTES = 7900` byte chỉ giao trong tiến trình hiện tại.
- `run.assign` không đi qua NOTIFY. Tiến trình giữ socket Bridge tự đọc DB và tạo `run.assign` (`request_dispatch` → `dispatch_local`).

### 5.5. Sự kiện cho Frontend

Frontend mở `WS /api/v1/projects/{pid}/bridges/events?token=<access token>`. Backend gửi `ready` khi mở. Frontend CÓ THỂ gửi `ping` và nhận `pong`.

| `type` | Nội dung |
|---|---|
| `bridge.paired`, `bridge.unpaired` | Ghép hoặc gỡ kết nối |
| `bridge.online`, `bridge.offline`, `bridge.status` | `connection_uid`, `bridge_uid`, `online`, `carla_reachable` |
| `catalog.sync.progress`, `catalog.sync.done`, `catalog.synced` | Tiến độ đồng bộ |
| `run.updated` | `run_id`, `test_case_id?`. Frontend tải lại phiên chạy. |
| `runtime.changed` | `mode`, `cancelled_runs` |
| `shared.status` | `online`, `carla_reachable`, `queue_length` của máy CARLA mặc định. Gửi tới mọi project đang ở `SHARED`. |

## 6. Giao thức agent ⇄ Bridge

Agent kiểm tra kịch bản mới sinh trên CARLA thật trước khi lưu (xem [06](06-agent-sinh-kich-ban.md)). XOSC và kết quả đi thẳng giữa agent và Bridge, không qua Backend.

```mermaid
sequenceDiagram
    participant B as Backend
    participant BR as Bridge
    participant A as agent
    B-->>BR: bridge.welcome {agent: {ws_url, token}}
    BR->>A: WS /v1/bridge/ws (Bearer token)
    A-->>BR: agent.welcome {bridge_uid}
    A->>BR: validate.request {request_id, xosc, xosc_sha256, timeout_s}
    BR->>BR: chạy XOSC với ego không phản ứng, ghi trace
    BR-->>A: validate.result {request_id, status, collision, …}
```

Token và cấu hình:

- Backend ký token dạng `<bridge_uid>.<expires>.<hmac-sha256>` bằng `BRIDGE_AGENT_SECRET` (`sign_agent_token` trong [service.py](../backend/app/modules/bridge/service.py)). Agent kiểm tra bằng cùng secret (`verify_bridge_token` trong [agent/app/bridges.py](../agent/app/bridges.py)).
- Token sống `agent_bridge_token_ttl_hours = 24` giờ. Mỗi `bridge.welcome` mang token mới.
- Backend chỉ gửi trường `agent` khi cả `AGENT_BRIDGE_WS_URL` và `BRIDGE_AGENT_SECRET` có giá trị.
- Agent dùng Bridge nào: Backend gửi `validator_bridge_uid` theo `project_bridge_uid`. Project `SHARED` dùng máy CARLA mặc định. Project `OWN` dùng Bridge đang ghép.

Trường của `validate.result`:

| Trường | Ý nghĩa |
|---|---|
| `status` | `ok` hoặc `error` |
| `collision` | `true` khi phán quyết của lần chạy là `FAIL` (mục 10). Với XOSC có `critical_actor`: ego va tác nhân gây sự cố trước tiên. |
| `collision_count` | Số lần va chạm ScenarioRunner đếm |
| `collision_with` | `role_name` hoặc `type_id` của vật ego va đầu tiên |
| `scenario_duration_s`, `wall_time_ms` | Thời gian mô phỏng và thời gian thực |
| `error_code`, `error_message` | Khi `status = "error"` |
| `trace_gz_b64` | trace.v1 nén gzip rồi mã base64. Bỏ khi lớn hơn `VALIDATION_TRACE_MAX_BYTES = 4_000_000` byte sau nén. |

Bridge xử lý `validate.request` ([runner.py](../bridge/scenario_forge_bridge/runner.py), `RunExecutor.validate`):

1. Kiểm tra `sha256(xosc) == xosc_sha256`. Lệch thì trả `XOSC_HASH_MISMATCH`.
2. Kiểm tra runner. Thiếu thì trả `RUNNER_NOT_READY`.
3. Chờ khóa CARLA. Phiên chạy đang giữ CARLA thì yêu cầu chờ.
4. Thăm dò CARLA và chuyển runner theo phiên bản.
5. Chạy với ego không phản ứng (`NO_BRAIN`), bất kể ADS của phiên chạy. Timeout là `timeout_s` của request, mặc định 120 s.
6. Ghi thư mục làm việc vào `<thư mục cấu hình>/validations/latest/`. Lần sau ghi đè.

Bridge KHÔNG BAO GIỜ ném lỗi ra khỏi `validate`. Mọi lỗi trở thành `status: "error"`.

Phía agent ([agent/app/bridges.py](../agent/app/bridges.py)):

- Agent chờ `timeout_s + WAIT_MARGIN_S` (60 s).
- Không có câu trả lời thì agent tạo `CarlaVerdict(ran=False)` với mã `BRIDGE_NOT_CONNECTED`, `VALIDATION_TIMEOUT` hoặc `BRIDGE_DISCONNECTED`.
- Biến `AGENT_CARLA_VALIDATION` (`off`, `optional`, `required`; mặc định `optional`) quyết định agent làm gì khi không có phán quyết. Xem [06](06-agent-sinh-kich-ban.md).

## 7. Vòng đời phiên chạy và job

### 7.1. Tạo phiên chạy

Frontend gọi `POST /api/v1/projects/{pid}/simulator-runs` (quyền `suite:run`, trả 202) với `{connection_uid?, test_case_ids[1..500], ads?}` ([runs_router.py](../backend/app/modules/bridge/runs_router.py)).

| Điều kiện | `SHARED` | `OWN` |
|---|---|---|
| Bridge | Máy CARLA mặc định. Chưa đăng ký: 409. | `connection_uid` bắt buộc (thiếu: 422). Không thuộc project: 404. |
| ADS | ADS có `shared: true`. Bỏ trống: `SHARED_DEFAULT_ADS = "simple"`. | Bắt buộc chọn (thiếu: 422). |
| Số test case | Tối đa `shared_run_max_cases = 10` (vượt: 422) | Schema cho tối đa 500 |
| Tần suất | Tối đa `shared_runs_per_user_per_hour = 5` phiên mỗi người mỗi giờ (vượt: 429 `RATE_LIMITED`) | Không giới hạn |

Các bước chung:

1. Test case không thuộc chế độ hiện tại: 422 `CASE_NOT_IN_RUNTIME_MODE`.
2. Bỏ test case không có XOSC (lý do `NO_XOSC`).
3. `lock_for_run` khóa test case `APPROVED`. Bỏ test case không tìm thấy (`NOT_FOUND`) hoặc chưa duyệt (`NOT_APPROVED`).
4. Không còn test case nào: 409 kèm `skipped`.
5. Tạo `TestSuiteRun` (`target`, `ads`, `bridge_connection_id`, `bridge_id`) và một `RunJob` cho mỗi test case, sắp theo `map_code`.
6. Ghi nhật ký `SIMULATOR_RUN_REQUESTED`.
7. Gửi phiên: `OWN` gọi `hub.request_dispatch`. `SHARED` gọi `dispatch_shared`.

API đọc: `GET /simulator-runs`, `GET /simulator-runs/{run_id}`, `GET /simulator-runs/by-case/{case_id}`, `GET /simulator-runs/ads`, `GET /simulator-runs/{run_id}/cases/{test_case_id}/trace`.

### 7.2. Luồng một phiên chạy

```mermaid
sequenceDiagram
    participant B as Backend
    participant BR as Bridge
    participant SR as ScenarioRunner
    B->>BR: run.assign {run_id, ads, test_cases[]}
    BR-->>B: run.accepted
    loop mỗi test case
        BR->>BR: kiểm tra hash, thăm dò CARLA
        BR-->>B: job.started
        BR->>SR: scenario_runner.py --openscenario … --json
        SR-->>BR: báo cáo JSON
        BR->>BR: parse_result, judge
        BR-->>B: job.completed | job.failed
        B-->>BR: ack
        BR->>B: POST …/trace (nền, sau job.completed)
    end
    BR-->>B: run.completed
```

Bridge từ chối cả phiên bằng `run.rejected` khi:

| `reason` | Điều kiện |
|---|---|
| `UNKNOWN_ADS` | `ads` không có trong `ADS_CHOICES` của Bridge |
| `RUNNER_NOT_READY` | `runner_problems(cfg)` không rỗng |
| `CARLA_VERSION_MISMATCH` | CARLA đang chạy bản chưa có runner |

Bridge xếp các phiên đã nhận vào một hàng đợi (`asyncio.Queue`). Bridge chạy lần lượt từng phiên, trong mỗi phiên chạy lần lượt từng test case.

### 7.3. Trạng thái job (`RunJobStatus`)

| Trạng thái | Vào trạng thái khi | Trạng thái tiếp theo |
|---|---|---|
| `QUEUED` | Backend tạo phiên chạy | `CLAIMED`, `RUNNING` (khi `run.accepted` bị mất), `FAILED`, `CANCELLED` |
| `CLAIMED` | `run.accepted`. Backend tăng `attempt`, ghi `worker_id = "bridge:<CONN-…>"` hoặc `"bridge:<BRG-…>"`. | `RUNNING`, `FAILED`, `CANCELLED` |
| `RUNNING` | `job.started`. Backend ghi `started_at`. | `COMPLETED`, `FAILED`, `CANCELLED` |
| `COMPLETED` | `job.completed` khớp revision và hash | Cuối |
| `FAILED` | `job.failed`, `run.rejected`, `run.completed` thiếu kết quả, `RESULT_MISMATCH`, hoặc quá hạn (`TIMEOUT`) | Cuối |
| `CANCELLED` | Project đổi chế độ chạy (`MODE_SWITCHED`) | Cuối |

Trạng thái job khác phán quyết. Job `COMPLETED` có phán quyết `PASS`, `FAIL` hoặc `INVALID` (mục 10).

### 7.4. Trạng thái phiên chạy (`SuiteRunStatus`)

`refresh_suite_status` ([execution/router.py](../backend/app/modules/execution/router.py)) tính lại trạng thái phiên sau mỗi thay đổi job.

| Trạng thái | Điều kiện |
|---|---|
| `QUEUED` | Vừa tạo |
| `RUNNING` | Phiên đang `QUEUED`, có job đổi trạng thái, và chưa phải mọi job ở trạng thái cuối |
| `FAILED` | Mọi job ở trạng thái cuối, có ít nhất một job `FAILED` |
| `CANCELLED` | Mọi job `CANCELLED`, hoặc `switch_mode` hủy phiên |
| `COMPLETED` | Mọi job ở trạng thái cuối, không job nào `FAILED`, không phải tất cả `CANCELLED` |

### 7.5. Vòng bảo trì của Backend

`maintenance_loop` chạy mỗi `MAINTENANCE_SECONDS = 15` giây ([runs.py](../backend/app/modules/bridge/runs.py)):

1. `resend_unaccepted`: gửi lại `run.assign` chưa có `run.accepted` sau `RESEND_AFTER = 20` giây.
2. `fail_timed_out`: job `RUNNING` quá `bridge_job_timeout_seconds + 60` giây (mặc định 360 s) chuyển sang `FAILED`, `error_code = "TIMEOUT"`.
3. `dispatch_shared`: gửi phiên đầu hàng đợi của máy CARLA mặc định khi đến hạn.

Khi Bridge kết nối lại, `dispatch_pending` gửi lại mọi phiên của Bridge còn job chưa xong, kể cả phiên đã nhận.

### 7.6. Hủy

- `run.cancel` chỉ được gửi khi project đổi chế độ chạy (`announce_switch` trong [runtime/service.py](../backend/app/modules/runtime/service.py)).
- Bridge nhận `run.cancel`: dừng ScenarioRunner của phiên đó trong khoảng `CANCEL_POLL_S = 0.5` giây, bỏ test case còn lại, xóa report chưa `ack` của phiên, và không gửi `run.completed`.
- Không có endpoint hủy một job: Bridge chỉ hủy được cả phiên (`run.cancel`).

## 8. ADS điều khiển ego

ScenarioRunner v0.9.15/0.9.16 không cho dùng `--agent` cùng `--openscenario`. Vì vậy ADS là một controller OpenSCENARIO gắn cho ego trong Init (`ControllerAction`).

| ID | Backend (`ADS_OPTIONS`, [schemas.py](../backend/app/modules/bridge/schemas.py)) | Bridge (`ADS_CONTROLLERS`, [runner.py](../bridge/scenario_forge_bridge/runner.py)) |
|---|---|---|
| `simple` | Tên "ADS Simple", `shared: true` | `module = simple_vehicle_control`, `consider_obstacles = true`, `max_deceleration = 8.0`. Giữ làn, chạy theo tốc độ kịch bản, phanh khi có xe hoặc người phía trước. Không đánh lái né. Bỏ qua đèn giao thông. |
| `cruise` | Tên "ADS Cruise (kiểm tra)", `shared: false` | `NO_BRAIN_CONTROLLER` + `max_acceleration = 2.0`. Xuất phát đứng yên, tăng tốc 2 m/s² tới tốc độ của prompt, không phản ứng. Dùng để kiểm tra xuất phát đứng yên (mục 8.1). Cần `sf_ads` trong XOSC (`ADS_NEED_START`). |
| `no-brain` (`NO_BRAIN`) | Không chọn được trên giao diện. Phiên cũ có `ads = NULL` dùng giá trị này. | `NO_BRAIN_CONTROLLER`: `module` = đường dẫn tới [scenario_forge_vehicle_control.py](../bridge/scenario_forge_bridge/scenario_forge_vehicle_control.py). Xe chạy theo vật lý CARLA (lái, ga, phanh bằng `NpcVehicleControl`). Khi tốc độ ngang lệch tốc độ kế hoạch quá `HOLD_MPS = 0,2` m/s thì đặt lại vận tốc ngang, giữ nguyên vận tốc đứng. Không phản ứng. Không dùng `NpcVehicleControl` thuần: nó chỉ đặt lại khi lệch quá 3 m/s, nên ego chạy chậm 5–10 km/h. Không dùng `simple_vehicle_control`: nó đặt vận tốc đứng bằng 0 và tốc độ quay mỗi tick, nên xe lơ lửng và trượt qua khúc cua. |

Kiểm tra cho agent luôn dùng `no-brain`.

Thêm một ADS:

1. Thêm ID vào `AdsId` và một mục vào `ADS_OPTIONS` ([schemas.py](../backend/app/modules/bridge/schemas.py)).
2. Thêm controller vào `ADS_CONTROLLERS` ([runner.py](../bridge/scenario_forge_bridge/runner.py)).
3. Phát hành Bridge mới. Bridge cũ từ chối phiên bằng `run.rejected UNKNOWN_ADS`.

### 8.1. Lần chạy có ADS: xuất phát đứng yên và T0

XOSC có `sf_ads` (agent, [06 mục 12.1](06-agent-sinh-kich-ban.md)) và ADS khác `no-brain`: Bridge chạy kịch bản từ đứng yên. XOSC cũ không có `sf_ads`: ADS khác `cruise` chạy như trước (ego có tốc độ ban đầu).

| Phần | Cách làm |
|---|---|
| Ego | Đặt tại `sf_ads.ego`, bỏ `SpeedAction` trong Init, nhận `route` (`AssignRouteAction`, `routeStrategy="shortest"`). Event `AdsSetSpeed` đặt tốc độ của prompt ngay khi chạy. ADS chạy bên trong [scenario_forge_ads_gate.py](../bridge/scenario_forge_bridge/scenario_forge_ads_gate.py) (`ADS_GATE_MODULE`): controller ADS thật là `inner_module`, tham số `inner_*`. Chưa nêu `max_acceleration`: 2 m/s². |
| Gate | Controller gate xem ego mỗi tick. Ego qua đường ngang làn tại `gate` với tốc độ trong `speed_mps ± tolerance_mps`: tham số toàn cục `sf_t0_elapsed` = số giây kể từ lúc qua. Qua với tốc độ khác: `sf_t0_elapsed` giữ `-1000000`, timeline không chạy. Controller còn ghi `sf_ego_to_gate_m`, `sf_ego_speed_mps`. |
| Xe khác | Xe trong `sf_ads.actors`: đặt tại `start`, nhận `route`, controller có `sync_ratio`, `sync_x`, `sync_y`. Trước gate: tốc độ = `ratio × v_ego + 0,5 × (khoảng cách tới gate của xe − ratio × khoảng cách tới gate của ego)`. Sau gate: theo `SpeedAction` như kế hoạch. |
| Timeline | Mọi `SimulationTimeCondition` > 0 trong Act (event, `StopTrigger`, `HoldUntilEnd`) đổi thành `ParameterCondition sf_t0_elapsed > t − gate_time_s` (`_play_from_gate`). |
| Dừng | Bỏ `StandStillCondition` (ego đứng yên lúc xuất phát; ScenarioRunner chỉ AND theo kiểu "mỗi điều kiện đúng một lần"). Thêm `AdsNeverAtGate`: `SimulationTime > 2 × run_up / speed + ADS_GATE_GRACE_S (30 s) + thời lượng sau gate`. |

Mọi khoảng cách tới gate (của ego, của xe giữ nhịp, và trong `gate_crossing`) đo dọc route của xe ([scenario_forge_route.py](../bridge/scenario_forge_bridge/scenario_forge_route.py), `Ruler`). Đo theo đường thẳng dọc hướng gate thì sai trên khúc cua và qua giao lộ: trên CARLA, quãng chạy đà 120 m qua giao lộ chỉ đo được 67 m. Xe giữ nhịp chưa nhận route (tick đầu): chỉ chạy `ratio × v_ego`.

Không dùng điều kiện OpenSCENARIO "tới gate AND đúng tốc độ": trong ScenarioRunner 0.9.16, mỗi điều kiện của `ConditionGroup` là oneshot, nên AND nghĩa là "mỗi điều kiện đã đúng một lần", không phải "đúng cùng lúc".

## 9. Bridge chạy một test case

`RunExecutor._run_one` và `run_case` ([runner.py](../bridge/scenario_forge_bridge/runner.py)):

1. Kiểm tra `sha256(xosc) == xosc_sha256`. Lệch: `XOSC_HASH_MISMATCH`.
2. Giữ khóa CARLA.
3. Thăm dò CARLA qua `carla.Client` trong runner (`probe_carla_rpc`, timeout 10 s). Không tới được: `CARLA_UNREACHABLE`.
4. Chuyển runner theo phiên bản CARLA. Không có runner: `CARLA_VERSION_MISMATCH`.
5. Gửi `job.started`.
6. Tạo thư mục `<thư mục cấu hình>/runs/<run_id>/<case_key>/`. Ghi XOSC đã qua `prepare_xosc`.
7. Dọn world CARLA (`CLEANUP_CODE`, tối đa 20 s): tắt synchronous mode, xóa vehicle, walker, sensor còn sót. Dọn lỗi chỉ ghi log.
8. Mở tiến trình camera (`CAMERA_CODE`) khi `camera = follow` và máy không phải máy CARLA mặc định.
9. Mở tiến trình ghi trace (`TRACE_CODE`).
10. Chạy `<runner_python> scenario_runner.py --openscenario <file> --host --port --timeout 60 --sync --frameRate <sim_hz> --json --outputDir <thư mục>`. Output ghi vào `runner.log`. CARLA chạy đồng bộ, bước cố định `1/sim_hz` s (cấu hình `sim_hz`, mặc định 100, đổi bằng `scenario-forge-bridge config --sim-hz`, 10–200). Trước đây CARLA chạy bất đồng bộ, các bước cách nhau 11–95 ms tùy tải máy. Bridge dừng ScenarioRunner (quá thời gian, hủy) thì dọn world ngay (`cleanup_world`): ScenarioRunner bị dừng để lại CARLA ở chế độ đồng bộ, đứng hình tới case sau.
11. Chờ ScenarioRunner thoát (mục 9.2).
12. Dừng camera. Chờ trace tự ghi tối đa `TRACE_SELF_EXIT_S = 3` s, rồi gửi SIGTERM.
13. Đọc báo cáo (`parse_result`), phán quyết (`judge`), thêm `ego_driver` và `min_ttc_seconds` vào `metrics`.
14. Gửi `job.completed` hoặc `job.failed`.
15. Sau `job.completed`, gửi trace ở nền (mục 11.2).

### 9.1. `prepare_xosc`

`prepare_xosc` sửa XOSC để ScenarioRunner kết thúc và chấm được kịch bản:

| Sửa | Lý do (theo docstring trong code) |
|---|---|
| Đánh dấu xe `hero`/`Ego` là `type = ego_vehicle` (`_ensure_ego`) | ScenarioRunner chỉ tạo criteria cho ego. Không có ego thì không có báo cáo. |
| Đổi `RelativeTargetLane value="0"` thành `±1` về phía xe được tham chiếu (`_fix_lane_changes`) | ScenarioRunner chia cho 0 |
| Gắn controller ADS cho ego trong Init (`_assign_ads`) | Mục 8 |
| Xe khác chưa có controller: gắn `NO_BRAIN_CONTROLLER`, `max_deceleration` = mức giảm tốc lớn nhất trong các `SpeedAction` của xe đó (`_drive_actors_exactly`). Xe đỗ (tốc độ 0) cũng nhận controller này và đứng yên. `Pedestrian` không nhận controller: ScenarioRunner tự gắn `PedestrianControl` cho walker, đi thẳng theo hướng mặt với tốc độ `SpeedAction` đặt | ScenarioRunner đặt tốc độ mới ngay lập tức. Controller giảm tốc kế hoạch theo `max_deceleration`; tăng tốc thì ngay lập tức. |
| Chuyển `RoutingAction` trong Init thành event của Act đầu | Route trong Init giữ kịch bản `RUNNING` tới waypoint cuối |
| Thêm `StopTrigger` theo `SimulationTimeCondition` cho Act thiếu nó. Giá trị lấy từ StopTrigger của Storyboard, mặc định `END_AFTER_S = 60` s. | ScenarioRunner bỏ qua StopTrigger cấp Storyboard, trừ điều kiện `criteria_*` |
| Thêm `EndActOnCollision` (`_stop_on_ego_collision`) | Act dừng khi ego va chạm |
| Thêm event `HoldUntilEnd` (`_hold_until_stop`) | Act không kết thúc sớm khi maneuver xong |
| Có ADS: dời `HoldUntilEnd` ra sau giới hạn của Act thêm `HOLD_AFTER_STOP_S = 1.0` s (`_hold_after_stop`) | `SpeedAction` của event giữ không tác động lên ego do ADS lái |
| Có ADS và `sf_ads`: xuất phát đứng yên, gate, xe giữ nhịp, timeline từ gate (`_start_standing`, `_play_from_gate`) | Mục 8.1 |
| Thêm `criteria_CollisionTest` vào StopTrigger của Storyboard | Không có criteria thì mọi lần chạy đều "đạt" |

### 9.2. Thời gian chờ và hằng số

| Hằng số | Giá trị | Ý nghĩa |
|---|---|---|
| `timeout_s` của test case | 300 s (từ Backend). Thiếu thì 300 s. | Quá hạn: dừng ScenarioRunner, `TIMEOUT` |
| `CARLA_CLIENT_TIMEOUT_S` | 60 s | `--timeout` của ScenarioRunner |
| `EXIT_MARKER`, `EXIT_GRACE_S` | `"No more scenarios .... Exiting"`, 15 s | ScenarioRunner in dòng này mà 15 s sau chưa thoát thì Bridge dừng nó |
| `KILL_GRACE_S` | 10 s | Từ SIGTERM tới SIGKILL |
| `POLL_S` / `CANCEL_POLL_S` | 5 s / 0,5 s | Chu kỳ kiểm tra |
| `PROGRESS_EVERY_S` | 30 s | Chu kỳ ghi log tiến độ |
| `CLEANUP_TIMEOUT_S` | 20 s | Giới hạn dọn world |

### 9.3. `parse_result`

1. Bỏ qua `trace.json`. Chọn file `*.json` mới nhất trong thư mục làm việc.
2. Log có `Traceback (most recent call last)`: `SCENARIO_RUNNER_ERROR`.
3. Không có báo cáo và tiến trình chết vì tín hiệu: `SCENARIO_RUNNER_CRASHED`. Không có báo cáo vì lý do khác: `SCENARIO_RUNNER_ERROR`.
4. Báo cáo thiếu `CollisionTest` hoặc `actual` không hợp lệ: `SCENARIO_RUNNER_ERROR`.
5. Tổng `CollisionTest.actual > 0`: `FAIL`. Ngược lại: `PASS`.

Exit code của ScenarioRunner không quyết định phán quyết. Code ghi chú rằng ScenarioRunner có thể trả 120 khi không flush được stdout.

`metrics` của `job.completed`: `collision`, `collision_count`, `criteria`, `scenario_duration_s`, `wall_time_ms`, `runner`, `runner_success`, `ego_driver`, và khi có: `critical_actor`, `collision_with`, `invalid_reason`, `min_ttc_seconds`.

## 10. Phán quyết

### 10.1. Bridge: hàm `judge`

agent ghi hai tham số toàn cục vào XOSC ([agent/app/scenario/render.py](../agent/app/scenario/render.py)):

- `critical_actor`: tên `ScenarioObject` của tác nhân gây sự cố. Tên này cũng là `role_name` trong CARLA.
- `incident_start_s`: T0, thời điểm sự cố bắt đầu, đã cộng `lead_in_s`. T0 tùy hành vi: `cut_in` là lúc tác nhân đã đi ngang 0,375 m về phía làn ego (ngưỡng lateral wander của UN R157). `sudden_brake` là lúc bắt đầu phanh. `cut_out_reveal` là lúc xe che bắt đầu chuyển làn. Hành vi khác là lúc tác nhân bắt đầu hiện ra.

`incident_facts` đọc hai tham số này. Bridge gọi `judge` khi có `critical_actor` và có trace.

```mermaid
flowchart TD
    A[parse_result: PASS/FAIL theo CollisionTest] --> B{XOSC có critical_actor<br/>và có trace?}
    B -- không --> Z[Giữ phán quyết CollisionTest]
    B -- có --> C{Trace có sự kiện va chạm?}
    C -- có --> T{Va chạm trước incident_start_s?}
    T -- có --> INV0[INVALID: va chạm trước khi sự cố bắt đầu]
    T -- không --> D{Vật va đầu tiên có role = critical_actor,<br/>hoặc lần chạy có ADS?}
    D -- có --> FAIL[FAIL]
    D -- không --> INV1[INVALID: va vật khác trước]
    C -- không --> E{CollisionTest đếm va chạm?}
    E -- có --> KEEP[Giữ FAIL]
    E -- không --> F{scenario_duration_s < incident_start_s?}
    F -- có --> INV2[INVALID: kết thúc trước khi sự cố bắt đầu]
    F -- không --> PASS[PASS]
```

| Phán quyết | Nhãn trên giao diện | Điều kiện |
|---|---|---|
| `PASS` | Xử lý được | Ego không va chạm, và kịch bản chạy tới hoặc qua `incident_start_s` |
| `FAIL` | Không xử lý được | Va chạm đầu tiên của ego, từ `incident_start_s` trở đi, là với tác nhân gây sự cố. Lần chạy có ADS: va chạm với bất kỳ vật nào từ `incident_start_s` trở đi. Hoặc ScenarioRunner đếm va chạm mà trace không ghi được. |
| `INVALID` | Không hợp lệ | Va chạm đầu tiên xảy ra trước `incident_start_s`. Hoặc (no-brain) va chạm đầu tiên là với vật khác (xe khác, lan can). Hoặc kịch bản kết thúc trước `incident_start_s`. |
| `ERROR` | Lỗi | Bridge hiện không gửi giá trị này. INFERENCE: giá trị đến từ đường chạy cũ. |

XOSC cũ không có `critical_actor`, hoặc lần chạy không có trace: phán quyết theo `CollisionTest`.

Lần chạy từ đứng yên (mục 8.1): trước `judge`, `judge_gate` tìm trong trace lúc ego qua gate (`gate_crossing`, nội suy giữa hai frame). T0 = lúc qua; `incident_start_s` dời thành `T0 + (incident_start_s − gate_time_s)`. `metrics` thêm `t0_s`, `ego_speed_at_t0_mps`. Lần chạy `INVALID` (`metrics.invalid_code`) khi:

| `invalid_code` | Khi |
|---|---|
| `INVALID_ADS_SPEED` | Qua gate với tốc độ ngoài `speed_mps ± tolerance_mps` |
| `INVALID_ADS_EARLY_SLOWDOWN` | Đã đạt tốc độ, rồi giảm tốc và qua gate chậm hơn dung sai |
| `INVALID_TIMEOUT` | Không tới gate |
| `INVALID_NO_TRACE` | Không có trace để xác định T0 |

Va chạm hợp lệ: sự kiện `sensor.other.collision` trên ego, vật va không phải mặt đường (`IGNORED_COLLISION_TYPES`), xung lực ≥ `MIN_COLLISION_IMPULSE = 5`. Kịch bản dừng ở va chạm hợp lệ đầu tiên (`EndActOnCollision`). Không ghi thêm sau va chạm: `delay` của điều kiện OpenSCENARIO trong ScenarioRunner chỉ hoãn lúc bắt đầu xét điều kiện, không hoãn lúc dừng.

Không va chạm: Act dừng theo giới hạn thời gian. Lần chạy có ADS còn dừng khi ego đứng yên sau `incident_start_s`, trừ lần chạy từ đứng yên (mục 8.1).

### 10.1a. agent: kịch bản hợp lệ và lần chạy đúng kế hoạch

Một kịch bản corner case chỉ được lưu khi qua hai bước:

1. Mô phỏng ([check.py](../agent/app/scenario/check.py), `passive_collision_problems`): ego không phản ứng va chạm critical actor trong khoảng [T0 − 0,2 s, thời lượng − 1,5 s]. Phần chồng ngang ≥ 30% chiều rộng của xe hẹp hơn (`SOLID_OVERLAP_SHARE`). Va chạm vẫn còn khi tốc độ ego ±2 km/h và mọi hành động sớm/muộn 0,2 s.
2. CARLA no-brain: phán quyết `FAIL` (mục 10.1). Trước đó agent so trace với kế hoạch tại T0 ([run_check.py](../agent/app/scenario/run_check.py)), theo cách Euro NCAP giữ dung sai trước T0:

| Đại lượng | Đo ở đâu | Dung sai |
|---|---|---|
| Tốc độ ego | Trung bình trong [T0 − 1 s, T0] | ±2 km/h |
| Khoảng cách đầu ego tới đuôi critical actor theo hướng ego | Tại T0 | ±1 m |
| Tốc độ critical actor | Tại T0, theo hướng đường của ego. Người đi bộ: tốc độ của chính người đó, lớn nhất trong [T0, T0 + 1 s] (walker cần vài khung hình để đạt tốc độ) | ±2 km/h |

Lúc bắt đầu kịch bản là mẫu trace đầu tiên ego đạt 90% tốc độ kế hoạch (`START_SHARE`). Nếu ngay mẫu đầu tiên ego đã đạt tốc độ và đã ở trước vị trí spawn kế hoạch d mét theo hướng xe (recorder bắt đầu ghi muộn), lúc bắt đầu lùi lại d / v_ego (`_late_recorder_s`). Lỗi gặp thực tế trên CARLA 100 Hz: d = 1,0–4,3 m, T0 tính muộn 0,06–0,26 s, ego (60 km/h) trông như gần xe máy (≈40 km/h) hơn kế hoạch tới 1,4 m.

Lệch dung sai: agent chạy lại. Hết lượt: case lỗi `CARLA_VALIDATION_UNAVAILABLE`, thông báo bắt đầu bằng `CARLA_RUN_OFF_PLAN`. Khi khoảng cách lệch, thông báo ghi thêm ego xuất hiện lệch bao nhiêu mét dọc và ngang so với `plan.start_poses`, quãng ego chạy từ lúc bắt đầu tới T0 so với kế hoạch, và với tác nhân đặt theo tọa độ (người đi bộ, xe đỗ) vị trí nó xuất hiện lệch bao nhiêu mét dọc và ngang hướng ego (`_gap_parts`). Người đi bộ phải bị đầu ego đâm: lúc va chạm (sự kiện collision trong trace), tâm người đó cách đầu ego quá `FRONT_HIT_M = 1` m (chạm hông hoặc đuôi xe) thì lần chạy lệch kế hoạch; thông báo ghi quãng người đó chạy được trong 1 s sau T0 so với kế hoạch (`_front_hit`). Quãng kế hoạch tính cả lúc tăng tốc từ đứng yên với `WALKER_ACCEL_MPS2`.

Số liệu prompt nêu (tốc độ ego, "cách 10 m", tốc độ tác nhân) được đo tại T0 và giữ cố định: tốc độ ego đúng bằng số nêu, khoảng cách ±1 m, tốc độ tác nhân ±2 km/h.

Xe đỗ và người đứng làm nền (agent mục 6.3) có `role_name` `parked<n>`, `bystander<n>`. Ego đâm một trong số đó trước critical actor: `INVALID`.

### 10.2. Backend giữ phán quyết

`collision_verdict(verdict, metrics)` ([verdict.py](../backend/app/modules/bridge/verdict.py)):

1. `verdict` là `ERROR` hoặc `INVALID`: giữ nguyên.
2. `metrics` có `critical_actor`: giữ nguyên phán quyết của Bridge.
3. Có `CollisionTest` hợp lệ trong `metrics.criteria`: `FAIL` khi tổng `actual > 0`, ngược lại `PASS`.
4. Không có `CollisionTest`: giữ nguyên.

Backend gọi hàm này khi ghi `RunResult` và khi trả dữ liệu cho Frontend (`job_view`, `run_views`).

Trước khi ghi `RunResult`, Backend so `revision` và `xosc_sha256` Bridge gửi với test case. Lệch thì job → `FAILED`, `RESULT_MISMATCH`.

## 11. trace.v1 và Run Replay

### 11.1. Bridge ghi trace

Tiến trình `TRACE_CODE` chạy trong runner, song song với ScenarioRunner:

1. Chờ ego (`role_name` là `hero`, `ego` hoặc `ego_vehicle`) tối đa 600 s.
2. Gắn `sensor.other.collision` vào ego.
3. Lấy mẫu mọi vehicle và walker trên `world.on_tick`, `TRACE_HZ = 10` lần mỗi giây mô phỏng. Bước lấy mẫu là `round(1 / (hz × fixed_delta_seconds))` tick. World không có bước cố định thì Bridge tính bước từ hai snapshot.
4. Ghi `trace.json` khi ego biến mất hoặc khi nhận SIGTERM.

Lỗi ghi trace không làm hỏng test case.

| Trường | Nội dung |
|---|---|
| `schema` | `"trace.v1"` |
| `map_name`, `ads`, `hz` | Map, ADS, tần số lấy mẫu |
| `actors` | `{"<actor_id>": {role, type_id, kind (vehicle/walker), length, width}}` |
| `frames` | `[{t, a: [[actor_id, x, y, yaw_deg, speed_mps], …]}]`. Tọa độ CARLA. `t` tính từ mẫu đầu tiên. |
| `events` | `[{t, type: "collision", actor (ego id), other, other_type, x, y}]`. Mỗi vật khác chỉ ghi lại sau 1 s không chạm. |
| `summary` | `duration_s`, `ego_max_speed` (m/s), `min_ttc_s`, `min_distance_m` |

Cách tính `summary` (xấp xỉ, theo chú thích trong code):

- `min_distance_m`: khoảng cách tâm trừ nửa chiều dài hai xe, nhỏ nhất bằng 0.
- `min_ttc_s`: chỉ tính xe phía trước ego, lệch ngang tối đa 2,5 m, tốc độ áp sát lớn hơn 0,1 m/s. Giá trị bằng khoảng hở dọc chia tốc độ áp sát.

### 11.2. Gửi và lưu trace

| Bước | Chi tiết |
|---|---|
| Bridge gửi | `POST /bridge/runs/{run_id}/cases/{test_case_id}/trace`, body gzip, `Content-Encoding: gzip`, Bearer device token |
| Giới hạn | `max_trace_bytes = 20 MB` trước và sau giải nén |
| Chưa có kết quả | 409 `RESULT_NOT_READY`. Bridge thử lại `TRACE_RETRIES = 5` lần, cách `TRACE_RETRY_DELAY_S = 3` s. Bridge cũng thử lại khi lỗi mạng hoặc 5xx. |
| Backend lưu | Artifact `kind = TRACE`, gzip, tên `trace-<run>-<case>.json.gz`, gắn vào `RunResult` qua `RunResultArtifact` vai trò `TRACE`. Gửi lại nội dung khác thì Backend thay nội dung. |
| Backend báo | `run.updated`. `SimulatorRunJob.has_trace = true`. |
| Frontend đọc | `GET /projects/{pid}/simulator-runs/{run_id}/cases/{test_case_id}/trace` trả JSON đã giải nén. Chưa có: 404. |

Trace của lần kiểm tra cho agent đi trong `validate.result`. Backend lưu trace đó khi lưu test case ([generation/validation_trace.py](../backend/app/modules/generation/validation_trace.py)). Frontend đọc qua `GET /projects/{pid}/test-cases/{id}/validation-trace`.

### 11.3. Run Replay

[run-replay.tsx](../frontend/src/features/simulator-runs/run-replay.tsx) vẽ lần chạy từ trên xuống bằng canvas:

- Vị trí xe lấy từ `frames`. Va chạm lấy từ `events`.
- Làn đường lấy từ `GET /carla-catalog/snapshots/{id}/lanes`.
- Tuyến dự kiến lấy từ XOSC. XOSC dùng hệ tọa độ OpenSCENARIO, nên Frontend lật trục y. Frontend so vị trí đầu của ego trong trace để biết file có bị lật hay không.

Trang: `/projects/{pid}/simulator-runs/{id}/cases/{caseId}`. Trang có hai chế độ: lần chạy này (ego do ADS lái) và bản ghi lúc sinh test case (ego không phản ứng).

## 12. Máy CARLA mặc định và CARLA của người dùng

| | Máy CARLA mặc định (`SHARED`) | CARLA của người dùng (`OWN`) |
|---|---|---|
| Bridge | Một Bridge `is_shared = true`, chọn Bridge có `id` nhỏ nhất chưa thu hồi | Bridge người dùng ghép bằng mã 6 số |
| Đăng ký | `python -m app.register_shared_bridge --name "…"` trên Backend. In device token một lần. `--rotate` cấp token mới. | `pair <mã>` |
| Trên máy CARLA | `login --token <token> --server <api>`, `setup-runner`, `sync --shared`, `run` | `setup-runner`, `pair`, `run` |
| Dữ liệu map | Snapshot `DEFAULT`, `project_id = NULL`, dùng cho mọi project `SHARED` | Snapshot `WORKER` của project |
| Phiên bản CARLA | `shared_carla_version = "0.9.15"` ([config.py](../backend/app/shared/config.py)) | Theo máy người dùng |
| Hàng đợi | Một hàng FIFO cho mọi project. Chỉ phiên đầu hàng được gửi. | Mỗi Bridge một hàng đợi riêng trong bộ nhớ Bridge |
| Giới hạn | 10 test case mỗi phiên, 5 phiên mỗi người mỗi giờ | Tối đa 500 test case mỗi request |
| ADS | ADS có `shared: true` | Mọi ADS trong `ADS_OPTIONS` |
| Camera | Không di chuyển camera | `follow` hoặc `off` |
| Tài khoản khách | Được dùng | KHÔNG ĐƯỢC (`ensure_not_guest` khi `PUT /runtime` sang `OWN` và khi tạo mã ghép) |

Quy tắc đổi chế độ (`switch_mode` trong [runtime/service.py](../backend/app/modules/runtime/service.py)):

1. Bật một chế độ thì tắt chế độ kia.
2. Mọi phiên chạy chưa xong của chế độ cũ bị hủy. Job → `CANCELLED`, `error_code = "MODE_SWITCHED"`. Phiên → `CANCELLED`. Bridge đang chạy nhận `run.cancel`.
3. Rời `OWN` thì Backend thu hồi kết nối Bridge của project.
4. Ghép Bridge thì project chuyển sang `OWN`.
5. Project chưa chọn chế độ (`runtime_mode = NULL`) được lọc như `OWN` ([runtime/scope.py](../backend/app/modules/runtime/scope.py)).

API chế độ chạy: `GET /projects/{pid}/runtime`, `GET /projects/{pid}/runtime/switch-preview?mode=…`, `PUT /projects/{pid}/runtime` (quyền `suite:run`).

Chạy thường trực máy CARLA mặc định bằng systemd ([bridge/scripts/systemd/](../bridge/scripts/systemd/)):

| Unit | Lệnh | Ghi chú |
|---|---|---|
| `carla.service` | `/opt/carla/CarlaUE4.sh -RenderOffScreen -nosound -carla-rpc-port=2000` | `Restart=always`, `RuntimeMaxSec=12h` |
| `scenario-forge-bridge.service` | `scenario-forge-bridge run --exit-when-carla-down 120` | `Requires=carla.service`, `SF_BRIDGE_TOKEN_STORE=file`, `Restart=always` |

`/opt/carla`, user `carla` và đường dẫn file chạy trong hai unit là giá trị ví dụ. Người vận hành PHẢI sửa theo máy thật.

Watchdog CARLA thăm dò mỗi `WATCHDOG_SECONDS = 30` giây. CARLA không phản hồi liên tục quá N giây thì Bridge thoát mã 3 (`CARLA_DOWN_EXIT`).

## 13. Mã lỗi job

| `error_code` | Bên tạo | Nguồn trong code | Ý nghĩa |
|---|---|---|---|
| `XOSC_HASH_MISMATCH` | Bridge | `CaseFailed`, `_run_one` | XOSC nhận được không khớp `xosc_sha256` |
| `CARLA_UNREACHABLE` | Bridge | `CaseFailed`, `_run_one` | Không kết nối được CARLA qua RPC |
| `CARLA_VERSION_MISMATCH` | Bridge | `CaseFailed` hoặc `run.rejected` | CARLA đang chạy bản chưa có runner |
| `RUNNER_NOT_READY` | Bridge | `run.rejected` | Thiếu `runner_python`, `scenario_runner.py` hoặc `PythonAPI/carla/agents` |
| `UNKNOWN_ADS` | Bridge | `run.rejected` hoặc `CaseFailed` | Bridge không có ADS được yêu cầu |
| `ADS_START_UNAVAILABLE` | Bridge | `CaseFailed`, `prepare_xosc` | ADS `cruise` mà XOSC không có `sf_ads` (sinh trước khi có, hoặc làn phía sau quá ngắn) |
| `INVALID_XOSC` | Bridge | `CaseFailed`, `prepare_xosc` | XOSC thiếu `Storyboard`, hoặc thiếu ego/Init khi gắn ADS |
| `TIMEOUT` | Bridge | `CaseFailed`, `run_case` | ScenarioRunner chạy quá `timeout_s` |
| `SCENARIO_RUNNER_ERROR` | Bridge | `CaseFailed`, `parse_result`, `run_case` | Có traceback, không có báo cáo, thiếu `CollisionTest`, hoặc không chạy được `runner_python` |
| `SCENARIO_RUNNER_CRASHED` | Bridge | `CaseFailed`, `parse_result` | Tiến trình chết vì tín hiệu (ví dụ SIGSEGV) trước khi tạo báo cáo |
| `BRIDGE_ERROR` | Bridge | `_run_one` | Exception khác trong Bridge |
| `CANCELLED` | Bridge | `CaseFailed` | Phiên bị hủy. Bridge không gửi kết quả của phiên đã hủy. |
| `TIMEOUT` | Backend | `fail_timed_out` | Job `RUNNING` quá `timeout + 60` s không có kết quả |
| `MISSING_RESULT` | Backend | `_apply`, `run.completed` | Bridge kết thúc phiên mà không gửi kết quả job |
| `RESULT_MISMATCH` | Backend | `_apply`, `job.completed` | `revision` hoặc `xosc_sha256` lệch test case |
| `MODE_SWITCHED` | Backend | `switch_mode` | Job bị hủy vì project đổi chế độ chạy (trạng thái `CANCELLED`) |

## 14. Báo cáo tỉ lệ xử lý được theo yếu tố

Trang phiên chạy (`/projects/{pid}/simulator-runs/{id}`) có bảng "Tỉ lệ xử lý được theo yếu tố" (`CoverageReport` trong [run-screens.tsx](../frontend/src/features/simulator-runs/run-screens.tsx)).

Dữ liệu:

- Backend gửi `factors` cho mỗi job. `case_factors` đọc `scenario_input.test_spec.test_scenario` của test case với các khóa `behaviour`, `weather_preset`, `lighting`, `speed_band` (`FACTORS` trong [runs_router.py](../backend/app/modules/bridge/runs_router.py)).
- Frontend thêm nhóm `danger_level` (mức độ khó).

Cách tính:

1. Chỉ lấy job có phán quyết `PASS` hoặc `FAIL`. Bỏ `INVALID` và lỗi.
2. Với mỗi yếu tố và mỗi giá trị: đếm tổng job và số job `PASS`.
3. Tỉ lệ = `PASS / tổng`, làm tròn tới phần trăm.

| Nhóm | Khóa | Nhãn |
|---|---|---|
| Mức độ khó | `danger_level` | `LOW`/`MEDIUM`/`HIGH`/`CRITICAL`, sắp theo thứ tự này |
| Hành vi | `behaviour` | `BEHAVIOUR_LABEL` |
| Thời tiết | `weather_preset` | Tên preset |
| Ánh sáng | `lighting` | `LIGHTING_LABEL` |
| Dải tốc độ | `speed_band` | `SPEED_BAND_LABEL` |

Bảng tổng của phiên (`SimulatorRunSummary`): `passed` đếm `PASS`, `failed` đếm `FAIL`, `invalid` đếm `INVALID`, `errors` đếm `ERROR` cộng số job `FAILED`.

## 15. Giới hạn đã biết

- Report chưa có `ack` chỉ nằm trong bộ nhớ Bridge. Tắt hẳn Bridge thì mất ([runner.py](../bridge/scenario_forge_bridge/runner.py), `unacked`).
- Bộ đếm nhập sai mã ghép nằm trong bộ nhớ từng tiến trình Backend.
- Trạng thái đồng bộ catalog (`hub.syncs`) nằm trong bộ nhớ. Backend khởi động lại thì mất tiến độ đang hiện.
- Yêu cầu đồng bộ catalog qua WebSocket không giữ `RunExecutor.carla`. Đồng bộ trong lúc chạy test case làm CARLA đổi map giữa chừng.
- Test case quá hạn CÓ THỂ để lại xe trên map. Bridge dọn world trước test case kế tiếp.
- `check-carla` và lệnh `pair` chỉ thử TCP tới cổng RPC. Heartbeat, watchdog và mỗi test case thăm dò qua `carla.Client` khi runner đã cài.
