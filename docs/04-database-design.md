# 04 — Thiết kế cơ sở dữ liệu

PostgreSQL 17 + pgvector (`pgvector/pgvector:pg17` trong `docker-compose.yml`, profile `local-db`). Extension: `vector` (0001), `pg_trgm` (0013).

- Model SQLAlchemy: `backend/app/shared/infrastructure/models.py` (một file duy nhất, mọi bảng).
- Migration Alembic: `backend/migrations/versions/`. Chuỗi cũ nằm ở `backend/migrations/legacy/`; DB tạo bằng chuỗi cũ được chuyển sang `0001_baseline` qua `backend/migrations/legacy_bridge.py`.
- Không có MinIO, Redis, worker queue riêng. File (XOSC, log, trace) lưu trong bảng `artifacts` (`bytea`).
- Mọi bảng dữ liệu nghiệp vụ có `project_id` → `projects.id` `ON DELETE CASCADE`.
- `id` = `BIGINT` tự tăng; `created_at`/`updated_at` = `timestamptz`, `server_default now()`.

## ERD (bảng chính)

```mermaid
erDiagram
    users ||--o{ project_users : member
    projects ||--o{ project_users : has
    project_users ||--o{ project_user_responsibilities : holds
    users ||--o{ auth_sessions : owns
    users ||--o| user_llm_credentials : key

    projects ||--o{ test_cases : owns
    test_cases ||--o{ test_case_decisions : reviewed
    test_cases ||--o| test_case_search_documents : indexed
    test_cases }o--o{ tags : test_case_tags
    artifacts ||--o{ test_cases : xosc
    carla_catalog_snapshots ||--o{ test_cases : grounded_on
    builder_sessions ||--o{ test_cases : generated
    carla_map_data ||--o{ carla_catalog_snapshots : map_data

    projects ||--o{ scenario_generations : owns
    scenario_generations ||--o{ agent_calls : logged

    test_suites ||--o{ test_suite_items : contains
    test_cases ||--o{ test_suite_items : in
    test_suites ||--o{ test_suite_runs : runs
    test_suite_runs ||--o{ run_jobs : jobs
    test_cases ||--o{ run_jobs : runs
    run_jobs ||--o| run_results : result
    run_results ||--o{ run_result_artifacts : has
    artifacts ||--o{ run_result_artifacts : stored

    bridges ||--o{ bridge_connections : serves
    projects ||--o{ bridge_connections : paired
    bridge_connections ||--o{ test_suite_runs : executes
    bridges ||--o{ test_suite_runs : shared_runs
    projects ||--o{ bridge_pair_codes : otp
```

## 1. Identity & phân quyền

| Bảng | Cột chính | Ràng buộc / ghi chú |
|---|---|---|
| `users` | `email`, `password_hash` (nullable), `display_name`, `account_status` | `email` unique. Enum `account_status`: `PENDING_REGISTRATION` / `ACTIVE` / `SUSPENDED`. |
| `email_codes` | `email`, `purpose`, `code_hash`, `payload`, `attempts`, `expires_at`, `consumed_at` | Mã 6 số cho đăng ký / quên mật khẩu. `code_hash` = HMAC (khóa `JWT_SECRET`). Enum `email_code_purpose`: `REGISTER` / `RESET_PASSWORD`. Index `(email, purpose, created_at)`. |
| `auth_sessions` | `user_id`, `project_id` (nullable), `refresh_token_hash`, `expires_at`, `revoked_at`, `last_used_at` | `refresh_token_hash` unique. |
| `roles` | `code` (PK), `name` | Seed trong 0001. Giá trị dùng: `ADMIN`, `MEMBER`. |
| `responsibilities` | `code` (PK), `name`, `requires_code` → `responsibilities.code` | Seed trong 0001: `TESTCASE_CREATE`, `TESTCASE_REVIEW`, `TESTCASE_SELF_REVIEW` (cần `TESTCASE_REVIEW`). |
| `project_users` | PK `(project_id, user_id)`, `role_code` → `roles.code`, `added_by` | Vai trò trong project. |
| `project_user_responsibilities` | PK `(project_id, user_id, responsibility_code)`, `assigned_by`, `assigned_at` | FK ghép → `project_users` `CASCADE`. |
| `user_llm_credentials` | `user_id` (unique), `api_key_encrypted` (Fernet), `key_hint`, `model`, `validated_at` | Key OpenAI riêng của user, xem [23](23-user-llm-key.md). |

Quyền tính từ vai trò + trách nhiệm: `backend/app/shared/domain/policies.py`, xem [06](06-auth-rbac-approval.md).

## 2. Project

| Bảng | Cột chính | Ràng buộc / ghi chú |
|---|---|---|
| `projects` | `code` (unique), `name`, `description`, `created_by`, `status`, `archived_at`, `deleted_at`, `deleted_by`, `runtime_mode` | Enum `project_status`: `ACTIVE` / `SUSPENDED` / `ARCHIVED`. Xoá mềm (`deleted_at`). `runtime_mode`: `NULL` / `SHARED` / `OWN` ([22](22-shared-runtime.md)). |
| `odd_profiles` | PK `project_id`, `declaration` (JSONB), `updated_by` | Khai báo ODD của project. |
| `audit_logs` | `project_id` (nullable), `actor_user_id`, `action`, `entity_type`, `entity_id`, `entity_version_id`, `request_id`, `ip` (INET), `user_agent`, `before_data`, `after_data` | Index `(project_id, entity_type, entity_id, created_at)`, `(project_id, actor_user_id, created_at)`. |

## 3. Test case (phẳng, không version)

Từ 0007: `test_case_versions` đổi tên thành `test_cases`; bỏ version và review request. Xem [20](20-kich-ban-khong-version.md).

| Bảng | Cột chính | Ràng buộc / ghi chú |
|---|---|---|
| `test_cases` | `case_key`, `title`, `description`, `status`, `map_code`, `ego_vehicle_code`, `adversary_type`, `environment_code`, `danger_level`, `scenario_input` (JSONB), `xosc_artifact_id`, `xosc_sha256`, `catalog_snapshot_id`, `revision`, `config_sha256`, `created_by`, `last_edited_*`, `decided_*`, `discarded_at`, `locked_at`, `archived_at`, `builder_session_id`, `builder_variant_no` | Unique `(project_id, case_key)`. Index `(project_id, updated_at\|status\|map_code\|danger_level)`. Enum `test_case_status`: `PENDING` / `APPROVED` / `REJECTED` / `DISCARDED`. Enum `danger_level`: `LOW` / `MEDIUM` / `HIGH` / `CRITICAL`. `revision` tăng mỗi lần sửa. `locked_at` đặt khi case vào run lần đầu → chỉ đọc. `builder_session_id` `ON DELETE SET NULL`. |
| `test_case_decisions` | `test_case_id`, `decision`, `revision`, `config_sha256`, `decided_by`, `undone_at` | Một dòng mỗi lần duyệt/từ chối. Enum `test_case_decision`: `APPROVED` / `REJECTED`. |
| `tags` | `name` | Unique `(project_id, name)`. |
| `test_case_tags` | PK `(test_case_id, tag_id)` | Bảng nối, `CASCADE` hai phía. |
| `test_case_search_documents` | `test_case_id` (unique), `search_text`, `embedding_model`, `embedding_status`, `content_hash`, `indexed_at`, `last_error`, `embedding vector(768)` | Index HNSW `vector_cosine_ops` trên `embedding`, chỉ khi `embedding_status = 'READY'`. Enum `embedding_status`: `PENDING` / `READY` / `FAILED`. Xem [13](13-rag-search-filter.md). |

## 4. CARLA catalog, ODD, Agent

| Bảng | Cột chính | Ràng buộc / ghi chú |
|---|---|---|
| `carla_catalog_snapshots` | `project_id` (nullable), `source`, `worker_installation_id` (không FK), `carla_version`, `map_name`, `content_hash`, các `*_count`, `catalog` (JSONB, deferred), `opendrive_xml` (cũ), `map_data_id`, `label`, `created_by`, `map_profile` (JSONB) | Unique `(project_id, content_hash)` `NULLS NOT DISTINCT`. Enum `catalog_source`: `DEFAULT` / `WORKER` / `IMPORT`. Snapshot của shared bridge là `DEFAULT`. |
| `carla_map_data` | `data_hash` (unique), `waypoints_gz`, `opendrive_gz` (`bytea` gzip) | Waypoint + OpenDRIVE dùng chung giữa các snapshot cùng nội dung. |
| `scenario_generations` | `prompt`, `catalog_snapshot_id`, `status`, `generation_mode`, `model`, `result` (JSONB), `xosc` (deferred), `xosc_sha256`, `accepted_test_case_id`, `accepted_at`, `request_hash`, `cache_hit` | Enum `generation_status`: `COMPLETED` / `ACCEPTED`. `request_hash` dùng cache kết quả. |
| `builder_sessions` | `title`, `title_source` (`USER`/`AUTO`), `prompt`, `catalog_source`, `maps` (JSONB), `tag_names`, `target_count`, `status`, `succeeded_count`, `failed_count`, `errors`, `generated_maps`, `search_text`, `finished_at` | Enum `builder_session_status`: `GENERATING` / `COMPLETED` / `PARTIAL` / `FAILED`. Index GIN `gin_trgm_ops` trên `search_text`, GIN `jsonb_path_ops` trên `generated_maps`. |
| `agent_calls` | `user_id`, `kind` (`REFINE`/`GENERATE`), `status` (`COMPLETED`/`REJECTED`/`FAILED`), `error_code`, `generation_id`, `catalog_snapshot_id`, `generation_mode`, `from_form`, `cache_hit`, `llm_source` (`user`/`system`), `input_tokens`, `output_tokens`, `duration_ms` | `kind`, `status` là `varchar`, không phải enum DB. FK `SET NULL`. |

## 5. Test suite & run

| Bảng | Cột chính | Ràng buộc / ghi chú |
|---|---|---|
| `test_suites` | `name`, `description`, `created_by` | Unique `(project_id, name)`. |
| `test_suite_items` | PK `(suite_id, test_case_id)`, `position`, `added_by`, `added_at` | |
| `test_suite_runs` | `suite_id` (nullable từ 0008), `requested_by`, `status`, `bridge_connection_id`, `bridge_id`, `target`, `ads`, `dispatched_at`, `accepted_at`, `total_jobs`, `completed_jobs`, `started_at`, `finished_at` | Enum `suite_run_status`: `QUEUED` / `RUNNING` / `COMPLETED` / `FAILED` / `CANCELLED`. `target` dùng enum `runtime_mode`; `NULL` = run cũ. Index `idx_suite_runs_target (target, id)` (chỉ có trong migration 0016). |
| `run_jobs` | `suite_run_id`, `test_case_id`, `status`, `idempotency_key`, `worker_id`, `attempt`, `max_attempts`, `queued_at`, `claimed_at`, `started_at`, `finished_at`, `error_code`, `error_message` | Unique `(project_id, idempotency_key)`. Index `(status, queued_at)`. Enum `run_job_status`: `QUEUED` / `CLAIMED` / `RUNNING` / `COMPLETED` / `FAILED` / `CANCELLED`. |
| `run_results` | `run_job_id` (unique), `test_case_id`, `revision`, `config_sha256`, `xosc_sha256`, `verdict`, `metrics` (JSONB), `scenario_runner_exit_code`, `duration_ms` | Enum `run_verdict`: `PASS` / `FAIL` / `ERROR`. |
| `run_result_artifacts` | PK `(run_result_id, artifact_id)`, `role` | Enum `result_artifact_role`: `LOG` / `SCREENSHOT` / `REPORT` / `OTHER` / `TRACE`. |
| `artifacts` | `kind`, `original_name`, `content_type`, `content` (`bytea`), `size_bytes`, `sha256`, `created_by`, `deleted_at`, `metadata` (JSONB) | Check `size_bytes >= 0`. Enum `artifact_kind`: `XOSC` / `RUN_LOG` / `SCREENSHOT` / `REPORT` / `SUITE_EXPORT` / `OTHER` / `TRACE`. `TRACE` = trace.v1 gzip cho Run Replay. |

## 6. Bridge

Xem [21](21-simulator-runner-bridge.md), [22](22-shared-runtime.md).

| Bảng | Cột chính | Ràng buộc / ghi chú |
|---|---|---|
| `bridges` | `uid` (unique), `token_hash` (unique, sha256 device token), `name`, `hostname`, `os`, `bridge_version`, `carla_host`, `carla_port`, `carla_reachable`, `last_seen_at`, `online_since`, `revoked_at`, `is_shared` | `is_shared = true`: máy CARLA mặc định, đăng ký bằng `python -m app.register_shared_bridge`. |
| `bridge_connections` | `uid` (unique), `bridge_id`, `project_id`, `paired_by`, `paired_at`, `revoked_at` | Unique `(bridge_id, project_id)`. Unique partial `(project_id) WHERE revoked_at IS NULL` → mỗi project tối đa một connection active (0011). |
| `bridge_pair_codes` | `project_id`, `created_by`, `code_hash` (HMAC-SHA256), `expires_at`, `used_at`, `cancelled_at`, `connection_id` | OTP 6 số. Index `(code_hash, expires_at)`. |

## 7. Danh sách migration

| # | Mục đích |
|---|---|
| `0001_baseline` | Toàn bộ schema sau redesign role/responsibility; thay chuỗi 0001–0007 cũ; tạo extension `vector`; seed `roles`, `responsibilities`. |
| `0002_carla_catalog` | `carla_catalog_snapshots`, `scenario_generations`, liên kết version → snapshot. |
| `0003_odd_profile` | `odd_profiles`, cột `map_profile` cho snapshot. |
| `0004_agent_calls` | `agent_calls`, cache key `request_hash` cho generation. |
| `0005_builder_sessions` | `builder_sessions`, liên kết test case → session. |
| `0006_bridges` | `bridges`, `bridge_connections`, `bridge_pair_codes`. |
| `0007_flat_test_cases` | Test case phẳng: bỏ version và review request; `test_case_versions` → `test_cases`. |
| `0008_bridge_runs` | Run do Bridge chạy: `test_suite_runs.suite_id` nullable, `bridge_connection_id`, `dispatched_at`, `accepted_at`; `bridges.online_since`. |
| `0009_catalog_opendrive` | `carla_catalog_snapshots.opendrive_xml` (catalog.v2). |
| `0010_carla_map_data` | `carla_map_data` (waypoint + OpenDRIVE gzip, dùng chung), `snapshots.map_data_id`. |
| `0011_one_bridge_per_project` | Unique partial index: một connection active mỗi project; revoke các connection thừa. |
| `0012_run_ads` | `test_suite_runs.ads`. |
| `0013_builder_session_search` | Extension `pg_trgm`, `builder_sessions.search_text` + index trigram. |
| `0014_builder_generated_maps` | `builder_sessions.generated_maps` + index GIN. |
| `0015_email_codes` | `email_codes`. |
| `0016_shared_runtime` | `projects.runtime_mode`, `bridges.is_shared`, `test_suite_runs.target`/`bridge_id`, trace Run Replay. |
| `0017_user_llm_credentials` | `user_llm_credentials`, `agent_calls.llm_source`. |

Thay đổi schema mới: sửa `models.py`, rồi `alembic revision --autogenerate -m "..."` và review file sinh ra.
