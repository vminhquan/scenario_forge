# 04 — Cơ sở dữ liệu

Tài liệu này mô tả schema PostgreSQL của Backend: bảng, quan hệ, enum, pgvector, artifact, audit log và danh sách migration. Cách Backend dùng các bảng nằm ở [03](03-backend.md).

Nguồn code: [backend/app/shared/infrastructure/models.py](../backend/app/shared/infrastructure/models.py), [backend/migrations/versions/](../backend/migrations/versions/), [backend/migrations/env.py](../backend/migrations/env.py), [backend/migrations/legacy_bridge.py](../backend/migrations/legacy_bridge.py).

## 1. Tổng quan

- Một database PostgreSQL chứa mọi dữ liệu, gồm file (XOSC, trace) trong cột `bytea`. Không có object storage riêng.
- Extension: `vector` (pgvector, migration `0001_baseline`) và `pg_trgm` (migration `0013_builder_session_search`).
- Khóa chính dạng `BIGINT` tự tăng, trừ bảng tra cứu (`roles`, `responsibilities`) và bảng nối.
- Thời gian dạng `timestamptz`; `created_at`, `updated_at` có `server_default now()`.
- Project xóa mềm (`projects.deleted_at`). Khóa ngoại tới `projects.id` thường có `ON DELETE CASCADE`.
- Kênh `LISTEN/NOTIFY` `scenario_forge_hub` chuyển tin WebSocket giữa các tiến trình Backend. Kênh này không lưu dữ liệu.

## 2. Sơ đồ quan hệ

Sơ đồ chỉ ghi khóa ngoại chính. Hầu hết bảng còn có `project_id → projects.id`.

```mermaid
erDiagram
    users ||--o{ project_users : "thành viên"
    projects ||--o{ project_users : "có"
    project_users ||--o{ project_user_responsibilities : "có"
    roles ||--o{ project_users : "role_code"
    responsibilities ||--o{ project_user_responsibilities : "responsibility_code"
    users ||--o{ auth_sessions : "refresh token"
    users ||--o| user_llm_credentials : "API key"
    projects ||--o| odd_profiles : "ODD"
    projects ||--o{ carla_catalog_snapshots : "IMPORT/WORKER"
    carla_map_data ||--o{ carla_catalog_snapshots : "map_data_id"
    carla_catalog_snapshots ||--o{ scenario_generations : "sinh trên"
    carla_catalog_snapshots ||--o{ test_cases : "catalog_snapshot_id"
    projects ||--o{ builder_sessions : "có"
    builder_sessions ||--o{ test_cases : "builder_session_id"
    scenario_generations |o--o| test_cases : "accepted_test_case_id"
    projects ||--o{ test_cases : "có"
    artifacts ||--o{ test_cases : "xosc_artifact_id"
    test_cases ||--o{ test_case_decisions : "quyết định"
    test_cases ||--o{ test_case_tags : ""
    tags ||--o{ test_case_tags : ""
    test_cases ||--o| test_case_search_documents : "tìm kiếm"
    test_suites ||--o{ test_suite_items : ""
    test_cases ||--o{ test_suite_items : ""
    test_suites |o--o{ test_suite_runs : "suite_id"
    test_suite_runs ||--o{ run_jobs : "job"
    test_cases ||--o{ run_jobs : ""
    run_jobs ||--o| run_results : "kết quả"
    run_results ||--o{ run_result_artifacts : ""
    artifacts ||--o{ run_result_artifacts : ""
    bridges ||--o{ bridge_connections : ""
    projects ||--o{ bridge_connections : ""
    bridge_connections |o--o{ test_suite_runs : "bridge_connection_id"
    bridges |o--o{ test_suite_runs : "bridge_id"
    projects ||--o{ bridge_pair_codes : ""
    projects ||--o{ audit_logs : ""
    projects ||--o{ agent_calls : ""
```

## 3. Bảng

### 3.1 Danh tính và project

| Bảng | Mục đích | Cột quan trọng | Ràng buộc, index |
|---|---|---|---|
| `users` | Tài khoản | `email` (≤ 320), `password_hash` (NULL với tài khoản Google và khách), `display_name`, `account_status` | `email` unique |
| `email_codes` | Mã 6 số gửi qua email | `email`, `purpose`, `code_hash` (HMAC), `payload` (JSONB: `password_hash`, `display_name` khi đăng ký), `attempts`, `expires_at`, `consumed_at` | Index `(email, purpose, created_at)` |
| `auth_sessions` | Refresh token | `user_id`, `project_id`, `refresh_token_hash` (SHA-256), `expires_at`, `revoked_at`, `last_used_at` | `refresh_token_hash` unique |
| `projects` | Project | `code` (unique), `name`, `description`, `created_by`, `status`, `archived_at`, `deleted_at`, `deleted_by`, `runtime_mode` | `runtime_mode` NULL = chưa chọn, lọc như `OWN` |
| `roles` | Bảng tra cứu vai trò | `code` (PK), `name`, `description` | Seed: `ADMIN`, `MEMBER` |
| `responsibilities` | Bảng tra cứu trách nhiệm | `code` (PK), `name`, `requires_code` | Seed: `TESTCASE_CREATE`, `TESTCASE_REVIEW`, `TESTCASE_SELF_REVIEW` (cần `TESTCASE_REVIEW`) |
| `project_users` | Thành viên project | PK `(project_id, user_id)`, `role_code` (FK `roles`), `added_by` | |
| `project_user_responsibilities` | Trách nhiệm của thành viên | PK `(project_id, user_id, responsibility_code)`, `assigned_by`, `assigned_at` | FK `(project_id, user_id)` → `project_users`, cascade |
| `user_llm_credentials` | API key OpenAI của người dùng | `user_id` (unique), `api_key_encrypted` (Fernet), `key_hint`, `model`, `validated_at` | Một dòng mỗi user |

### 3.2 Dữ liệu CARLA và ODD

| Bảng | Mục đích | Cột quan trọng | Ràng buộc, index |
|---|---|---|---|
| `carla_catalog_snapshots` | Dữ liệu một map của một máy CARLA (catalog v1/v2) | `project_id` (NULL với `DEFAULT`), `source`, `worker_installation_id`, `carla_version`, `map_name`, `content_hash`, các cột `*_count`, `catalog` (JSONB, không có waypoint ở snapshot mới), `opendrive_xml` (snapshot cũ), `map_data_id`, `label`, `map_profile` | Unique `(project_id, content_hash)` `NULLS NOT DISTINCT`; index `(project_id, map_name, created_at)` |
| `carla_map_data` | Waypoint và OpenDRIVE nén gzip, dùng chung giữa snapshot cùng nội dung | `data_hash` (unique), `waypoints_gz`, `opendrive_gz` | |
| `odd_profiles` | Khai báo ODD của project | `project_id` (PK), `declaration` (JSONB `OddDeclaration`), `updated_by` | Một dòng mỗi project |

`worker_installation_id` không có khóa ngoại. Code ghi `bridges.id` của Bridge đã gửi catalog vào cột này. Snapshot của máy CARLA mặc định có `source = DEFAULT` và `worker_installation_id` trỏ tới Bridge có `is_shared = true` ([runtime/scope.py](../backend/app/modules/runtime/scope.py)).

### 3.3 Sinh kịch bản

| Bảng | Mục đích | Cột quan trọng | Ràng buộc, index |
|---|---|---|---|
| `builder_sessions` | Phiên sinh | `title`, `title_source` (`USER`/`AUTO`), `prompt`, `catalog_source`, `maps` (JSONB), `tag_names`, `target_count`, `status`, `succeeded_count`, `failed_count`, `errors` (JSONB), `generated_maps` (JSONB), `search_text`, `finished_at` | GIN `gin_trgm_ops` trên `search_text`; GIN `jsonb_path_ops` trên `generated_maps` |
| `scenario_generations` | Một kịch bản agent sinh ra | `prompt`, `catalog_snapshot_id`, `status`, `generation_mode` (ví dụ `agent_llm_scenario`), `model`, `result` (JSONB, không có XOSC), `xosc` (text), `xosc_sha256`, `accepted_test_case_id`, `request_hash`, `cache_hit` | Index `request_hash`; `(project_id, created_at)` |
| `agent_calls` | Mỗi lần gọi agent, kể cả lỗi và cache | `kind`, `status`, `error_code`, `generation_id`, `catalog_snapshot_id`, `generation_mode`, `from_form`, `cache_hit`, `llm_source`, `input_tokens`, `output_tokens`, `duration_ms` | Index `(project_id, created_at)` |

Giá trị chuỗi của `agent_calls`:

| Cột | Giá trị trong code |
|---|---|
| `kind` | `REFINE`, `GENERATE`, `PLAN` |
| `status` | `COMPLETED`, `REJECTED` (agent trả 422 hoặc case bị loại), `FAILED` (agent không trả lời) |
| `llm_source` | `user`, `system`, NULL (cache hoặc dòng cũ) |

### 3.4 Test case

| Bảng | Mục đích | Cột quan trọng | Ràng buộc, index |
|---|---|---|---|
| `test_cases` | Test case (không version) | `case_key` (`TC-000123`), `title`, `description`, `status`, `map_code`, `ego_vehicle_code`, `adversary_type`, `environment_code`, `danger_level`, `scenario_input` (JSONB), `xosc_artifact_id`, `xosc_sha256`, `catalog_snapshot_id`, `revision`, `config_sha256`, `created_by`, `last_edited_by`, `decided_by`, `decided_at`, `discarded_at`, `locked_at`, `archived_at`, `builder_session_id`, `builder_variant_no` | Unique `(project_id, case_key)`; index `(project_id, updated_at)`, `(project_id, status)`, `(project_id, map_code)`, `(project_id, danger_level)` |
| `test_case_decisions` | Mỗi lần duyệt/từ chối | `test_case_id`, `decision`, `revision`, `config_sha256`, `decided_by`, `undone_at` | Index `(project_id, created_at)` |
| `tags` | Tag của project (chữ thường) | `name` (≤ 120) | Unique `(project_id, name)` |
| `test_case_tags` | Nối test case – tag | PK `(test_case_id, tag_id)` | Cascade hai phía |
| `test_case_search_documents` | Văn bản và vector tìm kiếm | `test_case_id` (unique), `search_text`, `content_hash`, `embedding_status`, `embedding_model`, `embedding` `vector(768)`, `indexed_at`, `last_error` | HNSW (mục 5) |

`scenario_input` của test case do phiên sinh tạo chứa: `source = "AGENT"`, `generation_id`, `prompt`, `generation_mode`, `model`, `catalog`, `scenario_ir`, `form`, `grounding`, `validation` (có `carla.trace_artifact_id`), `threat_score`, `danger`, `warnings`, `test_spec` ([generation/router.py](../backend/app/modules/generation/router.py)).

### 3.5 Test suite và phiên chạy

| Bảng | Mục đích | Cột quan trọng | Ràng buộc, index |
|---|---|---|---|
| `test_suites` | Test suite | `name`, `description`, `created_by` | Unique `(project_id, name)` |
| `test_suite_items` | Test case trong suite | PK `(suite_id, test_case_id)`, `position`, `added_by` | Trigger `trg_suite_item_approved` |
| `test_suite_runs` | Phiên chạy | `suite_id` (NULL với phiên chạy trên Bridge), `requested_by`, `status`, `bridge_connection_id`, `bridge_id`, `target`, `ads`, `dispatched_at`, `accepted_at`, `total_jobs`, `completed_jobs`, `started_at`, `finished_at` | Index `(target, id)` (`idx_suite_runs_target`, tạo trong migration 0016) |
| `run_jobs` | Job: một test case trong một phiên chạy | `suite_run_id`, `test_case_id`, `status`, `idempotency_key`, `worker_id`, `attempt`, `max_attempts`, `queued_at`, `claimed_at`, `started_at`, `finished_at`, `error_code`, `error_message` | Unique `(project_id, idempotency_key)`; index `(status, queued_at)` |
| `run_results` | Kết quả của job | `run_job_id` (unique), `test_case_id`, `revision`, `config_sha256`, `xosc_sha256`, `verdict`, `metrics` (JSONB), `scenario_runner_exit_code`, `duration_ms` | |
| `run_result_artifacts` | Artifact của kết quả | PK `(run_result_id, artifact_id)`, `role` | |

`test_suite_runs.target`:

| Giá trị | Nghĩa |
|---|---|
| `SHARED` | Chạy trên máy CARLA mặc định; `bridge_id` = Bridge `is_shared`; `bridge_connection_id` NULL |
| `OWN` | Chạy trên CARLA của người dùng; `bridge_connection_id` và `bridge_id` có giá trị |
| NULL | Dòng cũ (phiên chạy theo suite trước khi endpoint bị gỡ) |

`idempotency_key`: `sim:<run_id>:case:<case_id>` (phiên chạy trên Bridge) hoặc `suite:<run_id>:case:<case_id>` (phiên chạy theo suite).

### 3.6 Bridge

| Bảng | Mục đích | Cột quan trọng | Ràng buộc, index |
|---|---|---|---|
| `bridges` | Một cài đặt Bridge (một máy CARLA) | `uid` (`BRG-…`), `token_hash` (SHA-256 device token), `name`, `hostname`, `os`, `bridge_version`, `carla_host`, `carla_port`, `carla_reachable`, `last_seen_at`, `online_since`, `revoked_at`, `is_shared` | `uid`, `token_hash` unique |
| `bridge_connections` | Liên kết Bridge – project | `uid` (`CONN-…`), `bridge_id`, `project_id`, `paired_by`, `paired_at`, `revoked_at` | Unique `(bridge_id, project_id)`; unique `project_id` khi `revoked_at IS NULL` (một project có tối đa một kết nối đang hoạt động) |
| `bridge_pair_codes` | Mã ghép nối 6 số | `code_hash` (HMAC-SHA256), `expires_at` (10 phút), `used_at`, `cancelled_at`, `connection_id` | Index `(code_hash, expires_at)` |

### 3.7 Artifact và audit

| Bảng | Mục đích | Cột quan trọng |
|---|---|---|
| `artifacts` | File lưu trong database | `kind`, `original_name`, `content_type`, `content` (`bytea`), `size_bytes` (≥ 0), `sha256`, `created_by`, `deleted_at`, `metadata` (JSONB) |
| `audit_logs` | Nhật ký thay đổi | Mục 7 |

## 4. Enum

Enum PostgreSQL (kiểu `CREATE TYPE`):

| Tên kiểu | Lớp Python | Giá trị |
|---|---|---|
| `account_status` | `AccountStatus` | `PENDING_REGISTRATION`, `ACTIVE`, `SUSPENDED`, `GUEST` |
| `email_code_purpose` | `EmailCodePurpose` | `REGISTER`, `RESET_PASSWORD` |
| `project_status` | `ProjectStatus` | `ACTIVE`, `SUSPENDED`, `ARCHIVED` |
| `runtime_mode` | `RuntimeMode` | `SHARED`, `OWN` |
| `test_case_status` | `TestCaseStatus` | `PENDING`, `APPROVED`, `REJECTED`, `DISCARDED` |
| `test_case_decision` | `TestCaseDecisionValue` | `APPROVED`, `REJECTED` |
| `danger_level` | `DangerLevel` | `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` |
| `catalog_source` | `CatalogSource` | `DEFAULT`, `WORKER`, `IMPORT` |
| `generation_status` | `GenerationStatus` | `COMPLETED`, `ACCEPTED` |
| `builder_session_status` | `BuilderSessionStatus` | `GENERATING`, `COMPLETED`, `PARTIAL`, `FAILED` |
| `embedding_status` | `EmbeddingStatus` | `PENDING`, `READY`, `FAILED` |
| `suite_run_status` | `SuiteRunStatus` | `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, `CANCELLED` |
| `run_job_status` | `RunJobStatus` | `QUEUED`, `CLAIMED`, `RUNNING`, `COMPLETED`, `FAILED`, `CANCELLED` |
| `run_verdict` | `RunVerdict` | `PASS`, `FAIL`, `ERROR`, `INVALID` |
| `artifact_kind` | `ArtifactKind` | `XOSC`, `RUN_LOG`, `SCREENSHOT`, `REPORT`, `SUITE_EXPORT`, `OTHER`, `TRACE` |
| `result_artifact_role` | `ResultArtifactRole` | `LOG`, `SCREENSHOT`, `REPORT`, `OTHER`, `TRACE` |

`RoleCode` và `ResponsibilityCode` lưu dạng `VARCHAR(32)` (`native_enum=False`) và có khóa ngoại tới `roles.code`, `responsibilities.code`.

### 4.1 Nghĩa của giá trị

`DangerLevel` (mức độ khó, tính từ `t_avail` trong agent):

| Giá trị | Tên hiển thị |
|---|---|
| `LOW` | Trung bình |
| `MEDIUM` | Khó |
| `HIGH` | Rất khó |
| `CRITICAL` | Vượt người lái |

`RunVerdict` (phán quyết):

| Giá trị | Tên hiển thị | Nghĩa |
|---|---|---|
| `PASS` | Xử lý được | Ego không va chạm |
| `FAIL` | Không xử lý được | Va chạm đầu tiên của ego là với tác nhân gây sự cố |
| `INVALID` | Không hợp lệ | Phiên chạy không kiểm thử được tình huống: ego va chạm vật khác trước tác nhân gây sự cố, hoặc kịch bản kết thúc trước khi sự cố bắt đầu (`judge` trong [runner.py](../bridge/scenario_forge_bridge/runner.py)) |
| `ERROR` | Lỗi | Phiên chạy gặp lỗi thực thi |

Quy tắc phán quyết chi tiết: [07](07-bridge-va-chay-kich-ban.md).

## 5. pgvector và tìm kiếm

| Mục | Giá trị | Nguồn |
|---|---|---|
| Extension | `CREATE EXTENSION IF NOT EXISTS vector` | migration `0001_baseline` |
| Cột | `test_case_search_documents.embedding vector(768)`, deferred khi load ORM | `models.py` |
| Index | `idx_tc_search_embedding_hnsw`: HNSW, `vector_cosine_ops`, chỉ dòng `embedding_status = 'READY'` | `models.py`, `0001_baseline` |
| Số chiều | `EMBEDDING_DIM` PHẢI là 768; giá trị khác làm Backend dừng khi đọc config | [config.py](../backend/app/shared/config.py) |
| Model | `EMBEDDING_MODEL` (mặc định `text-embedding-3-small`), gọi OpenAI với `dimensions = 768` | [embedding.py](../backend/app/modules/search/embedding.py) |
| Khoảng cách | `1 - cosine_distance` = độ tương đồng | [library.py](../backend/app/modules/search/library.py) |

Vòng đời một tài liệu tìm kiếm:

1. Tạo test case hoặc `PATCH` test case: Backend ghi `search_text` (tiêu đề, mô tả, map, xe, tác nhân, môi trường, mức độ khó, tag, mô tả `scenario_ir`, từ tiếng Việt). Nội dung đổi (`content_hash` khác): `embedding_status = PENDING`.
2. `embedding_loop` lấy dòng `PENDING` (hoặc `READY` với `embedding_model` khác model hiện tại) của test case `APPROVED`, khóa bằng `FOR UPDATE SKIP LOCKED`.
3. Thành công: lưu `embedding`, `embedding_model`, `indexed_at`, `READY`. Lỗi 4xx (trừ 429): `FAILED`, lưu `last_error`. Lỗi tạm thời: giữ `PENDING`.

Index khác cho tìm kiếm:

| Index | Bảng | Kiểu | Dùng cho |
|---|---|---|---|
| `idx_builder_session_search_trgm` | `builder_sessions.search_text` | GIN `gin_trgm_ops` | Tìm chuỗi con trong danh sách phiên sinh |
| `idx_builder_session_generated_maps` | `builder_sessions.generated_maps` | GIN `jsonb_path_ops` | Lọc `generated_maps @> '[{"map_code": …}]'` |

`builder_sessions.search_text` = `normalize("#id title prompt map tag")`: chữ thường, bỏ dấu tiếng Việt, chỉ còn `[a-z0-9 ]`.

## 6. Artifact

File lưu trong `artifacts.content` (`bytea`). Backend không dùng object storage.

| `kind` | Ai ghi | Nội dung | Liên kết |
|---|---|---|---|
| `XOSC` | Tạo test case từ phiên sinh; `POST /test-cases/{id}/xosc` | File `.xosc` | `test_cases.xosc_artifact_id`, `xosc_sha256` |
| `TRACE` (kiểm tra khi sinh) | `POST /internal/agent/scenario-generations` | `trace.json` nén gzip của lần chạy ego không phản ứng; `metadata.source = "validation"`, `metadata.xosc_sha256` | `scenario_input.validation.carla.trace_artifact_id` |
| `TRACE` (phiên chạy) | `POST /bridge/runs/{run_id}/cases/{test_case_id}/trace` | `trace.json` nén gzip; `metadata.bridge_uid` | `run_result_artifacts` với `role = TRACE` |
| `RUN_LOG`, `SCREENSHOT`, `REPORT`, `SUITE_EXPORT`, `OTHER` | Không có code nào ghi | — | — |

- Trace kiểm tra khi sinh chỉ dùng được khi `metadata.xosc_sha256` bằng `test_cases.xosc_sha256`. Thay XOSC thì `GET /test-cases/{id}/validation-trace` trả 404.
- Trace gửi lại cho cùng kết quả: Backend ghi đè `content` khi `sha256` khác; không tạo artifact mới.
- Thay XOSC tạo artifact mới. Backend không xóa artifact cũ.
- Giới hạn: XOSC ≤ `MAX_XOSC_SIZE_BYTES` (10 MiB); trace ≤ `MAX_TRACE_BYTES` (20 MiB); trace kiểm tra khi sinh ≤ 4.000.000 byte nén và 64.000.000 byte giải nén ([validation_trace.py](../backend/app/modules/generation/validation_trace.py)).
- `GET /artifacts/{id}/download` trả 404 khi `deleted_at` có giá trị. INFERENCE: Không có code nào đặt `artifacts.deleted_at`.

## 7. Audit log

| Cột | Ý nghĩa |
|---|---|
| `project_id` | NULL với sự kiện của user (mật khẩu, API key LLM, khách) và sự kiện hệ thống |
| `actor_user_id` | NULL với sự kiện do Bridge hoặc hệ thống tạo |
| `action`, `entity_type`, `entity_id` | Hành động và đối tượng |
| `entity_version_id` | Không caller nào truyền giá trị (luôn NULL) |
| `request_id` | `X-Request-ID` của request (≤ 64 ký tự) |
| `ip` (INET), `user_agent` | Không có code nào ghi (luôn NULL) |
| `before_data`, `after_data` | JSONB: giá trị trước và sau |
| `created_at` | Thời điểm ghi |

Index: `(project_id, entity_type, entity_id, created_at)`, `(project_id, actor_user_id, created_at)`.

Giá trị `action` trong code:

| Nhóm | `action` |
|---|---|
| Tài khoản | `USER_REGISTERED`, `PASSWORD_RESET`, `PASSWORD_CHANGED`, `GUEST_CREATED`, `GUEST_CLAIMED`, `GUEST_EXPIRED`, `USER_LLM_SETTINGS_SAVED`, `USER_LLM_SETTINGS_DELETED` |
| Project | `PROJECT_CREATED`, `PROJECT_UPDATED`, `PROJECT_DELETED`, `PROJECT_RUNTIME_MODE_CHANGED`, `PROJECT_USER_ADDED`, `PROJECT_USER_LEFT`, `PROJECT_USER_REMOVED`, `PROJECT_USER_ROLE_CHANGED`, `PROJECT_USER_RESPONSIBILITIES_CHANGED`, `ODD_UPDATED` |
| Sinh kịch bản | `BUILDER_SESSION_CREATED`, `SCENARIO_GENERATED`, `SCENARIO_GENERATION_SAVED`, `CATALOG_SNAPSHOT_INGESTED` |
| Test case | `TEST_CASE_CREATED`, `TEST_CASE_EDITED`, `TEST_CASE_XOSC_REPLACED`, `TEST_CASE_APPROVED`, `TEST_CASE_REJECTED`, `TEST_CASE_DECISION_UNDONE`, `TEST_CASE_DISCARDED`, `TEST_CASE_RESTORED`, `TEST_CASES_LOCKED` |
| Test suite | `SUITE_CREATED`, `SUITE_UPDATED`, `SUITE_DELETED`, `SUITE_ITEM_ADDED`, `SUITE_ITEM_REMOVED`, `SUITE_ITEMS_REORDERED`; dòng cũ còn `SUITE_RUN_REQUESTED`, `SUITE_EXPORT_REQUESTED` |
| Phiên chạy | `SIMULATOR_RUN_REQUESTED`, `SIMULATOR_RUN_ACCEPTED`, `RUN_JOB_COMPLETED`, `RUN_JOB_FAILED`; dòng cũ còn `RUN_JOB_CANCELLED` |
| Bridge | `bridge.pair`, `bridge.unpair`, `bridge.shared.register`, `bridge.shared.rotate` |

Nhóm Bridge dùng chữ thường và `entity_type` `bridge_connection` hoặc `bridge`. Nhóm khác dùng chữ hoa.

## 8. Trigger

Trigger `trg_suite_item_approved` (`BEFORE INSERT ON test_suite_items`) gọi hàm `enforce_approved_suite_item()`. Hàm này từ chối dòng mới khi test case không cùng project hoặc không ở `APPROVED`. Migration `0007_flat_test_cases` tạo lại trigger cho bảng `test_cases`.

## 9. Migration

Alembic đọc `DATABASE_URL` và bỏ `+asyncpg` ([env.py](../backend/migrations/env.py)). Mỗi file trong `migrations/versions/`:

| Revision | Thay đổi |
|---|---|
| `0001_baseline` | Tạo toàn bộ schema ban đầu (có `test_case_versions`, `review_requests`, `review_comments`), bật `vector`, seed `roles` và `responsibilities`, tạo trigger `trg_suite_item_approved`. |
| `0002_carla_catalog` | Thêm `carla_catalog_snapshots`, `scenario_generations` và cột `test_case_versions.catalog_snapshot_id`. |
| `0003_odd_profile` | Thêm `odd_profiles` và cột `carla_catalog_snapshots.map_profile`. |
| `0004_agent_calls` | Thêm `agent_calls` và cột `scenario_generations.request_hash`, `cache_hit`. |
| `0005_builder_sessions` | Thêm `builder_sessions` và cột `builder_session_id`, `builder_variant_no` cho test case. |
| `0006_bridges` | Thêm `bridges`, `bridge_connections`, `bridge_pair_codes`. |
| `0007_flat_test_cases` | Đổi `test_case_versions` thành `test_cases` (bỏ version), chuyển review request đã quyết thành `test_case_decisions`, xóa `review_requests`/`review_comments`, khóa test case đã có job. |
| `0008_bridge_runs` | Cho `test_suite_runs.suite_id` nhận NULL, thêm `bridge_connection_id`, `dispatched_at`, `accepted_at` và `bridges.online_since`. |
| `0009_catalog_opendrive` | Thêm cột `carla_catalog_snapshots.opendrive_xml`. |
| `0010_carla_map_data` | Thêm `carla_map_data` (waypoint, OpenDRIVE nén) và cột `carla_catalog_snapshots.map_data_id`. |
| `0011_one_bridge_per_project` | Thu hồi kết nối thừa (giữ kết nối mới nhất) và thêm unique index một kết nối đang hoạt động mỗi project. |
| `0012_run_ads` | Thêm cột `test_suite_runs.ads`. |
| `0013_builder_session_search` | Bật `pg_trgm`, thêm `builder_sessions.search_text` (điền bằng Python) và index GIN. |
| `0014_builder_generated_maps` | Thêm `builder_sessions.generated_maps`, điền cho phiên đã xong, thay index GIN trên `maps` bằng index trên `generated_maps`. |
| `0015_email_codes` | Thêm enum `email_code_purpose` và bảng `email_codes`. |
| `0016_shared_runtime` | Thêm `projects.runtime_mode`, `bridges.is_shared`, `test_suite_runs.target`, `bridge_id`, index `idx_suite_runs_target` và giá trị enum `TRACE` cho `artifact_kind`, `result_artifact_role`. |
| `0017_user_llm_credentials` | Thêm `user_llm_credentials` và cột `agent_calls.llm_source`. |
| `0018_guest_accounts` | Thêm giá trị `GUEST` vào enum `account_status`. |
| `0019_invalid_verdict` | Thêm giá trị `INVALID` vào enum `run_verdict`. |
| `0020_agent_generation_mode` | Đổi `generation_mode` `agent2_*` thành `agent_*` trong `scenario_generations`, `agent_calls` và `test_cases.scenario_input`. `audit_logs` giữ giá trị đã ghi. |

Ghi chú:

- Migration `0016`, `0018`, `0019` chạy `ALTER TYPE … ADD VALUE` trong `autocommit_block()`. PostgreSQL không xóa được giá trị enum. Downgrade `0018` đổi `GUEST` thành `SUSPENDED`; downgrade `0019` đổi `INVALID` thành `ERROR`.
- `0013` và `0014` chứa bản sao cố định của `session_search_text`. Đổi hàm trong `builder/service.py` không đổi dữ liệu cũ.
- `0007` chứa bản sao cố định của `config_sha256`.
- Chuỗi migration cũ `0001`–`0007` nằm trong `migrations/legacy/`. `legacy_bridge.py` chuyển database ở revision `0007_roles_responsibilities` hoặc `0006_suite_item_trigger` sang `0001_baseline`. Database ở revision cũ hơn bị từ chối. Cầu nối chỉ chạy ở chế độ online.

Quy trình thêm migration ([backend/README.md](../backend/README.md), docstring `0001_baseline`):

1. Sửa model trong `models.py`.
2. Chạy `alembic revision --autogenerate -m "…"` và đọc lại file sinh ra.
3. Viết tay extension, trigger, function, seed và `ALTER TYPE … ADD VALUE` (autogenerate không sinh các lệnh này).
4. Chạy `alembic upgrade head`, rồi `alembic check` (PHẢI báo không còn thay đổi).

Lệnh chạy migration khi deploy: [09](09-van-hanh.md).

## 10. UNKNOWN

- UNKNOWN: `test_cases.archived_at` có trong bộ lọc nhưng không có code nào đặt giá trị.
- UNKNOWN: `projects.status` khác `ACTIVE` (`SUSPENDED`, `ARCHIVED`) và `projects.archived_at`: không có API nào đặt giá trị.
- UNKNOWN: `run_jobs.max_attempts` (mặc định 3) không được đọc trong code.
