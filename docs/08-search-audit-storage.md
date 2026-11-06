# 08 — Search, Audit và lưu trữ artifact

Tất cả nằm trong PostgreSQL (+ pgvector). Không có MinIO, Redis hay worker riêng.

## 1. Search / filter test case

### Danh sách thư viện — `GET /projects/{pid}/test-cases` (quyền `testcase:read`)

Filter SQL (giá trị trong một filter OR, các filter AND):

| Tham số | Ghi chú |
|---|---|
| `map_code`, `adversary_type`, `environment_code`, `danger_level` | lặp được (`?map_code=Town03&map_code=Town05`) |
| `status` | lặp được; không truyền ⇒ ẩn `DISCARDED` (trừ `include_discarded=true`) |
| `approved_only` | = `status=APPROVED` (màn Test Suite) |
| `tag` | khớp mọi tag, không phân biệt hoa thường |
| `creator_id`, `builder_session_id` | |
| `decided_from` / `decided_to` | cửa sổ ngày duyệt; `decided_to` exclusive |
| `q`, `semantic` | xem dưới |
| `page`, `page_size` (≤ 200) | |

Luôn có: `project_id`, `archived_at IS NULL`, chỉ case của chế độ runtime đang bật ([22](22-shared-runtime.md)).

- `q` không có `semantic` → `ILIKE` trên `title`, `description`, `case_key`.
- `q` + `semantic=true` → `rank_library` (`backend/app/modules/search/library.py`) xếp hạng các dòng mà filter SQL để lại. Response thêm `retrieval_mode` (`hybrid` | `keyword`) và `matches[{case_id, score, semantic, keyword}]`. Frontend Test Suite gửi `semantic=true` khi ô tìm có chữ.

`GET /projects/{pid}/test-cases/facets?approved_only=` → giá trị filter thực sự có (`map_codes`, `adversary_types`, `environment_codes`, `tags`).

### Xếp hạng ngữ nghĩa (`rank_library`)

- `keyword` = tỉ lệ từ của prompt có trong `title + case_key + search_text` (bỏ dấu, bỏ từ 1 ký tự).
- `semantic` = `1 − cosine_distance` giữa vector prompt và `test_case_search_documents.embedding` (chỉ khi `embedding_status = READY`).
- Giữ case nếu `keyword ≥ 0.6` hoặc `semantic ≥ 0.46`.
- `score = 0.75·semantic + 0.25·keyword`; case chưa có vector → `score = keyword`.
- Không có provider / embed prompt lỗi → chỉ keyword, `retrieval_mode = keyword`.

### Embedding

- Bật khi `EMBEDDING_PROVIDER=openai` **và** key hệ thống bật (`system_llm_on`: `SYSTEM_LLM_ENABLED` + `OPENAI_API_KEY`). Key cá nhân không dùng cho embedding ([23](23-user-llm-key.md)).
- Model mặc định `text-embedding-3-small`, `EMBEDDING_DIM` bắt buộc `768` (cột `Vector(768)`, index HNSW `vector_cosine_ops` trên dòng `READY`).
- `search_text` dựng bởi `index_keyword_document` (`testcase/service.py`): title, description, map, ego, adversary, environment, danger, tags, dòng từ `scenario_input`, dòng tiếng Việt. `content_hash` đổi ⇒ `PENDING`.
- `embedding_loop` chạy trong process API: mỗi lô 32 document của case `APPROVED` chưa archive, `PENDING` hoặc `READY` với model khác. Lỗi tạm (mạng, 429, 5xx) → giữ `PENDING`, thử lại sau 60 s; lỗi 4xx → `FAILED` + `last_error`.
- Khởi động API: `refresh_search_documents` dựng lại `search_text` của case APPROVED (text không đổi giữ vector).

### Endpoint khác

- `POST /projects/{pid}/test-cases/search` — filter trong Python + điểm từ khoá đơn giản, `mode` ∈ `filter|keyword|semantic|hybrid`; không dùng vector, `semantic_fallback = true` khi mode semantic/hybrid mà không có provider.
- `POST /projects/{pid}/rag-search` — xem [13](13-rag-search-filter.md). Frontend có client `ragSearch`/`searchCases` (`lib/api.ts`) nhưng chưa màn hình nào gọi hai endpoint này.

## 2. Audit log

### Ghi

`record_audit(session, …)` (`backend/app/shared/infrastructure/audit.py`) thêm dòng `audit_logs` vào **cùng session/transaction** với thay đổi nghiệp vụ. `request_id` lấy từ middleware (`X-Request-ID` cắt 64 ký tự, hoặc sinh ngẫu nhiên).

Cột: `project_id` (null với sự kiện hệ thống), `actor_user_id` (null với sự kiện của Bridge/hệ thống), `action`, `entity_type`, `entity_id`, `entity_version_id`, `request_id`, `before_data`, `after_data`, `created_at`.

Chỉ ghi hành động làm thay đổi dữ liệu. Action hiện có trong code:

| Nhóm | Action |
|---|---|
| Tài khoản | `USER_REGISTERED`, `PASSWORD_CHANGED`, `PASSWORD_RESET`, `USER_LLM_SETTINGS_SAVED`, `USER_LLM_SETTINGS_DELETED` |
| Project | `PROJECT_CREATED`, `PROJECT_UPDATED`, `PROJECT_DELETED`, `PROJECT_USER_ADDED`, `PROJECT_USER_REMOVED`, `PROJECT_USER_LEFT`, `PROJECT_USER_ROLE_CHANGED`, `PROJECT_USER_RESPONSIBILITIES_CHANGED`, `PROJECT_RUNTIME_MODE_CHANGED`, `ODD_UPDATED` |
| Sinh / Builder | `SCENARIO_GENERATED`, `SCENARIO_GENERATION_SAVED`, `BUILDER_SESSION_CREATED` |
| Test case | `TEST_CASE_CREATED`, `TEST_CASE_EDITED`, `TEST_CASE_XOSC_REPLACED`, `TEST_CASE_APPROVED`, `TEST_CASE_REJECTED`, `TEST_CASE_DECISION_UNDONE`, `TEST_CASE_DISCARDED`, `TEST_CASE_RESTORED`, `TEST_CASES_LOCKED` |
| Test suite | `SUITE_CREATED`, `SUITE_UPDATED`, `SUITE_DELETED`, `SUITE_ITEM_ADDED`, `SUITE_ITEM_REMOVED`, `SUITE_ITEMS_REORDERED`, `SUITE_EXPORT_REQUESTED`, `SUITE_RUN_REQUESTED` |
| Chạy | `SIMULATOR_RUN_REQUESTED`, `SIMULATOR_RUN_ACCEPTED`, `RUN_JOB_COMPLETED`, `RUN_JOB_FAILED`, `RUN_JOB_CANCELLED` |
| Catalog / Bridge | `CATALOG_SNAPSHOT_INGESTED`, `bridge.pair`, `bridge.unpair`, `bridge.shared.register`, `bridge.shared.rotate` (`app/register_shared_bridge.py`, `project_id` null) |

Không ghi: đăng nhập, chọn project, thao tác chỉ đọc, tìm kiếm. API key không bao giờ vào audit ([23](23-user-llm-key.md)).

### Đọc — `GET /projects/{pid}/audit-logs` (quyền `audit:read`, chỉ ADMIN)

Query: `action`, `actor_user_id`, `entity_type`, `entity_id`, `from`, `to`, `page`, `page_size` (≤ 200). Mới nhất trước. Dòng cũ `PROJECT_SELECTED`, `USER_LOGIN_SUCCEEDED` bị ẩn.

Response thêm `actor_name`, `actor_email`, `entity_label` (USER, PROJECT, `TEST_CASE` = `case_key · title`, TEST_SUITE, TEST_SUITE_RUN, RUN_JOB qua test case của job).

## 3. Lưu trữ artifact (PostgreSQL)

Bảng `artifacts`: bytes nằm trong cột `content` (`LargeBinary`).

```text
id, project_id, kind, original_name, content_type, content, size_bytes, sha256,
created_by, deleted_at, metadata (JSONB), created_at
```

`kind`: `XOSC`, `RUN_LOG`, `SCREENSHOT`, `REPORT`, `SUITE_EXPORT`, `OTHER`, `TRACE`.

Nơi ghi trong code:

| Nguồn | Kind | Ghi chú |
|---|---|---|
| `store_xosc` (`testcase/service.py`) | `XOSC` | chỉ nhận `.xosc`, không rỗng; `sha256` tính trên bytes |
| Bridge gửi trace sau `job.completed` (`bridge/router.py`) | `TRACE` | gzip `trace.v1`, liên kết qua `run_result_artifacts` (role `TRACE`); gửi lại cùng hash không ghi đè |
| `store_validation_trace` (`generation/validation_trace.py`) | `TRACE` | trace xem trước khi kiểm tra XOSC, `metadata.xosc_sha256` |

Tải: `GET /projects/{pid}/artifacts/{id}/download` (quyền `testcase:read`) — trả bytes với `Content-Disposition` theo `original_name`; 404 nếu khác project hoặc `deleted_at` có giá trị.

Backup: dump PostgreSQL là đủ (artifact nằm trong DB). Triển khai: [09](09-docker-deployment.md).
