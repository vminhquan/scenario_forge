# 22 — Shared runtime (máy CARLA mặc định) và Run Replay

Hai chế độ chạy cho mỗi project, loại trừ nhau:

| Chế độ | Ý nghĩa |
|---|---|
| `SHARED` | Máy CARLA mặc định của hệ thống (một Bridge đăng ký bằng lệnh admin, `bridges.is_shared = true`). Người dùng không pair, không sync. Map đã được sync sẵn thành snapshot `DEFAULT`. ADS luôn là `simple`. |
| `OWN` | CARLA trên máy người dùng: pair OTP, sync, chọn ADS như trước. |

`projects.runtime_mode` = `NULL` (chưa chọn) / `SHARED` / `OWN`.

## Quy tắc

1. Bật chế độ này thì chế độ kia bị ngắt. Chuyển chế độ **huỷ mọi run chưa xong** của chế độ cũ (job → `CANCELLED`, `error_code = MODE_SWITCHED`), gửi `run.cancel` tới Bridge đang chạy. Rời `OWN` thì revoke connection đang active.
2. Pair thành công một Bridge vào project ⇒ project chuyển sang `OWN` (huỷ run SHARED).
3. Mọi danh sách (map/snapshot, test case, test suite, run) chỉ hiện dữ liệu của chế độ đang bật:
   - Test case thuộc `SHARED` ⇔ `catalog_snapshot_id` trỏ tới snapshot `DEFAULT` do shared bridge upload (`worker_installation_id` là một bridge `is_shared`).
   - Mọi test case khác (kể cả không có snapshot) thuộc `OWN`.
   - Run: `test_suite_runs.target` (`NULL` của run cũ = `OWN`).
   - Project chưa chọn chế độ (`NULL`) được coi như `OWN` khi lọc.
4. Shared bridge chạy một run một lúc, hàng đợi FIFO toàn cục cho mọi project.

## Backend API (prefix `/api/v1`)

### Project runtime — `/projects/{pid}/runtime`

`GET /projects/{pid}/runtime` (quyền `testcase:read`)

```json
{
  "mode": "SHARED",                 // null | "SHARED" | "OWN"
  "shared": {
    "available": true,              // có shared bridge đã đăng ký
    "online": true,
    "carla_reachable": true,
    "name": "Máy CARLA mặc định",
    "maps": [{"snapshot_id": 12, "map_name": "Town03", "carla_version": "0.9.16", "synced_at": "..."}],
    "queue_length": 2,              // run SHARED chưa xong (mọi project)
    "max_cases_per_run": 10,
    "runs_per_user_per_hour": 5
  }
}
```

`GET /projects/{pid}/runtime/switch-preview?mode=OWN` → `{"mode": "OWN", "cancel_runs": 2, "cancel_jobs": 7, "revoke_connection": false}`

`PUT /projects/{pid}/runtime` body `{"mode": "SHARED" | "OWN"}` (quyền `suite:run`) → giống `GET` + `"cancelled_runs": [ids]`.

Project event (WS `/projects/{pid}/bridges/events`): `{"type": "runtime.changed", "mode": "SHARED", "cancelled_runs": [..]}`.

Shared status thay đổi (online/offline/CARLA/queue) được phát tới **mọi project đang ở SHARED** trên cùng WS:
`{"type": "shared.status", "online": true, "carla_reachable": true, "queue_length": 1}`.

### Catalog

`GET /carla-catalog/snapshots` — giữ tham số `source`, nhưng kết quả **luôn lọc theo chế độ**: `SHARED` chỉ trả snapshot DEFAULT của shared bridge; `OWN`/`NULL` chỉ trả snapshot của project (WORKER của server hiện tại + IMPORT). `metadata-options` lọc tương tự.

`GET /carla-catalog/snapshots/{id}/lanes` →

```json
{"snapshot_id": 12, "map_name": "Town03",
 "bounds": {"min_x": -150, "min_y": -210, "max_x": 250, "max_y": 210},
 "lanes": [{"road_id": 1, "lane_id": -1, "junction": false, "width": 3.5, "points": [[x, y], ...]}]}
```

Toạ độ là toạ độ CARLA (x, y; y hướng xuống trong UE4 — frontend tự lật nếu cần, giống `xosc-preview.tsx`).

### Simulator runs

`POST /projects/{pid}/simulator-runs` body `{connection_uid?: string, test_case_ids: number[], ads?: string}`

- Project ở `SHARED`: bỏ qua `connection_uid`, `ads` luôn `simple`, tối đa `max_cases_per_run` case, tối đa `runs_per_user_per_hour` run/user/giờ (429 `RATE_LIMITED`). Shared bridge offline vẫn xếp hàng.
- Project ở `OWN`/`NULL`: như cũ (cần `connection_uid`).
- Case không thuộc chế độ hiện tại → 422 `CASE_NOT_IN_RUNTIME_MODE`.

`SimulatorRunDetail` thêm: `target: "SHARED" | "OWN"`, `queue_position: int | null` (chỉ SHARED, 1 = đang chạy/đầu hàng). `bridge` của run SHARED: `{"connection_uid": null, "name": "Máy CARLA mặc định", "online": bool}` (`connection_uid` nay nullable).

`SimulatorRunJob` thêm `has_trace: bool`. Job huỷ do đổi chế độ có `status = CANCELLED`, `error_code = MODE_SWITCHED`.

`GET /projects/{pid}/simulator-runs` chỉ trả run của chế độ hiện tại.

`GET /projects/{pid}/simulator-runs/{run_id}/cases/{test_case_id}/trace` → nội dung `trace.v1` (JSON, đã giải nén). 404 khi chưa có.

### Test case / Test Suite

Mọi endpoint liệt kê test case (danh sách, approve, Test Suite) lọc theo chế độ hiện tại. Endpoint chi tiết một case vẫn trả case dù khác chế độ.

## Bridge ⇄ backend

### Đăng ký shared bridge (một lần, trên backend)

```bash
docker compose exec backend python -m app.register_shared_bridge --name "Máy CARLA mặc định"
# in ra device token (chỉ một lần). --rotate cấp token mới cho shared bridge đã có.
```

Trên máy CARLA:

```bash
scenario-forge-bridge login --token <device-token> --server https://<api>   # lưu token như `pair`
scenario-forge-bridge sync --shared        # đọc mọi map, upload thành snapshot DEFAULT
scenario-forge-bridge run                  # không dừng khi không có project nào (shared)
```

### WS `bridge.welcome`

Thêm `"shared": true|false`. Shared bridge có `connections: []` và **không được dừng** vì "không còn project".

### Catalog upload — `POST /bridge/catalog`

`connection_uid` nay optional. Bridge `is_shared` (không cần `connection_uid`) → snapshot `source=DEFAULT`, `project_id=NULL`. Bridge thường thiếu `connection_uid` → 404 như cũ.

### Pair

`POST /bridge/pair` với device token của shared bridge → 409 `SHARED_BRIDGE_CANNOT_PAIR`.

### Huỷ run — backend → Bridge

`{"type": "run.cancel", "run_id": 42, "reason": "MODE_SWITCHED"}`

Bridge: dừng ScenarioRunner (và các tiến trình phụ) nếu đang chạy case của run đó, bỏ các case còn lại, bỏ run khỏi hàng đợi, **không** gửi `run.completed` cho run đã huỷ. Dọn world (xoá vehicle/walker, tắt synchronous mode) trước case kế tiếp. Kết quả muộn của job đã huỷ vẫn được backend ack (`duplicate: true`) nên không gửi lại mãi.

### Trace — `POST /bridge/runs/{run_id}/cases/{test_case_id}/trace`

Auth `Authorization: Bearer <device token>`, body gzip JSON (`Content-Encoding: gzip`), tối đa 20 MB sau giải nén. Gửi **sau** `job.completed` (backend cần `run_results` đã có): 409 `RESULT_NOT_READY` ⇒ Bridge thử lại (5 lần, cách 3 s). Trả `{"stored": true}`; gửi lại cùng nội dung là idempotent.

`trace.v1`:

```json
{
  "schema": "trace.v1",
  "map_name": "Town03",
  "ads": "simple",
  "hz": 10,
  "actors": {
    "231": {"role": "hero", "type_id": "vehicle.lincoln.mkz_2020", "kind": "vehicle", "length": 4.9, "width": 2.1},
    "232": {"role": "adversary", "type_id": "vehicle.audi.tt", "kind": "vehicle", "length": 4.2, "width": 1.9}
  },
  "frames": [
    {"t": 0.0, "a": [[231, 102.3, -5.1, 90.0, 0.0], [232, 110.0, -1.6, 90.0, 8.3]]}
  ],
  "events": [
    {"t": 6.4, "type": "collision", "actor": 231, "other": 232, "x": 105.1, "y": -4.0}
  ],
  "summary": {"duration_s": 9.0, "ego_max_speed": 12.4, "min_ttc_s": 0.8, "min_distance_m": 0.0}
}
```

- `a[i] = [actor_id, x, y, yaw_deg, speed_mps]` (toạ độ CARLA).
- `role`: `role_name` của actor (`hero`/`ego` cho ego; tên entity trong XOSC cho actor khác).
- `kind`: `vehicle` | `walker`.
- Bridge cũng đưa `min_ttc_seconds` (= `summary.min_ttc_s`) vào `metrics` của `job.completed` khi tính được.

Trace ghi bằng một tiến trình con chạy `runner_python` (như camera follow), kết nối CARLA, ghi `world.on_tick` mỗi `20/hz` tick, dừng khi ego biến mất. Trace là phụ: lỗi ghi trace không làm hỏng test case.

## Máy shared (Linux)

`bridge/scripts/systemd/carla.service`, `scenario-forge-bridge.service`: Restart=always; Bridge thoát mã ≠ 0 khi CARLA không phản hồi liên tục quá 2 phút (`--exit-when-carla-down 120`) để systemd khởi động lại.
