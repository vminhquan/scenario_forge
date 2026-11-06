# 07 — Test Suite, phiên chạy và kết quả

Nguồn: `backend/app/modules/testsuite`, `bridge/runs_router.py`, `bridge/runs.py`, `bridge/verdict.py`, `execution/router.py`, `runtime/service.py`, `testcase/service.py` (`lock_for_run`), `frontend/src/features/test-suite`, `frontend/src/features/simulator-runs`.

Giao thức Backend ⇄ Bridge: [21](21-simulator-runner-bridge.md). Chế độ `SHARED` / `OWN`, hàng đợi máy mặc định, trace: [22](22-shared-runtime.md). Không có MinIO, Redis hay worker queue: Backend gửi phiên chạy thẳng qua WebSocket của Bridge, DB là nguồn sự thật.

## 1. Hai khái niệm "Test Suite"

| | Màn **Test Suite** (`/projects/{pid}/test-suite`) | Bảng `test_suites` (API `/test-suites`) |
|---|---|---|
| Là gì | Danh sách test case `APPROVED` của chế độ đang bật; chọn case rồi chạy hoặc xuất ZIP | Bộ có tên, giữ danh sách `test_case_id` có thứ tự (`test_suite_items.position`) |
| Frontend dùng | Có | **Không** (API còn, giao diện không gọi) |

Các route `/test-cases` redirect về `/test-suite`.

### API `test_suites` (prefix `/api/v1/projects/{pid}`)

| Method | Path | Quyền |
|---|---|---|
| POST / PATCH / DELETE | `/test-suites`, `/test-suites/{id}` | `suite:manage` |
| GET | `/test-suites`, `/test-suites/{id}` | `suite:read` |
| POST | `/test-suites/{id}/items` `{test_case_id}` | `suite:manage`; case phải `APPROVED` (`ensure_suite_eligible`, thêm trigger DB ở migration `0007`) ⇒ 409 |
| DELETE | `/test-suites/{id}/items/{test_case_id}` | `suite:manage` |
| PATCH | `/test-suites/{id}/items/reorder` `{test_case_ids}` | `suite:manage` |
| POST | `/test-suites/{id}/export` | `suite:read`; chỉ ghi Nhật ký và trả `state: "EXPORT_QUEUED"`, **không sinh file** |
| POST | `/test-suites/{id}/runs` | `suite:run`; tạo run **không gắn Bridge, không `target`** ⇒ không bao giờ được gửi đi (đường cũ của worker) |

Xuất `.xosc` thực tế làm ở frontend: tải `.xosc` của các case đã chọn, đóng ZIP `xosc-test-suite-<thời điểm>.zip`, tên file `<case_key>_r<revision>.xosc`.

## 2. Tạo phiên chạy

`POST /projects/{pid}/simulator-runs` (quyền `suite:run`, 202):

```json
{"connection_uid": "…", "test_case_ids": [15, 16], "ads": "simple"}
```

| | `SHARED` | `OWN` / chưa chọn |
|---|---|---|
| Bridge | Máy mặc định (`bridges.is_shared`); chưa đăng ký ⇒ 409 | `connection_uid` bắt buộc, phải thuộc Project, chưa revoke ⇒ 404 |
| ADS | Chỉ ADS có `shared: true` (hiện chỉ `simple`, mặc định khi bỏ trống) | Bắt buộc chọn |
| Số case | Tối đa `SHARED_RUN_MAX_CASES` (mặc định 10) ⇒ 422 | Schema cho tối đa 500 |
| Tần suất | Tối đa `SHARED_RUNS_PER_USER_PER_HOUR` (mặc định 5) phiên `SHARED`/user/giờ ⇒ 429 `RATE_LIMITED` | Không giới hạn |

Trình tự trong một transaction:

1. Case không thuộc chế độ hiện tại ⇒ 422 `CASE_NOT_IN_RUNTIME_MODE`.
2. Bỏ qua case chưa có `.xosc` (`NO_XOSC`).
3. `lock_for_run`: `SELECT … FOR UPDATE`, case không `APPROVED` bị bỏ qua (`NOT_APPROVED`, `NOT_FOUND`); case `APPROVED` được đặt `locked_at` nếu chưa có. Không còn case nào ⇒ 409.
4. Tạo `test_suite_runs` (`suite_id = NULL`, `target`, `ads`, `bridge_connection_id` / `bridge_id`) và một `run_jobs` mỗi case, sắp theo `map_code`.
5. Nhật ký `SIMULATOR_RUN_REQUESTED`, `TEST_CASES_LOCKED`.

Phản hồi có `skipped: [{id, reason}]`. Khóa là vĩnh viễn, kể cả khi phiên lỗi hoặc bị hủy (xem [20](20-kich-ban-khong-version.md)).

`POST /test-cases/lock` (`suite:run`) khóa case mà không tạo phiên; frontend có hàm `lockCases` nhưng không màn nào gọi.

## 3. Gửi tới Bridge

- `OWN`: sau commit, `hub.request_dispatch(bridge_id, run_id)` gửi `run.assign` (mọi case còn `QUEUED/CLAIMED/RUNNING`, `.xosc` nhúng thẳng, `timeout_s = BRIDGE_JOB_TIMEOUT_SECONDS`, mặc định 300).
- `SHARED`: `dispatch_shared()` chỉ gửi phiên **cũ nhất chưa xong** của mọi Project (FIFO toàn cục, một phiên một lúc).
- Vòng bảo trì mỗi 15 s: gửi lại phiên chưa có `run.accepted` sau 20 s; đánh `FAILED`/`TIMEOUT` job `RUNNING` quá `timeout + 60 s`; đẩy hàng đợi `SHARED`.
- Bridge kết nối lại ⇒ gửi lại mọi phiên còn job chưa xong.

Thông điệp, ack, idempotency: [21](21-simulator-runner-bridge.md).

## 4. Trạng thái

Job (`run_jobs.status`):

```text
QUEUED --run.accepted--> CLAIMED --job.started--> RUNNING --job.completed--> COMPLETED
                                                     \--job.failed / timeout--> FAILED
QUEUED/CLAIMED --hủy--> CANCELLED
```

- `run.rejected` ⇒ mọi job còn lại `FAILED`, `error_code = reason`.
- `run.completed` mà còn job chưa báo ⇒ `FAILED` `MISSING_RESULT`.
- `job.completed` có `revision` hoặc `xosc_sha256` khác case ⇒ `FAILED` `RESULT_MISMATCH`.
- Đổi chế độ chạy ⇒ `CANCELLED` `MODE_SWITCHED` ([22](22-shared-runtime.md)).
- Mỗi lần nhận phiên, `attempt += 1`.

Phiên (`test_suite_runs.status`, `refresh_suite_status`): `QUEUED` → `RUNNING` khi có job đổi trạng thái; khi mọi job kết thúc: có job `FAILED` ⇒ `FAILED`; tất cả `CANCELLED` ⇒ `CANCELLED`; còn lại `COMPLETED`.

## 5. Kết quả

Mỗi `job.completed` hợp lệ tạo một `run_results`: `verdict`, `metrics` (JSONB, thêm `map_name`), `scenario_runner_exit_code`, `duration_ms`, `revision`, `config_sha256`, `xosc_sha256`.

Verdict (`collision_verdict`):

| Verdict | Khi nào |
|---|---|
| `ERROR` | Bridge báo `ERROR` (giữ nguyên) |
| `FAIL` | `metrics.criteria` có `CollisionTest` với tổng `actual > 0` |
| `PASS` | `CollisionTest` tổng `actual = 0` |
| như Bridge báo | Không có `CollisionTest` hợp lệ |

`SimulatorRunJob` trả `verdict`, `collision`, `min_ttc_seconds`, `duration_ms`, `exit_code`, `metrics`, `error_code`, `error_message`, `has_trace`. Tóm tắt phiên: `total`, `done`, `passed`, `failed`, `errors` (job `FAILED` + verdict `ERROR`), `queue_position` (chỉ `SHARED`).

Trace `trace.v1` (Run Replay): Bridge upload sau `job.completed`, đọc qua `GET /simulator-runs/{run_id}/cases/{case_id}/trace`. Định dạng: [22](22-shared-runtime.md).

## 6. API đọc

| Method | Path | Quyền |
|---|---|---|
| GET | `/simulator-runs?limit=` (1–500, mặc định 100) | `suite:read`; chỉ phiên của chế độ đang bật |
| GET | `/simulator-runs/{id}` | `suite:read` |
| GET | `/simulator-runs/by-case/{case_id}` | `suite:read`; mọi phiên qua Bridge từng chạy case |
| GET | `/simulator-runs/ads` | `suite:read` |
| GET | `/simulator-runs/{id}/cases/{case_id}/trace` | `suite:read` |
| GET | `/run-jobs/{id}`, `/run-results`, `/run-results/{id}` | `suite:read` |

Backend phát `run.updated`, `runtime.changed`, `shared.status` trên WS `/projects/{pid}/bridges/events` (frontend: `features/startup/project-events.ts`); màn Simulator Runner còn polling khi phiên chưa xong (`usePolling` trong `run-store.ts`).

## 7. Hủy

- `POST /run-jobs/{id}/cancel` (`suite:run`): chỉ job `QUEUED`/`CLAIMED` ⇒ `CANCELLED`, ghi Nhật ký `RUN_JOB_CANCELLED`. **Không gửi `run.cancel` tới Bridge.** Giao diện hiện không có nút hủy.
- `run.cancel` chỉ được gửi khi đổi chế độ chạy ([22](22-shared-runtime.md)).
- Không có endpoint hủy cả phiên.
