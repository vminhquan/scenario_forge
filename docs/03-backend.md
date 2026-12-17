# 03 — Backend

Tài liệu này mô tả Backend (FastAPI): cấu trúc module, quy tắc phụ thuộc, danh mục API, định dạng lỗi, xác thực, RBAC, luồng duyệt test case, tài khoản khách, API key LLM của người dùng và các chức năng nghiệp vụ chính. Cơ sở dữ liệu nằm ở [04](04-co-so-du-lieu.md). Giao thức với Bridge và vòng đời phiên chạy nằm ở [07](07-bridge-va-chay-kich-ban.md).

Nguồn code: [backend/app/main.py](../backend/app/main.py), [backend/app/modules/](../backend/app/modules/), [backend/app/shared/](../backend/app/shared/), [backend/app/shared/config.py](../backend/app/shared/config.py), [backend/pyproject.toml](../backend/pyproject.toml).

## 1. Tiến trình API

[main.py](../backend/app/main.py) tạo một ứng dụng FastAPI (`title="Scenario Forge Flow B API"`). Mọi router nằm dưới `API_PREFIX` (mặc định `/api/v1`).

### 1.1 Việc chạy khi khởi động (`lifespan`)

| Thứ tự | Hàm | Việc | Lỗi |
|---|---|---|---|
| 1 | `fail_interrupted_sessions()` | Đặt mọi phiên sinh còn `GENERATING` thành `FAILED`. Phiên sinh chạy trong tiến trình API, nên khởi động lại thì phiên cũ không thể xong. | Bỏ qua (ví dụ chưa chạy migration) |
| 2 | `refresh_search_documents()` | Tạo lại `search_text` của test case `APPROVED` khi định dạng văn bản đổi. | Ghi log, bỏ qua |
| 3 | `hub.start(DATABASE_URL)` | Mở kênh PostgreSQL `LISTEN/NOTIFY` để chuyển tin WebSocket giữa các tiến trình Backend. | — |
| 4 | task `maintenance_loop()` | Mỗi 15 s (`MAINTENANCE_SECONDS` trong [runs.py](../backend/app/modules/bridge/runs.py)): gửi lại `run.assign` chưa được nhận, đánh `FAILED` job quá hạn, phát hàng đợi máy CARLA mặc định. | Ghi log, chạy lại vòng sau |
| 5 | task `embedding_loop()` | Tính embedding cho test case `APPROVED` (mục 15). | Chỉ chạy khi có provider |
| 6 | task `guest_cleanup_loop()` | Mỗi 3600 s khóa tài khoản khách hết hạn (mục 10). | Ghi log, chạy lại vòng sau |

### 1.2 Middleware và endpoint sức khỏe

- CORS: cho phép các origin trong `CORS_ORIGINS` (phân tách bằng dấu phẩy), có credentials.
- `X-Request-ID`: Backend lấy giá trị header (cắt còn 64 ký tự) hoặc sinh 32 ký tự hex. Backend trả lại header này và ghi giá trị vào `audit_logs.request_id`.
- `GET /health/live` trả `{"status": "ok"}`. `GET /health/ready` trả `{"status": "ready"}`. Hai endpoint này không có prefix `/api/v1` và không kiểm tra database.

### 1.3 Hai nhóm router

| Nhóm | Prefix | Router |
|---|---|---|
| Không theo project | `/api/v1` | `identity` (auth), `project`, `bridge` (public), `catalog` (internal cho agent), `llm` |
| Theo project | `/api/v1/projects/{project_id}` | `testcase`, `decisions`, `search`, `testsuite`, `suite_runs`, `execution`, `storage`, `audit`, `dashboard`, `catalog`, `generation`, `odd`, `report`, `builder`, `bridge`, `simulator_runs`, `runtime` |

Router theo project dùng dependency `project_path_param`: `project_id` PHẢI là số nguyên ≥ 1.

## 2. Cấu trúc module

```text
backend/app/
├── main.py                     # tạo app, lifespan, middleware, mount router
├── shared/
│   ├── config.py               # Settings (biến môi trường)
│   ├── domain/                 # errors.py, policies.py (RBAC, quy tắc duyệt), text.py (normalize)
│   ├── application/            # rỗng
│   └── infrastructure/         # models.py (ORM), db.py, security.py, audit.py, mailer.py, http.py
├── modules/<tên>/              # router.py, schemas.py, service.py (khi cần)
├── seed.py, seed_test_suite.py, register_shared_bridge.py, purge_behaviour.py   # script quản trị
```

| Module | Trách nhiệm |
|---|---|
| `identity` | Đăng ký, đăng nhập, mã email, Google, token, tài khoản khách, dependency xác thực (`current_user`, `current_principal`, `require`) |
| `project` | Tạo, sửa, xóa mềm project; quản lý thành viên, vai trò, trách nhiệm |
| `llm` | API key OpenAI và model của người dùng; chọn nguồn key khi sinh |
| `builder` | Phiên sinh: nhận mô tả, gọi agent ở nền, lưu từng test case |
| `generation` | Gọi agent sinh một kịch bản; lưu `ScenarioGeneration`; chuyển kết quả thành test case |
| `testcase` | CRUD test case, XOSC, duyệt, bỏ, khôi phục, khóa, tài liệu tìm kiếm |
| `testsuite` | Test suite, item, phiên chạy theo suite (luồng cũ), export |
| `execution` | Đọc job, kết quả; hủy job |
| `bridge` | Ghép nối Bridge, WebSocket, đồng bộ dữ liệu CARLA, phiên chạy trên Bridge (`/simulator-runs`), trace |
| `runtime` | Chế độ chạy của project: `SHARED` (máy CARLA mặc định) hoặc `OWN` (CARLA của người dùng) |
| `catalog` | Snapshot dữ liệu CARLA; import; endpoint nội bộ cho agent |
| `odd` | Khai báo ODD của project; so khớp với dữ liệu CARLA; lập kế hoạch pairwise |
| `search` | Embedding, xếp hạng ngữ nghĩa, `/rag-search` |
| `report` | Báo cáo sinh kịch bản (tỷ lệ hợp lệ, chi phí LLM, độ phủ ODD) |
| `dashboard` | Số liệu tóm tắt công việc |
| `audit` | Đọc audit log |
| `storage` | Tải artifact |
| `review` | Thư mục rỗng (không có file `.py`) |

## 3. Quy tắc phụ thuộc

Không có công cụ nào kiểm tra quy tắc phụ thuộc (ruff chỉ bật nhóm `F` trong [pyproject.toml](../backend/pyproject.toml)). Bảng sau mô tả quy tắc đang được tuân theo, đọc từ lệnh `import`.

| Lớp | Được import | Không import |
|---|---|---|
| `shared/domain` | `shared/domain`, enum trong `shared/infrastructure/models.py` | FastAPI, `app.modules` |
| `shared/infrastructure` | `shared/config`, `shared/domain` | `app.modules` |
| `modules/*/service.py` | `shared/*`, service/schemas của module khác | — |
| `modules/*/router.py` | service, schemas, `identity.dependencies`, `shared/*` | — |

Phụ thuộc chéo giữa module (đọc từ import, không tính `identity`):

| Module | Import từ module |
|---|---|
| `builder` | `bridge`, `generation`, `llm`, `testcase` |
| `generation` | `bridge`, `catalog`, `llm`, `report`, `testcase` |
| `testcase` | `catalog`, `generation`, `runtime`, `search` |
| `bridge` | `catalog`, `execution`, `runtime`, `testcase` |
| `catalog` | `generation`, `runtime` |
| `runtime` | `bridge` |
| `odd` | `catalog`, `generation` |
| `search` | `runtime`, `testcase` |
| `report` | `generation`, `odd` |
| `testsuite` | `testcase` |

- `builder/service.py` import hàm từ `generation/router.py` (`get_generation`, `log_call`, `require_car_ego`, `save_generation_as_case`, `snapshot_for_map`).
- `runtime` và `bridge` import lẫn nhau. Một số import đặt trong thân hàm để tránh vòng import (ví dụ `dispatch_shared` trong [runtime/service.py](../backend/app/modules/runtime/service.py)).
- Mọi ghi dữ liệu dùng `AsyncSession` (SQLAlchemy async, driver `asyncpg`). Router hoặc hàm gọi `commit`; service thường chỉ `flush`.

## 4. Định dạng lỗi

[main.py](../backend/app/main.py) chuyển mọi `DomainError` thành JSON:

```json
{"error": {"code": "NOT_FOUND", "message": "Test case not found", "details": {}, "request_id": "…"}}
```

`IntegrityError` của SQLAlchemy (vi phạm ràng buộc unique khi hai request ghi cùng lúc) trả HTTP 409, `code = "CONFLICT"`.

Lỗi kiểm tra body/query của FastAPI (`RequestValidationError`) không đi qua handler trên. FastAPI trả HTTP 422 với dạng mặc định `{"detail": [...]}`.

### 4.1 Lớp lỗi trong [errors.py](../backend/app/shared/domain/errors.py)

| Lớp | `code` | HTTP |
|---|---|---|
| `DomainError` | `DOMAIN_ERROR` | 400 |
| `NotFound` | `NOT_FOUND` | 404 |
| `Unauthorized` | `UNAUTHORIZED` | 401 |
| `Forbidden` | `FORBIDDEN` | 403 |
| `Conflict` | `CONFLICT` | 409 |
| `ValidationFailed` | `VALIDATION_ERROR` | 422 |
| `TooManyRequests` | `TOO_MANY_REQUESTS` | 429 |
| `MailUnavailable` | `MAIL_UNAVAILABLE` | 503 |
| `StorageUnavailable` | `STORAGE_UNAVAILABLE` | 503 |
| `AgentUnavailable` | `AGENT_UNAVAILABLE` | 503 |
| `GenerationRejected` | `GENERATION_REJECTED` hoặc mã lỗi agent trả về | 422 |
| `CatalogUnavailable` | `CATALOG_NOT_SYNCED` hoặc `CATALOG_NOT_INSTALLED` | 409 |

### 4.2 Lớp lỗi riêng của module

| Lớp | Vị trí | `code` | HTTP |
|---|---|---|---|
| `LlmKeyRequired` | [llm/service.py](../backend/app/modules/llm/service.py) | `LLM_KEY_REQUIRED` | 409 |
| `LlmKeyInvalid` | llm/service.py | `LLM_KEY_INVALID` | 422 |
| `LlmModelUnavailable` | llm/service.py | `LLM_MODEL_UNAVAILABLE` | 422 |
| `LlmUnavailable` | llm/service.py | `LLM_UNAVAILABLE` | 503 |
| `RateLimited` | llm/service.py, bridge/runs_router.py | `RATE_LIMITED` | 429 |
| `TooManyAttempts` | [bridge/service.py](../backend/app/modules/bridge/service.py) | `TOO_MANY_ATTEMPTS` | 429 |
| `SharedBridgeCannotPair` | bridge/service.py | `SHARED_BRIDGE_CANNOT_PAIR` | 409 |
| `ResultNotReady` | [bridge/router.py](../backend/app/modules/bridge/router.py) | `RESULT_NOT_READY` | 409 |
| `CaseNotInMode` | [bridge/runs_router.py](../backend/app/modules/bridge/runs_router.py) | `CASE_NOT_IN_RUNTIME_MODE` | 422 |

### 4.3 Mã phụ trong `details`

| Khóa | Giá trị | Nghĩa |
|---|---|---|
| `details.code` | `NOT_PENDING` | Test case không ở `PENDING` |
| `details.code` | `TEST_CASE_LOCKED` | Test case đã vào phiên chạy, không sửa được |
| `details.code` | `REVISION_CONFLICT` | `expected_revision` khác `revision` hiện tại; kèm `current_revision` |
| `details.reason` | `GUEST` | Tài khoản khách gọi chức năng bị cấm |
| `details.reason` | `GUEST_QUOTA` | Tài khoản khách hết lượt sinh bằng key hệ thống |
| `details.retry_after_seconds` | số giây | Phải đợi trước khi gửi lại mã email |

## 5. Danh mục API

Cột "Quyền":

- `công khai`: không cần token.
- `đăng nhập`: cần access token hợp lệ (`Authorization: Bearer`), tài khoản `ACTIVE` hoặc `GUEST`.
- `thành viên`: đăng nhập và là thành viên project `ACTIVE`, chưa xóa.
- Chuỗi dạng `testcase:read`: quyền RBAC (mục 8). Mọi thành viên có sẵn `testcase:read`, `suite:read`, `suite:run`, `member:read`.
- `không khách`: tài khoản khách nhận 403 `details.reason = "GUEST"`.

### 5.1 Không theo project (prefix `/api/v1`)

| Method | Path | Quyền | Mô tả |
|---|---|---|---|
| GET | `/auth/providers` | công khai | `google_client_id`, `guest_enabled` cho trang đăng nhập |
| POST | `/auth/guest` | công khai | Tạo tài khoản khách và project sandbox; trả session (201) |
| POST | `/auth/register` | công khai | Bước 1 đăng ký: gửi mã email (202) |
| POST | `/auth/register/verify` | công khai | Bước 2: xác nhận mã, kích hoạt tài khoản, trả session (201) |
| POST | `/auth/password/forgot` | công khai | Gửi mã đặt lại mật khẩu (202) |
| POST | `/auth/password/reset` | công khai | Đặt mật khẩu mới bằng mã (204) |
| POST | `/auth/google` | công khai | Đăng nhập bằng Google ID token |
| POST | `/auth/login` | công khai | Đăng nhập email + mật khẩu |
| POST | `/auth/select-project` | đăng nhập | Cấp session mới gắn project; thu hồi refresh token cũ nếu gửi kèm |
| POST | `/auth/refresh` | refresh token | Đổi refresh token lấy session mới |
| POST | `/auth/logout` | refresh token | Thu hồi refresh token (204) |
| GET | `/auth/me` | đăng nhập | User, danh sách project, project đang chọn |
| PATCH | `/auth/me` | đăng nhập | Đổi tên hiển thị |
| POST | `/auth/me/password` | đăng nhập, không khách | Đổi mật khẩu (204) |
| POST | `/auth/revoke-all` | đăng nhập | Thu hồi mọi refresh token của user (204) |
| GET | `/me/llm` | đăng nhập | Cấu hình LLM của user |
| PUT | `/me/llm` | đăng nhập | Lưu API key và model sau khi kiểm tra với OpenAI |
| DELETE | `/me/llm` | đăng nhập | Xóa API key đã lưu |
| GET | `/me/llm/models` | đăng nhập | Model chat mà key đã lưu dùng được |
| POST | `/projects` | đăng nhập, không khách | Tạo project; người tạo là `ADMIN` với đủ trách nhiệm |
| GET | `/projects` | đăng nhập | Project của user (chưa xóa) |
| GET | `/projects/{project_id}` | thành viên | Đọc project |
| PATCH | `/projects/{project_id}` | `project:update` | Sửa tên, mô tả |
| DELETE | `/projects/{project_id}` | `project:delete`, không khách | Xóa mềm (`deleted_at`) (204) |
| POST | `/projects/{project_id}/leave` | thành viên, không phải người tạo | Rời project (204) |
| GET | `/projects/{project_id}/users` | `member:read` | Danh sách thành viên |
| POST | `/projects/{project_id}/users` | `member:manage`, không khách | Thêm thành viên theo email (tạo user `PENDING_REGISTRATION` nếu chưa có) |
| PATCH | `/projects/{project_id}/users/{user_id}/role` | `member:manage` | Đổi vai trò |
| PUT | `/projects/{project_id}/users/{user_id}/responsibilities` | `member:manage` | Đặt lại trách nhiệm |
| DELETE | `/projects/{project_id}/users/{user_id}` | `member:manage` | Xóa thành viên (204) |
| POST | `/bridge/pair` | mã ghép nối | Bridge đổi mã 6 số lấy device token và kết nối |
| DELETE | `/bridge/connections/{connection_uid}` | device token | Bridge rời một project (204) |
| POST | `/bridge/catalog` | device token | Bridge gửi catalog một map (gzip tùy chọn) |
| POST | `/bridge/runs/{run_id}/cases/{test_case_id}/trace` | device token | Bridge gửi `trace.json` của một job |
| GET | `/internal/agent/catalog/snapshots/{snapshot_id}/summary` | `X-API-Key` | Agent đọc tóm tắt catalog |
| GET | `/internal/agent/catalog/snapshots/{snapshot_id}/cut-in-sites` | `X-API-Key` | Agent tìm vị trí trên map |
| GET | `/internal/agent/catalog/snapshots/{snapshot_id}/cut-in-sites/{site_id}/{section}` | `X-API-Key` | Agent đọc một phần dữ liệu của vị trí |
| GET | `/internal/agent/catalog/snapshots/{snapshot_id}/vehicles` | `X-API-Key` | Agent đọc danh sách xe |
| GET | `/internal/agent/catalog/snapshots/{snapshot_id}/weather-presets` | `X-API-Key` | Agent đọc preset thời tiết |
| POST | `/internal/agent/scenario-generations` | `X-API-Key` | Agent lưu kịch bản đã kiểm tra thành `ScenarioGeneration` (201) |

Router `/internal/agent` có `include_in_schema=False`: không hiện trong OpenAPI.

### 5.2 Theo project (prefix `/api/v1/projects/{project_id}`)

| Method | Path | Quyền | Mô tả |
|---|---|---|---|
| POST | `/builder-sessions` | `testcase:create` | Tạo phiên sinh, chạy agent ở nền (202) |
| GET | `/builder-sessions` | `testcase:read` | Danh sách phiên sinh; lọc `q`, `status`, `created_by`, `map_code`, `created_from`, `created_to` |
| GET | `/builder-sessions/facets` | `testcase:read` | Giá trị cho bộ lọc (người tạo, map) |
| GET | `/builder-sessions/{builder_id}` | `testcase:read` | Chi tiết phiên sinh, lỗi, test case |
| POST | `/scenario-generations/refine` | `testcase:create` | Luôn trả 422 `UNSUPPORTED_FORM` với client hiện tại (mục 13) |
| POST | `/scenario-generations` | `testcase:create` | Sinh một kịch bản (201) |
| GET | `/scenario-generations/{generation_id}` | `testcase:read` | Đọc một lần sinh |
| POST | `/test-cases` | `testcase:create` | Tạo test case viết tay (`PENDING`) |
| GET | `/test-cases` | `testcase:read` | Danh sách, lọc, phân trang; `q` + `semantic=true` xếp hạng ngữ nghĩa |
| GET | `/test-cases/facets` | `testcase:read` | Giá trị cho bộ lọc |
| POST | `/test-cases/search` | `testcase:read` | Tìm theo từ khóa và bộ lọc (trong bộ nhớ) |
| POST | `/test-cases/batch/decision` | `review:decide` | Duyệt/từ chối tối đa 200 test case; mỗi test case một transaction |
| POST | `/test-cases/batch/discard` | `testcase:discard` | Bỏ tối đa 200 test case |
| POST | `/test-cases/lock` | `suite:run` | Khóa test case `APPROVED` (tối đa 500) |
| GET | `/test-cases/{case_id}` | `testcase:read` | Đọc test case, kèm `can` (hành động được phép) |
| PATCH | `/test-cases/{case_id}` | `testcase:edit` | Sửa tại chỗ; test case về `PENDING` |
| POST | `/test-cases/{case_id}/xosc` | `testcase:edit` | Thay file `.xosc` (≤ `MAX_XOSC_SIZE_BYTES`) |
| GET | `/test-cases/{case_id}/xosc` | `testcase:read` | Tải file `.xosc` |
| GET | `/test-cases/{case_id}/validation-trace` | `testcase:read` | Trace của lần kiểm tra trên CARLA khi sinh (404 nếu không có) |
| POST | `/test-cases/{case_id}/decision` | `review:decide` (+ `review:decide_own` với test case của mình) | Duyệt hoặc từ chối |
| POST | `/test-cases/{case_id}/decision/undo` | `review:decide` | Hoàn tác quyết định gần nhất của chính mình |
| POST | `/test-cases/{case_id}/discard` | `testcase:discard`, người tạo | Bỏ test case `PENDING` |
| POST | `/test-cases/{case_id}/restore` | `testcase:discard`, người tạo | Khôi phục test case `DISCARDED` |
| GET | `/test-cases/{case_id}/decisions` | `testcase:read` | Lịch sử quyết định của test case |
| GET | `/test-case-decisions` | `testcase:read` | Lịch sử quyết định của project (`limit` ≤ 500) |
| POST | `/rag-search` | `testcase:read` | Tìm bằng câu mô tả; suy bộ lọc từ từ khóa (mục 15) |
| POST | `/test-suites` | `suite:manage` | Tạo test suite |
| GET | `/test-suites` | `suite:read` | Danh sách test suite |
| GET | `/test-suites/{suite_id}` | `suite:read` | Đọc test suite |
| PATCH | `/test-suites/{suite_id}` | `suite:manage` | Sửa test suite |
| DELETE | `/test-suites/{suite_id}` | `suite:manage` | Xóa; 409 nếu đã có phiên chạy |
| POST | `/test-suites/{suite_id}/items` | `suite:manage` | Thêm test case `APPROVED` |
| DELETE | `/test-suites/{suite_id}/items/{test_case_id}` | `suite:manage` | Bỏ item |
| PATCH | `/test-suites/{suite_id}/items/reorder` | `suite:manage` | Sắp xếp lại (phải gửi đủ mọi item) |
| POST | `/test-suites/{suite_id}/runs` | `suite:run` | Tạo phiên chạy không gắn Bridge (luồng cũ, xem mục 14) (202) |
| GET | `/test-suites/{suite_id}/runs` | `suite:read` | Phiên chạy của suite |
| POST | `/test-suites/{suite_id}/export` | `suite:read` | Ghi audit, trả `state = "EXPORT_QUEUED"`; không tạo file |
| GET | `/suite-runs/{suite_run_id}` | `suite:read` | Đọc phiên chạy |
| GET | `/suite-runs/{suite_run_id}/jobs` | `suite:read` | Job của phiên chạy |
| GET | `/run-jobs/{job_id}` | `suite:read` | Đọc job |
| POST | `/run-jobs/{job_id}/cancel` | `suite:run` | Hủy job `QUEUED` hoặc `CLAIMED` |
| GET | `/run-results` | `suite:read` | Danh sách kết quả, lọc `verdict` |
| GET | `/run-results/{result_id}` | `suite:read` | Đọc kết quả |
| GET | `/simulator-runs/ads` | `suite:read` | Danh sách ADS (`ADS_OPTIONS`) |
| POST | `/simulator-runs` | `suite:run` | Tạo phiên chạy trên Bridge (202) |
| GET | `/simulator-runs` | `suite:read` | Phiên chạy của chế độ chạy hiện tại (`limit` ≤ 500) |
| GET | `/simulator-runs/by-case/{case_id}` | `suite:read` | Lịch sử chạy của một test case |
| GET | `/simulator-runs/{run_id}` | `suite:read` | Chi tiết phiên chạy, job, phán quyết |
| GET | `/simulator-runs/{run_id}/cases/{test_case_id}/trace` | `suite:read` | `trace.json` cho Run Replay |
| POST | `/bridges/pair-codes` | thành viên, không khách | Sinh mã ghép nối 6 số (201) |
| DELETE | `/bridges/pair-codes/{code_id}` | thành viên | Hủy mã ghép nối (204) |
| GET | `/bridges` | thành viên | Kết nối Bridge đang hoạt động |
| GET | `/bridges/test-case-impact` | thành viên | Số test case theo map và map có trên máy CARLA hiện tại |
| DELETE | `/bridges/{connection_uid}` | thành viên | Gỡ kết nối Bridge (204) |
| POST | `/bridges/{connection_uid}/sync` | thành viên | Yêu cầu Bridge đồng bộ dữ liệu CARLA (202) |
| GET | `/runtime` | `testcase:read` | Chế độ chạy và trạng thái máy CARLA mặc định |
| GET | `/runtime/switch-preview` | `testcase:read` | Số phiên chạy, job bị hủy nếu đổi chế độ |
| PUT | `/runtime` | `suite:run` (`OWN`: không khách) | Đổi chế độ chạy |
| GET | `/carla-catalog/snapshots` | `testcase:read` | Snapshot của chế độ chạy hiện tại |
| GET | `/carla-catalog/metadata-options` | `testcase:read` | Lựa chọn map, xe, tác nhân, môi trường |
| GET | `/carla-catalog/snapshots/{snapshot_id}` | `testcase:read` | Đọc snapshot |
| GET | `/carla-catalog/snapshots/{snapshot_id}/lanes` | `testcase:read` | Đường tâm làn để vẽ Run Replay |
| POST | `/carla-catalog/snapshots/import` | `catalog:import` | Import catalog JSON (201) |
| POST | `/carla-catalog/snapshots/upload` | `catalog:import` | Upload file zip/json (≤ `MAX_CATALOG_UPLOAD_BYTES`) (201) |
| GET | `/odd-profile` | `testcase:read` | Khai báo ODD, năng lực map, khoảng trống |
| POST | `/odd-profile/check` | `testcase:read` | Kiểm tra khai báo chưa lưu |
| PUT | `/odd-profile` | `odd:manage` | Lưu khai báo ODD |
| POST | `/odd-profile/plan` | `testcase:create` | Chia `count` case theo pairwise; không lưu |
| GET | `/reports/generation` | `testcase:read` | Báo cáo sinh kịch bản trong `days` ngày (1–365) |
| GET | `/dashboard/summary` | `testcase:read` | Số test case chờ duyệt, bị từ chối, chưa vào suite |
| GET | `/audit-logs` | `audit:read` | Audit log của project |
| GET | `/artifacts/{artifact_id}/download` | `testcase:read` | Tải artifact |

INFERENCE: Router `/bridges` dùng `require("testcase:read")`. Vì mọi thành viên có `testcase:read`, mọi thành viên ghép nối, gỡ và đồng bộ được Bridge. Comment trong [bridge/router.py](../backend/app/modules/bridge/router.py) xác nhận ý định này.

## 6. WebSocket

| Path | Bên kết nối | Xác thực | Mục đích |
|---|---|---|---|
| `/api/v1/bridge/ws` | Bridge | Header `Authorization: Bearer <device token>`; sai thì đóng mã 1008 | Kênh lâu dài: `bridge.welcome`, `bridge.heartbeat`, `catalog.sync.*`, `run.*`, `job.*` |
| `/api/v1/projects/{project_id}/bridges/events` | Frontend | Query `?token=<access token>`; cùng kiểm tra như `current_principal`; sai thì đóng mã 1008 | Frontend nhận sự kiện của project; gửi `"ping"` nhận `"pong"` |

Sự kiện Backend gửi tới trang project (`hub.publish_project`):

| `type` | Khi nào |
|---|---|
| `ready` | Socket vừa mở |
| `bridge.paired`, `bridge.unpaired` | Ghép nối hoặc gỡ Bridge |
| `bridge.online`, `bridge.offline`, `bridge.status` | Bridge kết nối, mất kết nối, đổi trạng thái CARLA |
| `catalog.sync.progress`, `catalog.sync.done`, `catalog.synced` | Tiến độ đồng bộ dữ liệu CARLA |
| `run.updated` | Phiên chạy hoặc job đổi trạng thái; trace đã lưu |
| `runtime.changed` | Project đổi chế độ chạy |
| `shared.status` | Máy CARLA mặc định đổi trạng thái hoặc hàng đợi đổi (gửi cho project `SHARED`) |

Phiên sinh không gửi sự kiện WebSocket. Frontend đọc tiến độ bằng `GET /builder-sessions/{builder_id}`.

Nhiều tiến trình Backend dùng chung kênh `scenario_forge_hub` (PostgreSQL `NOTIFY`). Tin ≥ 7900 byte (`MAX_NOTIFY_BYTES` trong [hub.py](../backend/app/modules/bridge/hub.py)) chỉ tới socket trong tiến trình hiện tại. Chi tiết giao thức Bridge: [07](07-bridge-va-chay-kich-ban.md).

## 7. Xác thực

Nguồn: [identity/router.py](../backend/app/modules/identity/router.py), [identity/dependencies.py](../backend/app/modules/identity/dependencies.py), [email_codes.py](../backend/app/modules/identity/email_codes.py), [google.py](../backend/app/modules/identity/google.py), [security.py](../backend/app/shared/infrastructure/security.py).

### 7.1 Token

| Token | Dạng | Thời hạn | Lưu ở Backend |
|---|---|---|---|
| Access token | JWT HS256, ký bằng `JWT_SECRET`; claim `sub`, `project_id`, `role`, `iat`, `exp` | `JWT_ACCESS_TTL_MINUTES` (mặc định 15 phút) | Không lưu |
| Refresh token | `secrets.token_urlsafe(48)` | `JWT_REFRESH_TTL_DAYS` (mặc định 7 ngày) | SHA-256 trong `auth_sessions.refresh_token_hash` |
| Device token (Bridge) | `secrets.token_urlsafe(32)` | Đến khi thu hồi | SHA-256 trong `bridges.token_hash` |
| Agent key | Chuỗi trong `AGENT_API_KEY` | — | Biến môi trường |

Session trả về (`TokenResponse`): `access_token`, `token_type = "bearer"`, `refresh_token`, `user`, `projects` (kèm `role`, `responsibilities`, `is_owner`, `permissions`), `active_project`.

Quy tắc refresh:

1. Backend tìm `auth_sessions` theo hash. Không có, đã thu hồi hoặc hết hạn: 401.
2. Backend thu hồi session cũ và cấp session mới (rotation).
3. Project của session cũ không còn truy cập được: Backend cấp session gắn project `ACTIVE` đầu tiên, không báo lỗi.

### 7.2 Mật khẩu và mã email

| Mục | Giá trị | Vị trí |
|---|---|---|
| Thuật toán băm mật khẩu | Argon2 (`argon2.PasswordHasher` mặc định) | security.py |
| Độ dài mật khẩu | 12–256 ký tự | [identity/schemas.py](../backend/app/modules/identity/schemas.py) |
| Mã email | 6 chữ số | email_codes.py |
| Hiệu lực mã | 10 phút (`CODE_TTL`) | email_codes.py |
| Gửi lại sau | 60 s (`RESEND_AFTER`); sớm hơn thì 429 | email_codes.py |
| Số lần nhập sai tối đa | 5 (`MAX_ATTEMPTS`) | email_codes.py |
| Lưu mã | HMAC-SHA256, khóa `JWT_SECRET`, chuỗi `email:purpose:code` | email_codes.py |
| Gửi email | Resend API. Không có `RESEND_API_KEY`: `APP_ENV` `development`/`test` ghi email vào log; môi trường khác trả 503 `MAIL_UNAVAILABLE` | [mailer.py](../backend/app/shared/infrastructure/mailer.py) |

Mã mới thay mã cũ cùng email và mục đích (`REGISTER`, `RESET_PASSWORD`).

### 7.3 Luồng đăng ký bằng email

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant BE as Backend
    participant DB as PostgreSQL
    participant RS as Resend
    FE->>BE: POST /auth/register {email, password, display_name}
    BE->>DB: email_codes (payload: password_hash, display_name)
    BE->>RS: gửi mã 6 số
    BE-->>FE: 202 {expires_in_seconds: 600, resend_after_seconds: 60}
    FE->>BE: POST /auth/register/verify {email, code} (+ access token khách nếu có)
    BE->>DB: tiêu thụ mã; tạo/kích hoạt user (ACTIVE) hoặc nhận lại user khách
    BE-->>FE: 201 TokenResponse
```

- Email đã thuộc user có trạng thái khác `PENDING_REGISTRATION`: `POST /auth/register` trả 409.
- Đăng ký không đổi tài khoản trước khi mã được xác nhận.
- `POST /auth/password/forgot` luôn trả cùng một phản hồi, kể cả khi email không có tài khoản `ACTIVE` hoặc vừa gửi mã.
- `POST /auth/password/reset` thu hồi mọi refresh token của user.
- `POST /auth/me/password` thu hồi mọi refresh token, trừ token gửi kèm trong body. Tài khoản chưa có mật khẩu (Google) không cần mật khẩu hiện tại.

### 7.4 Đăng nhập Google

1. Frontend gửi Google ID token tới `POST /auth/google`.
2. Backend kiểm tra chữ ký RS256 bằng khóa của Google, `aud = GOOGLE_CLIENT_ID`, issuer của Google, và `email_verified = true`.
3. Email chưa có user: Backend nhận lại user khách (nếu gửi kèm access token khách) hoặc tạo user `ACTIVE`.
4. Email có user `PENDING_REGISTRATION` (được mời): Backend kích hoạt user.
5. Email có user `SUSPENDED`: 401.

`GOOGLE_CLIENT_ID` rỗng: `POST /auth/google` trả 422.

### 7.5 Project trong request

- `current_principal` lấy `project_id` từ path. Route không có `project_id` trên path dùng claim `project_id` trong token.
- Mỗi request đọc lại `project_users` từ database. Đổi vai trò hoặc trách nhiệm có hiệu lực ngay, không chờ token hết hạn.
- Project PHẢI có `status = ACTIVE` và `deleted_at IS NULL`; user PHẢI là thành viên. Nếu không: 403.
- Đăng nhập và chọn project không ghi audit log.

## 8. RBAC

Nguồn: [policies.py](../backend/app/shared/domain/policies.py).

Mỗi thành viên có một vai trò và 0–3 trách nhiệm trong từng project.

| Trục | Giá trị |
|---|---|
| Vai trò (`RoleCode`) | `ADMIN`, `MEMBER` |
| Trách nhiệm (`ResponsibilityCode`) | `TESTCASE_CREATE`, `TESTCASE_REVIEW`, `TESTCASE_SELF_REVIEW` |
| Chủ project | Người tạo project (`projects.created_by`); vai trò luôn `ADMIN` |

`permissions_of()` = quyền cơ bản ∪ quyền vai trò ∪ quyền chủ project ∪ quyền của từng trách nhiệm.

### 8.1 Ma trận quyền

| Quyền | Mọi thành viên | `ADMIN` | Chủ project | `TESTCASE_CREATE` | `TESTCASE_REVIEW` | `TESTCASE_SELF_REVIEW` |
|---|---|---|---|---|---|---|
| `testcase:read` | ✓ | | | | | |
| `suite:read` | ✓ | | | | | |
| `suite:run` | ✓ | | | | | |
| `member:read` | ✓ | | | | | |
| `member:manage` | | ✓ | | | | |
| `project:update` | | ✓ | | | | |
| `audit:read` | | ✓ | | | | |
| `catalog:import` | | ✓ | | ✓ | | |
| `odd:manage` | | ✓ | | ✓ | | |
| `project:delete` | | | ✓ | | | |
| `testcase:create` | | | | ✓ | | |
| `testcase:edit` | | | | ✓ | ✓ | |
| `testcase:discard` | | | | ✓ | | |
| `suite:manage` | | | | ✓ | | |
| `review:decide` | | | | | ✓ | |
| `review:decide_own` | | | | | | ✓ |

`ADMIN` không tự có trách nhiệm nào. Người tạo project nhận đủ 3 trách nhiệm (`OWNER_DEFAULT_RESPONSIBILITIES`); `ADMIN` khác CÓ THỂ thu hẹp sau.

### 8.2 Quy tắc quản lý thành viên

| Quy tắc | Hàm | Kết quả khi vi phạm |
|---|---|---|
| `TESTCASE_SELF_REVIEW` PHẢI đi kèm `TESTCASE_REVIEW` | `validate_responsibilities` | 422 |
| KHÔNG ĐƯỢC đổi vai trò của người tạo project | `ensure_can_change_role` | 403 |
| KHÔNG ĐƯỢC xóa chính mình hoặc người tạo project | `ensure_can_remove_member` | 403 |
| Người tạo project KHÔNG ĐƯỢC rời project | `ensure_can_leave` | 403 |
| `ADMIN` CÓ THỂ tự hạ vai trò của mình | `ensure_can_change_role` | — |

## 9. Luồng duyệt test case

Nguồn: [testcase/service.py](../backend/app/modules/testcase/service.py), [policies.py](../backend/app/shared/domain/policies.py). Test case không có version: mọi lần sửa ghi đè tại chỗ và tăng `revision`.

```mermaid
stateDiagram-v2
    [*] --> PENDING: tạo (viết tay hoặc phiên sinh)
    PENDING --> APPROVED: duyệt
    PENDING --> REJECTED: từ chối
    PENDING --> DISCARDED: người tạo bỏ
    DISCARDED --> PENDING: người tạo khôi phục
    APPROVED --> PENDING: sửa / thay XOSC / hoàn tác
    REJECTED --> PENDING: sửa / thay XOSC / hoàn tác
    APPROVED --> APPROVED: vào phiên chạy (locked_at)
```

| Hành động | Điều kiện | Kết quả |
|---|---|---|
| Sửa (`PATCH`), thay XOSC | `testcase:edit`; `locked_at IS NULL`; trạng thái khác `DISCARDED`; `expected_revision` (nếu gửi) bằng `revision` | Ghi đè; `revision + 1`; trạng thái `PENDING`; xóa `decided_by`, `decided_at`; tính lại `config_sha256`. Sửa không đổi giá trị nào thì không tăng `revision`. |
| Duyệt / từ chối | Trạng thái `PENDING`; `review:decide`; với test case của mình thêm `review:decide_own`; `expected_revision` (nếu gửi) bằng `revision` | Trạng thái `APPROVED`/`REJECTED`; thêm một dòng `test_case_decisions` |
| Hoàn tác | Quyết định chưa hoàn tác gần nhất là của người gọi; trạng thái và `revision` chưa đổi từ lúc quyết định; chưa khóa | Trạng thái `PENDING`; đặt `undone_at` |
| Bỏ | `testcase:discard`; người gọi là người tạo; trạng thái `PENDING`; chưa khóa | Trạng thái `DISCARDED` |
| Khôi phục | `testcase:discard`; người gọi là người tạo; trạng thái `DISCARDED`; chưa khóa | Trạng thái `PENDING` |
| Khóa | Trạng thái `APPROVED` | Đặt `locked_at` một lần; sau đó không sửa, bỏ, hoàn tác được |

- "Test case của mình" (`is_own_case`): người gọi là `created_by` hoặc `last_edited_by`. Quy tắc này chặn việc sửa rồi tự duyệt.
- `config_sha256`: SHA-256 của các trường sửa được, `xosc_sha256` và tag. Quyết định và kết quả chạy lưu `revision` và `config_sha256` mà chúng đã thấy.
- Response test case có trường `can`: danh sách `edit`, `discard`, `restore`, `decide` mà người gọi dùng được ngay (`actions_for`).
- Chỉ test case `APPROVED` vào được test suite (`ensure_suite_eligible` và trigger `trg_suite_item_approved`, xem [04](04-co-so-du-lieu.md)).

## 10. Tài khoản khách

Nguồn: [identity/guest.py](../backend/app/modules/identity/guest.py).

| Mục | Giá trị |
|---|---|
| Tạo | `POST /auth/guest`; `GUEST_ENABLED=false` thì 403 |
| User | `account_status = GUEST`, email `guest-<12 hex>@guest.example.com`, `display_name = "Khách"`, không mật khẩu |
| Project sandbox | `code = GUEST-<HEX>`, `name = "Sandbox dùng thử"`, `runtime_mode = SHARED`; khách là chủ project, `ADMIN`, đủ 3 trách nhiệm |
| Giới hạn tạo | `GUEST_CREATIONS_PER_IP_PER_HOUR` (mặc định 3) mỗi IP mỗi giờ; đếm trong bộ nhớ từng tiến trình; tắt khi `APP_ENV` là `development`/`test` hoặc giá trị là 0 |
| Lượt sinh bằng key hệ thống | `GUEST_LLM_QUOTA` (mặc định 5) dòng `agent_calls` có `llm_source = 'system'`; hết lượt thì 409 `LLM_KEY_REQUIRED`, `details.reason = "GUEST_QUOTA"` |
| Bị cấm (403, `reason = GUEST`) | Tạo project, xóa project, thêm thành viên, đổi mật khẩu, tạo mã ghép nối Bridge, chuyển sang `OWN` |

Dọn dữ liệu (`expire_guests`, mỗi 3600 s):

1. Backend lấy thời điểm `auth_sessions.created_at` mới nhất của khách (không có thì dùng `users.created_at`).
2. Thời điểm đó cũ hơn `GUEST_RETENTION_DAYS` (mặc định 7 ngày): Backend đặt user `SUSPENDED`.
3. Backend xóa mềm project do khách tạo (`deleted_at`, `deleted_by`).
4. Backend thu hồi mọi refresh token của khách và ghi audit `GUEST_EXPIRED`.

Khách đăng ký (giữ dữ liệu): Frontend gửi access token khách kèm `POST /auth/register/verify` hoặc `POST /auth/google`. Nếu email mới chưa có user, Backend đổi email của chính dòng user khách, đặt `ACTIVE`, giữ project sandbox, thu hồi các session khác và ghi `GUEST_CLAIMED`. Nếu email đã có user, Backend không gộp dữ liệu khách.

INFERENCE: Lượt sinh đếm mọi dòng `agent_calls` dùng key hệ thống, gồm dòng `PLAN` và mỗi case (`GENERATE`, kể cả `REJECTED`). Backend chỉ kiểm tra lượt còn lại khi tạo phiên sinh và khi phiên bắt đầu chạy, không kiểm tra theo từng case.

## 11. API key LLM của người dùng

Nguồn: [llm/service.py](../backend/app/modules/llm/service.py), [llm/router.py](../backend/app/modules/llm/router.py).

### 11.1 Chế độ hệ thống

`Settings.system_llm_on`:

- `SYSTEM_LLM_ENABLED` có giá trị: bật khi giá trị là true VÀ `OPENAI_API_KEY` khác rỗng.
- `SYSTEM_LLM_ENABLED` không đặt: bật khi `OPENAI_API_KEY` khác rỗng.

### 11.2 Chọn nguồn key khi sinh (`resolve`)

| Key người dùng | Chế độ hệ thống | Kết quả |
|---|---|---|
| Có, giải mã được | Bất kỳ | `({api_key, model}, "user")` |
| Có, không giải mã được | Tắt | 409 `LLM_KEY_REQUIRED` |
| Có, không giải mã được | Bật | Như hàng "Không có key" |
| Không có | Bật, khách còn lượt hoặc không phải khách | `(None, "system")`: agent dùng key và model của hệ thống |
| Không có | Bật, khách hết lượt | 409 `LLM_KEY_REQUIRED`, `reason = GUEST_QUOTA` |
| Không có | Tắt | 409 `LLM_KEY_REQUIRED` |

Backend gửi `llm` (`api_key`, `model`) trong body request tới agent. `agent_calls.llm_source` lưu `"user"` hoặc `"system"`.

### 11.3 Lưu key

1. `PUT /me/llm` nhận `api_key` (tùy chọn, ≤ 512 ký tự) và `model` (1–100 ký tự). `api_key` rỗng: giữ key đã lưu, chỉ đổi model.
2. Backend kiểm tra giới hạn 5 lần mỗi 60 s mỗi user (`_Limiter`, trong bộ nhớ). Vượt: 429 `RATE_LIMITED`.
3. Backend gọi `GET https://api.openai.com/v1/models` với key. 401/403: 422 `LLM_KEY_INVALID`. Lỗi mạng hoặc mã khác 200: 503 `LLM_UNAVAILABLE`.
4. Model không có trong danh sách: 422 `LLM_MODEL_UNAVAILABLE` kèm `available_models`.
5. Backend mã hóa key bằng Fernet và lưu `key_hint` dạng `sk-…abcd`.
6. Backend ghi audit `USER_LLM_SETTINGS_SAVED` (model, `key_hint`, `new_key`); audit không chứa key.

Khóa Fernet: HKDF-SHA256 (salt `scenario-forge`, info `user-llm-key`) từ `LLM_KEY_ENCRYPTION_SECRET`, hoặc từ `JWT_SECRET` khi biến này rỗng. Đổi secret thì key cũ không giải mã được; người dùng phải nhập lại.

Model gợi ý (`SUGGESTED_MODELS`): `gpt-4o-mini`, `gpt-4o`, `gpt-4.1-mini`, `gpt-4.1`, `gpt-4.1-nano`. `GET /me/llm/models` lọc model có tiền tố `gpt-`, `o1`, `o3`, `o4`, `chatgpt-` và bỏ model audio, image, embedding.

`GET /me/llm` trả: `system_key`, `required`, `configured`, `key_hint`, `model`, `validated_at`, `source`, `effective_model` (key hệ thống dùng `AGENT2_MODEL_NAME`), `suggested_models`, `guest_quota_left` (chỉ khách).

## 12. Phiên sinh (builder)

Nguồn: [builder/service.py](../backend/app/modules/builder/service.py), [builder/schemas.py](../backend/app/modules/builder/schemas.py), [agent_client.py](../backend/app/modules/generation/agent_client.py). Logic sinh của agent: [06](06-agent-sinh-kich-ban.md).

### 12.1 Body `POST /builder-sessions`

| Trường | Ràng buộc | Ghi chú |
|---|---|---|
| `title` | ≤ 290 ký tự, tùy chọn | Rỗng: Backend lấy mệnh đề đầu của mô tả, tối đa 12 từ, 80 ký tự (`fallback_title`) |
| `description` | 3–3800 ký tự | Lưu vào `prompt` |
| `catalog_source` | `DEFAULT` hoặc `PROJECT` | |
| `ego_vehicle_code` | Tùy chọn | Backend chép vào mọi map. Cả phiên PHẢI có đúng một ego. |
| `maps` | 1–20 map, không trùng | Mỗi map: `map_code`, `catalog_snapshot_id`, `adversary_types`, `environment_codes` |
| `tag_names` | ≤ 20 | |
| `difficulty_levels` | 1–4 giá trị `DangerLevel`, mặc định `[HIGH]` | Backend chép vào `danger_levels` của mọi map |

Trước khi lưu, Backend kiểm tra ego của từng map là xe có `base_type = car` trong dữ liệu CARLA của map đó (`require_car_ego`). Backend cũng gọi `resolve` (mục 11) để trả 409 sớm khi không có key.

### 12.2 Luồng chạy

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant BE as Backend
    participant AG as agent
    participant DB as PostgreSQL
    FE->>BE: POST /builder-sessions
    BE->>DB: builder_sessions (GENERATING, target_count=0)
    BE-->>FE: 202 BuilderSessionSummary
    BE->>AG: POST /v1/builder/run (NDJSON stream)
    AG-->>BE: plan {cases}
    BE->>DB: target_count = số case; agent_calls (PLAN)
    loop mỗi case
        AG->>BE: POST /internal/agent/scenario-generations
        BE->>DB: scenario_generations (+ artifact TRACE)
        AG-->>BE: case_done {case_no, map_name, generation_id, usage}
        BE->>DB: test_cases (PENDING), agent_calls (GENERATE), succeeded_count+1
    end
    BE->>DB: status, finished_at, generated_maps
    FE->>BE: GET /builder-sessions/{id} (đọc tiến độ)
```

Payload gửi agent (`run_payload`):

| Khóa | Giá trị |
|---|---|
| `session_id` | `builder-<id>` |
| `prompt` | Mô tả |
| `seed` | `builder_sessions.id` |
| `max_proposal_attempts` | 5 |
| `difficulty_levels` | Mức độ khó đã chọn, theo thứ tự `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` |
| `selected_snapshots` | Mỗi map: `ref` (`snapshot_id`, `map_name`, `content_hash`) và `catalog` |
| `ego_blueprint_id` | Ego của phiên |
| `form` | Theo map: `actor_types`, `environment_codes` (chỉ map có chọn) |
| `save_to` | `project_id`, `user_id`, `prompt`, `request_hash = null` |
| `validator_bridge_uid` | Bridge kiểm tra kịch bản trên CARLA: máy CARLA mặc định (project `SHARED`) hoặc Bridge đã ghép nối |
| `llm` | Kết quả `resolve` |

Sự kiện agent gửi và việc Backend làm:

| `event` | Việc |
|---|---|
| `plan` | Ghi `agent_calls` (`PLAN`, `COMPLETED`); đặt `target_count = len(cases)` |
| `rejected`, `failed` | Ghi `agent_calls` (`PLAN`); thêm lỗi `variant_no = 0` vào `errors` |
| `case_done` | Kiểm tra `generation_id` thuộc đúng user và snapshot; gọi `save_generation_as_case`; ghi `agent_calls` (`GENERATE`, `COMPLETED`) và audit `SCENARIO_GENERATED` |
| `case_failed` | Ghi `agent_calls` (`GENERATE`, `REJECTED`); thêm lỗi vào `errors` |
| Khác | Bỏ qua |

Test case từ `case_done`:

- `title`: tiêu đề case của agent (hoặc tiêu đề phiên) + `(#n)` + `· map` khi chọn nhiều map.
- `danger_level`: `result.danger.level` của agent; không có thì `CRITICAL` (`BUILDER_DANGER_LEVEL`).
- `tag_names`: tag của phiên; phiên không có tag thì dùng tag gợi ý.
- `builder_session_id`, `builder_variant_no = case_no`.

Trạng thái cuối (`finish_session`):

| Điều kiện | `status` |
|---|---|
| `succeeded_count = 0` | `FAILED` |
| `0 < succeeded_count < target_count` | `PARTIAL` |
| `succeeded_count ≥ target_count` | `COMPLETED` |

Kết nối agent: `AGENT_SERVICE_URL`, header `X-API-Key: AGENT_API_KEY`, timeout đọc `AGENT_TIMEOUT_SECONDS` (mặc định 600 s), timeout kết nối 10 s. `AGENT_SERVICE_URL` rỗng: 503 `AGENT_UNAVAILABLE`.

## 13. Sinh một kịch bản (generation)

Nguồn: [generation/router.py](../backend/app/modules/generation/router.py).

1. Backend chọn snapshot: theo `metadata.map_code` (snapshot của project trước, `DEFAULT` sau) hoặc theo `catalog_snapshot_id`/`map_name`. Chỉ snapshot thuộc chế độ chạy của project được chọn.
2. Backend kiểm tra ego (`constraints.ego_blueprint`) là xe `car`.
3. Backend tính `request_hash` = SHA-256 của (prompt, `content_hash`, constraints, seed, `auto_repair`).
4. `use_cache = true` và có `scenario_generations` cùng `request_hash` trong project: Backend dùng lại kết quả, không gọi agent, `cache_hit = true`.
5. Ngược lại: Backend gọi `POST /v1/scenarios/generate` của agent với `save_to`, `validator_bridge_uid`, `llm`. Agent tự lưu kịch bản qua endpoint nội bộ và trả `generation_id`.
6. Backend ghi `agent_calls` và audit `SCENARIO_GENERATED`, trả `GenerationResponse` (có XOSC).

- Agent trả 422: Backend trả 422 với mã lỗi của agent (`GenerationRejected`). Agent trả mã khác hoặc không trả lời: 503 `AGENT_UNAVAILABLE`.
- `POST /scenario-generations/refine` luôn trả 422 `UNSUPPORTED_FORM`: `HttpAgentClient.refine` không gọi agent.
- `save_generation_as_case` không có endpoint HTTP. Phiên sinh gọi hàm này để tạo test case `PENDING` với `scenario_input` (nguồn gốc, `scenario_ir`, `validation`, `danger`, `test_spec`) và đặt `scenario_generations.status = ACCEPTED`.

## 14. Test suite và phiên chạy

| Luồng | Endpoint | Gắn Bridge | Ghi chú |
|---|---|---|---|
| Phiên chạy trên Bridge | `POST /simulator-runs` | Có | Luồng Frontend dùng. Chi tiết: [07](07-bridge-va-chay-kich-ban.md) |
| Phiên chạy theo suite | `POST /test-suites/{id}/runs` | Không | Tạo `test_suite_runs` và `run_jobs` `QUEUED` không có Bridge |

`POST /simulator-runs`:

- Project `SHARED`: tối đa `SHARED_RUN_MAX_CASES` (mặc định 10) test case mỗi phiên; tối đa `SHARED_RUNS_PER_USER_PER_HOUR` (mặc định 5) phiên mỗi user mỗi giờ; ADS mặc định `simple`.
- Project `OWN`: PHẢI gửi `connection_uid` và `ads`.
- Test case PHẢI thuộc chế độ chạy hiện tại (nếu không: 422 `CASE_NOT_IN_RUNTIME_MODE`), `APPROVED` và có XOSC. Test case khác được bỏ qua và trả trong `skipped`.
- Backend khóa test case chạy được, tạo một job mỗi test case (sắp theo map), ghi audit `SIMULATOR_RUN_REQUESTED`, rồi gửi `run.assign` qua WebSocket.
- Job `RUNNING` quá `BRIDGE_JOB_TIMEOUT_SECONDS + 60` s (mặc định 360 s) bị đặt `FAILED`, `error_code = TIMEOUT`.

UNKNOWN: Không có code nào trong `backend/` lấy job của phiên chạy theo suite (không có endpoint worker). Job của luồng này ở `QUEUED` cho đến khi bị hủy.

## 15. Tìm kiếm

| Cơ chế | Endpoint | Cách xếp hạng |
|---|---|---|
| Thư viện, ngữ nghĩa | `GET /test-cases?q=…&semantic=true` | `rank_library`: 0,75 × cosine + 0,25 × tỷ lệ từ khớp; khi không có embedding thì chỉ dùng tỷ lệ từ khớp |
| Thư viện, chuỗi con | `GET /test-cases?q=…` | `ILIKE` trên `title`, `description`, `case_key` |
| Từ khóa trong bộ nhớ | `POST /test-cases/search` | Tỷ lệ từ của câu truy vấn có trong văn bản test case |
| `/rag-search` | `POST /rag-search` | Suy bộ lọc từ từ khóa tiếng Việt/Anh (map, tác nhân, thời tiết, mức độ khó, va chạm); điểm = 0,2 + 0,6 × tỷ lệ token khớp + điểm cộng bộ lọc; `retrieval_mode = "postgres_keyword_taxonomy"` |

Ngưỡng của `rank_library` ([library.py](../backend/app/modules/search/library.py)): test case hiện khi tỷ lệ từ khớp ≥ 0,6 (`MIN_KEYWORD`) HOẶC cosine ≥ 0,46 (`MIN_SIMILARITY`). `normalize()` bỏ dấu tiếng Việt và chữ hoa trước khi so từ.

Embedding ([embedding.py](../backend/app/modules/search/embedding.py)):

- Provider bật khi `EMBEDDING_PROVIDER=openai` VÀ chế độ hệ thống bật. Key người dùng không dùng cho embedding.
- Model `EMBEDDING_MODEL` (mặc định `text-embedding-3-small`), số chiều `EMBEDDING_DIM` PHẢI là 768.
- `embedding_loop` lấy 32 tài liệu mỗi lần (`BATCH_SIZE`), chỉ test case `APPROVED`, chưa lưu trữ. Không có việc: nghỉ 5 s. Lỗi tạm thời (mạng, 429, 5xx): nghỉ 60 s.
- Lỗi 4xx khác: tài liệu chuyển `FAILED` và lưu `last_error`.
- Tạo test case và `PATCH /test-cases/{case_id}` cập nhật `search_text`. Nội dung đổi thì `embedding_status` về `PENDING`. Thay XOSC không cập nhật `search_text`.

`RAG_DATA_SOURCE` khác `postgres`: `/rag-search` trả 422.

## 16. Audit

- `record_audit()` ([audit.py](../backend/app/shared/infrastructure/audit.py)) thêm một dòng `audit_logs` trong cùng transaction với thay đổi.
- `GET /audit-logs` (quyền `audit:read`) lọc theo `action`, `actor_user_id`, `entity_type`, `entity_id`, `from`, `to`; `page_size` ≤ 200; ẩn `PROJECT_SELECTED`, `USER_LOGIN_SUCCEEDED` (dòng cũ).
- Response kèm `actor_name`, `actor_email`, `entity_label` cho `USER`, `PROJECT`, `TEST_CASE`, `TEST_SUITE`, `TEST_SUITE_RUN`, `RUN_JOB`.
- Danh sách `action`: [04 mục 7](04-co-so-du-lieu.md#7-audit-log).

## 17. Cấu hình

Nguồn: [config.py](../backend/app/shared/config.py). Tên biến môi trường là tên trường viết hoa. Backend đọc thêm file `.env` trong thư mục làm việc.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `APP_ENV` | `development` | Khác `development`/`test`: `JWT_SECRET` và `WORKER_SERVICE_TOKEN` KHÔNG ĐƯỢC bắt đầu bằng `development-` |
| `API_PREFIX` | `/api/v1` | Prefix router |
| `DATABASE_URL` | `postgresql+asyncpg://scenario:change-me@localhost:5432/scenario_forge` | `postgres://`, `postgresql://` được đổi sang `postgresql+asyncpg://` |
| `JWT_SECRET` | chuỗi `development-…` | ≥ 32 ký tự; ký JWT, HMAC mã email và mã ghép nối |
| `JWT_ACCESS_TTL_MINUTES` | 15 | Thời hạn access token |
| `JWT_REFRESH_TTL_DAYS` | 7 | Thời hạn refresh token |
| `WORKER_SERVICE_TOKEN` | chuỗi `development-…` | ≥ 16 ký tự; chỉ được kiểm tra trong config |
| `EMBEDDING_PROVIDER` | `disabled` | `openai` để bật embedding |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | |
| `EMBEDDING_DIM` | 768 | PHẢI là 768 |
| `OPENAI_API_KEY` | — | Key hệ thống (embedding; chế độ hệ thống) |
| `EMBEDDING_REQUEST_TIMEOUT_SECONDS` | 15.0 | |
| `RAG_DATA_SOURCE` | `postgres` | |
| `RESEND_API_KEY` | — | Gửi email qua Resend |
| `MAIL_FROM` | `Scenario Forge <onboarding@resend.dev>` | |
| `GOOGLE_CLIENT_ID` | rỗng | Rỗng: tắt đăng nhập Google |
| `CORS_ORIGINS` | `http://localhost:3000` | Phân tách bằng dấu phẩy |
| `MAX_XOSC_SIZE_BYTES` | 10485760 (10 MiB) | |
| `AGENT_SERVICE_URL` | `http://localhost:8100` | Rỗng: tắt sinh kịch bản (503) |
| `AGENT_API_KEY` | rỗng | Header `X-API-Key` hai chiều Backend ↔ agent; rỗng ở `development`/`test` thì endpoint nội bộ không kiểm tra |
| `AGENT_TIMEOUT_SECONDS` | 600.0 | |
| `AGENT_BRIDGE_WS_URL` | rỗng | URL WebSocket của agent cho Bridge; rỗng thì `bridge.welcome` không có `agent` |
| `BRIDGE_AGENT_SECRET` | rỗng | Ký token Bridge → agent |
| `AGENT_BRIDGE_TOKEN_TTL_HOURS` | 24 | |
| `LLM_PRICE_INPUT_PER_MTOK` | 0.15 | USD / 1 triệu token, cho báo cáo chi phí |
| `LLM_PRICE_OUTPUT_PER_MTOK` | 0.60 | |
| `MAX_CATALOG_UPLOAD_BYTES` | 52428800 (50 MiB) | |
| `BRIDGE_JOB_TIMEOUT_SECONDS` | 300 | Gửi trong `run.assign` (`timeout_s`) |
| `SHARED_CARLA_VERSION` | `0.9.15` | Phiên bản CARLA của máy mặc định |
| `SHARED_RUN_MAX_CASES` | 10 | |
| `SHARED_RUNS_PER_USER_PER_HOUR` | 5 | |
| `MAX_TRACE_BYTES` | 20971520 (20 MiB) | |
| `GUEST_ENABLED` | true | |
| `GUEST_LLM_QUOTA` | 5 | |
| `GUEST_RETENTION_DAYS` | 7 | |
| `GUEST_CREATIONS_PER_IP_PER_HOUR` | 3 | |
| `SYSTEM_LLM_ENABLED` | không đặt | Mục 11.1 |
| `LLM_KEY_ENCRYPTION_SECRET` | rỗng | Rỗng: dùng `JWT_SECRET` |
| `AGENT2_MODEL_NAME` | `gpt-4o-mini` | Model hiển thị khi dùng key hệ thống |

Biến cho script và [start.sh](../backend/start.sh):

| Biến | Dùng ở |
|---|---|
| `RUN_MIGRATIONS=1` | `start.sh` chạy `alembic upgrade head` trước khi chạy uvicorn |
| `PORT` | `start.sh`, mặc định 8000 |
| `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD`, `INITIAL_ADMIN_DISPLAY_NAME`, `INITIAL_PROJECT_NAME`, `INITIAL_PROJECT_CODE` | `python -m app.seed` |

Script quản trị (`seed`, `seed_test_suite`, `register_shared_bridge`, `purge_behaviour`): [09](09-van-hanh.md).

## 18. UNKNOWN

- UNKNOWN: Không có worker nào lấy job của `POST /test-suites/{id}/runs` (mục 14).
- UNKNOWN: `POST /test-suites/{id}/export` trả `EXPORT_QUEUED` nhưng không có code tạo file export.
- UNKNOWN: `WORKER_SERVICE_TOKEN` chỉ được kiểm tra khi khởi động; không endpoint nào dùng giá trị này.
- UNKNOWN: `StorageUnavailable` được khai báo nhưng không có code nào raise.
