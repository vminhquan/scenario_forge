# 05 — API contract (Backend)

FastAPI, `backend/app/main.py`. Prefix `/api/v1` (`settings.api_prefix`). Swagger: `/docs`.

Tài liệu này chỉ liệt kê endpoint. Body/response: xem schema Pydantic (`backend/app/modules/*/schemas.py`) hoặc `/docs`.

## Quy ước chung

**Mount router**

| Nhóm | Prefix thật |
|---|---|
| Không theo project: `identity`, `project`, `bridge` (public), `catalog/internal_router`, `llm` | `/api/v1` |
| Theo project: mọi router còn lại | `/api/v1/projects/{project_id}` |

**Auth**

| Kiểu | Cách gửi | Dùng cho |
|---|---|---|
| Access token (JWT) | `Authorization: Bearer <access_token>` | API người dùng. |
| Access token qua query | `?token=<access_token>` | WS `/projects/{pid}/bridges/events` (trình duyệt không đặt header được). |
| Device token Bridge | `Authorization: Bearer <device_token>` | `/bridge/*`. |
| Agent key | `X-API-Key: <AGENT_API_KEY>` | `/internal/agent/*`. Bỏ qua khi chưa cấu hình key và `APP_ENV` = `development`/`test`. |

- Cột **Quyền**: `require("<perm>")` trong router; quyền tính trong `backend/app/shared/domain/policies.py` ([06](06-auth-rbac-approval.md)).
- `user` = chỉ cần đăng nhập (`current_user`). `principal` = cần đăng nhập + là thành viên project; kiểm tra quyền chi tiết trong service.
- Mọi thành viên có sẵn: `testcase:read`, `suite:read`, `suite:run`, `member:read`.

**Header**: request nhận `X-Request-ID` (tối đa 64 ký tự, thiếu thì server sinh); response luôn trả `X-Request-ID`.

**Lỗi** (`DomainError`, `IntegrityError` → 409):

```json
{"error": {"code": "NOT_FOUND", "message": "...", "details": {}, "request_id": "..."}}
```

| `code` | HTTP |
|---|---|
| `DOMAIN_ERROR` | 400 |
| `UNAUTHORIZED` | 401 |
| `FORBIDDEN` | 403 |
| `NOT_FOUND` | 404 |
| `CONFLICT` | 409 |
| `VALIDATION_ERROR`, `GENERATION_REJECTED` (hoặc mã lý do của Agent) | 422 |
| `TOO_MANY_REQUESTS` | 429 |
| `MAIL_UNAVAILABLE`, `STORAGE_UNAVAILABLE`, `AGENT_UNAVAILABLE` | 503 |

Lỗi validate body của FastAPI (422) giữ format mặc định `{"detail": [...]}` (không có handler riêng).

**Health**: `GET /health/live`, `GET /health/ready` (không prefix).

## 1. Auth — `/api/v1/auth` (`identity/router.py`)

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| GET | `/auth/providers` | — | Provider đăng nhập khả dụng. |
| POST | `/auth/register` | — | Gửi mã email đăng ký (202). |
| POST | `/auth/register/verify` | — | Xác nhận mã, tạo tài khoản, trả token (201). |
| POST | `/auth/password/forgot` | — | Gửi mã đặt lại mật khẩu (202). |
| POST | `/auth/password/reset` | — | Đặt lại mật khẩu bằng mã (204). |
| POST | `/auth/google` | — | Đăng nhập Google. |
| POST | `/auth/login` | — | Đăng nhập email/mật khẩu. |
| POST | `/auth/select-project` | user | Đổi project active, cấp token mới. |
| POST | `/auth/refresh` | — (refresh token trong body) | Làm mới token. |
| POST | `/auth/logout` | — (refresh token trong body) | Thu hồi phiên (204). |
| GET | `/auth/me` | user | User + danh sách project. |
| PATCH | `/auth/me` | user | Sửa hồ sơ. |
| POST | `/auth/me/password` | user | Đổi mật khẩu (204). |
| POST | `/auth/revoke-all` | user | Thu hồi mọi phiên (204). |

## 2. Cài đặt AI — `/api/v1/me/llm` (`llm/router.py`)

Xem [23](23-user-llm-key.md).

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| GET | `/me/llm` | user | Đọc cấu hình (chỉ `key_hint`, không trả key). |
| PUT | `/me/llm` | user | Lưu key OpenAI + model. |
| DELETE | `/me/llm` | user | Xoá key. |
| GET | `/me/llm/models` | user | Model khả dụng. |

## 3. Project & thành viên — `/api/v1/projects` (`project/router.py`)

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| POST | `/projects` | user | Tạo project (201). |
| GET | `/projects` | user | Project của user. |
| GET | `/projects/{pid}` | user (thành viên) | Chi tiết. |
| PATCH | `/projects/{pid}` | `project:update` | Sửa. |
| DELETE | `/projects/{pid}` | `project:delete` (owner) | Xoá mềm (204). |
| POST | `/projects/{pid}/leave` | user | Rời project (204). |
| GET | `/projects/{pid}/users` | `member:read` | Thành viên. |
| POST | `/projects/{pid}/users` | `member:manage` | Thêm thành viên (201). |
| PATCH | `/projects/{pid}/users/{uid}/role` | `member:manage` | Đổi vai trò. |
| PUT | `/projects/{pid}/users/{uid}/responsibilities` | `member:manage` | Đặt trách nhiệm. |
| DELETE | `/projects/{pid}/users/{uid}` | `member:manage` | Xoá thành viên (204). |

## 4. Endpoint theo project — prefix `/api/v1/projects/{pid}`

### Test case — `/test-cases`, `/test-case-decisions` (`testcase/router.py`)

Xem [20](20-kich-ban-khong-version.md).

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| POST | `/test-cases` | `testcase:create` | Tạo case (201). |
| GET | `/test-cases` | `testcase:read` | Thư viện, phân trang + lọc. |
| GET | `/test-cases/facets` | `testcase:read` | Giá trị bộ lọc. |
| POST | `/test-cases/search` | `testcase:read` | Tìm kiếm. |
| POST | `/test-cases/batch/decision` | `review:decide` | Duyệt/từ chối hàng loạt. |
| POST | `/test-cases/batch/discard` | `testcase:discard` | Bỏ hàng loạt. |
| POST | `/test-cases/lock` | `suite:run` | Khoá case trước khi chạy. |
| GET | `/test-cases/{cid}` | `testcase:read` | Chi tiết. |
| PATCH | `/test-cases/{cid}` | principal | Sửa tại chỗ (về `PENDING`). |
| POST | `/test-cases/{cid}/xosc` | principal | Upload XOSC (multipart, `expected_revision`). |
| GET | `/test-cases/{cid}/xosc` | `testcase:read` | Tải XOSC. |
| GET | `/test-cases/{cid}/validation-trace` | `testcase:read` | Trace validate của Agent. |
| POST | `/test-cases/{cid}/decision` | `review:decide` | Duyệt/từ chối. |
| POST | `/test-cases/{cid}/decision/undo` | `review:decide` | Hoàn tác quyết định. |
| POST | `/test-cases/{cid}/discard` | principal | Bỏ case. |
| POST | `/test-cases/{cid}/restore` | principal | Khôi phục case đã bỏ. |
| GET | `/test-cases/{cid}/decisions` | `testcase:read` | Lịch sử quyết định của case. |
| GET | `/test-case-decisions` | `testcase:read` | Lịch sử quyết định của project. |

### Tìm kiếm RAG — `/rag-search` (`search/router.py`)

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| POST | `/rag-search` | `testcase:read` | Tìm ngữ nghĩa (pgvector), xem [13](13-rag-search-filter.md). |

### Sinh kịch bản — `/scenario-generations`, `/builder-sessions`, `/odd-profile`

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| POST | `/scenario-generations/refine` | `testcase:create` | Agent làm rõ prompt. |
| POST | `/scenario-generations` | `testcase:create` | Agent sinh XOSC (201). |
| GET | `/scenario-generations/{gid}` | `testcase:read` | Chi tiết generation. |
| POST | `/builder-sessions` | `testcase:create` | Tạo phiên Builder, sinh nhiều biến thể (202). |
| GET | `/builder-sessions` | `testcase:read` | Danh sách phiên (lọc). |
| GET | `/builder-sessions/facets` | `testcase:read` | Giá trị bộ lọc. |
| GET | `/builder-sessions/{bid}` | `testcase:read` | Chi tiết phiên. |
| GET | `/odd-profile` | `testcase:read` | Đọc ODD. |
| PUT | `/odd-profile` | `odd:manage` | Lưu ODD. |
| POST | `/odd-profile/check` | `testcase:read` | Kiểm tra ODD. |
| POST | `/odd-profile/plan` | `testcase:create` | Lập kế hoạch bao phủ ODD. |

Xem [19](19-agent-sinh-kich-ban.md).

### CARLA catalog — `/carla-catalog` (`catalog/router.py`)

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| GET | `/carla-catalog/snapshots` | `testcase:read` | Snapshot (lọc theo chế độ runtime). |
| GET | `/carla-catalog/metadata-options` | `testcase:read` | Map/xe/thời tiết để chọn. |
| GET | `/carla-catalog/snapshots/{sid}` | `testcase:read` | Chi tiết snapshot. |
| GET | `/carla-catalog/snapshots/{sid}/lanes` | `testcase:read` | Dữ liệu làn. |
| POST | `/carla-catalog/snapshots/import` | `catalog:import` | Import catalog JSON (201). |
| POST | `/carla-catalog/snapshots/upload` | `catalog:import` | Upload file catalog (201). |

### Runtime — `/runtime` (`runtime/router.py`)

Xem [22](22-shared-runtime.md).

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| GET | `/runtime` | `testcase:read` | Chế độ + trạng thái shared runtime. |
| GET | `/runtime/switch-preview?mode=` | `testcase:read` | Số run/job sẽ huỷ khi chuyển chế độ. |
| PUT | `/runtime` | `suite:run` | Chuyển `SHARED`/`OWN`. |

### Bridge (phía người dùng) — `/bridges` (`bridge/router.py`)

Xem [21](21-simulator-runner-bridge.md).

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| POST | `/bridges/pair-codes` | `testcase:read` | Tạo OTP 6 số (201). |
| DELETE | `/bridges/pair-codes/{code_id}` | `testcase:read` | Huỷ OTP (204). |
| GET | `/bridges` | `testcase:read` | Connection của project. |
| GET | `/bridges/test-case-impact` | `testcase:read` | Ảnh hưởng tới test case khi đổi server. |
| DELETE | `/bridges/{connection_uid}` | `testcase:read` | Unpair (204). |
| POST | `/bridges/{connection_uid}/sync` | `testcase:read` | Yêu cầu Bridge sync catalog (202). |

### Simulator run — `/simulator-runs` (`bridge/runs_router.py`)

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| GET | `/simulator-runs/ads` | `suite:read` | Danh sách ADS. |
| POST | `/simulator-runs` | `suite:run` | Tạo run (202). |
| GET | `/simulator-runs` | `suite:read` | Danh sách run. |
| GET | `/simulator-runs/by-case/{cid}` | `suite:read` | Run của một case. |
| GET | `/simulator-runs/{rid}` | `suite:read` | Chi tiết run + job. |
| GET | `/simulator-runs/{rid}/cases/{cid}/trace` | `suite:read` | Trace Run Replay. |

### Test suite — `/test-suites`, `/suite-runs` (`testsuite/router.py`)

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| POST | `/test-suites` | `suite:manage` | Tạo suite (201). |
| GET | `/test-suites` | `suite:read` | Danh sách. |
| GET | `/test-suites/{sid}` | `suite:read` | Chi tiết. |
| PATCH | `/test-suites/{sid}` | `suite:manage` | Sửa. |
| DELETE | `/test-suites/{sid}` | `suite:manage` | Xoá (204). |
| POST | `/test-suites/{sid}/items` | `suite:manage` | Thêm case. |
| DELETE | `/test-suites/{sid}/items/{cid}` | `suite:manage` | Bỏ case. |
| PATCH | `/test-suites/{sid}/items/reorder` | `suite:manage` | Sắp xếp lại. |
| POST | `/test-suites/{sid}/runs` | `suite:run` | Chạy suite (202). |
| GET | `/test-suites/{sid}/runs` | `suite:read` | Run của suite. |
| POST | `/test-suites/{sid}/export` | `suite:read` | Xuất suite. |
| GET | `/suite-runs/{rid}` | `suite:read` | Chi tiết suite run. |
| GET | `/suite-runs/{rid}/jobs` | `suite:read` | Job của run. |

### Kết quả chạy (`execution/router.py`, không prefix riêng)

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| GET | `/run-jobs/{jid}` | `suite:read` | Chi tiết job. |
| POST | `/run-jobs/{jid}/cancel` | `suite:run` | Huỷ job. |
| GET | `/run-results` | `suite:read` | Danh sách kết quả (phân trang). |
| GET | `/run-results/{result_id}` | `suite:read` | Chi tiết kết quả. |

### Khác

| Method | Path | Quyền | Mục đích |
|---|---|---|---|
| GET | `/artifacts/{aid}/download` | `testcase:read` | Tải artifact. |
| GET | `/audit-logs` | `audit:read` | Nhật ký audit, xem [08](08-search-audit-storage.md). |
| GET | `/dashboard/summary` | `testcase:read` | Tóm tắt công việc. |
| GET | `/reports/generation` | `testcase:read` | Báo cáo sinh kịch bản (valid rate, chi phí). |

## 5. Bridge device API — `/api/v1/bridge` (`bridge/router.py`, `public_router`)

Auth: device token, trừ `pair` (token tuỳ chọn, có rate limit theo IP).

| Method | Path | Mục đích |
|---|---|---|
| POST | `/bridge/pair` | Đổi OTP lấy connection (+ device token lần đầu). |
| DELETE | `/bridge/connections/{connection_uid}` | Bridge rời một project (204). |
| POST | `/bridge/catalog` | Upload catalog một map (gzip, giới hạn `max_catalog_upload_bytes`). Shared bridge → snapshot `DEFAULT`. |
| POST | `/bridge/runs/{rid}/cases/{cid}/trace` | Upload trace.v1 (giới hạn `max_trace_bytes`), lưu artifact `TRACE`. |

## 6. WebSocket

| Path | Auth | Mục đích |
|---|---|---|
| `/api/v1/bridge/ws` | Header `Authorization: Bearer <device_token>` | Kênh lâu dài của Bridge. Server gửi `bridge.welcome`; nhận heartbeat (`bridge.heartbeat.ack`), message run; loại không hỗ trợ → `{"type":"error","code":"UNSUPPORTED_MESSAGE"}`. Kết nối mới thay kết nối cũ (đóng `4000`). |
| `/api/v1/projects/{pid}/bridges/events` | Query `?token=<access_token>` | Trang Start up / Test Suite nghe sự kiện: gửi `{"type":"ready"}` khi mở; `ping` → `pong`. Sự kiện runtime: [22](22-shared-runtime.md). |

Token sai → đóng mã `1008`. Danh sách message đầy đủ: [21](21-simulator-runner-bridge.md).

## 7. Internal Agent API — `/api/v1/internal/agent` (`catalog/internal_router.py`)

Không hiện trong OpenAPI. Auth `X-API-Key`.

| Method | Path | Mục đích |
|---|---|---|
| GET | `/internal/agent/catalog/snapshots/{sid}/summary` | Tóm tắt snapshot. |
| GET | `/internal/agent/catalog/snapshots/{sid}/cut-in-sites` | Tìm vị trí cut-in. |
| GET | `/internal/agent/catalog/snapshots/{sid}/cut-in-sites/{site_id}/{section}` | Một phần dữ liệu vị trí. |
| GET | `/internal/agent/catalog/snapshots/{sid}/vehicles` | Xe trong catalog. |
| GET | `/internal/agent/catalog/snapshots/{sid}/weather-presets` | Preset thời tiết. |
| POST | `/internal/agent/scenario-generations` | Agent lưu kịch bản đã sinh (201). |
