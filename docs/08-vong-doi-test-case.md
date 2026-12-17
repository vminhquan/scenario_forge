# 08 — Vòng đời test case

Tài liệu này mô tả quy tắc nghiệp vụ của test case: từ phiên sinh tới test case, duyệt, sửa, khóa, đưa vào chạy, lịch sử chạy và tìm kiếm.
Mỗi quy tắc dẫn tới hàm Backend kiểm tra quy tắc đó.

Nguồn code: [testcase/service.py](../backend/app/modules/testcase/service.py), [testcase/router.py](../backend/app/modules/testcase/router.py), [builder/](../backend/app/modules/builder), [policies.py](../backend/app/shared/domain/policies.py), [bridge/runs_router.py](../backend/app/modules/bridge/runs_router.py), [search/library.py](../backend/app/modules/search/library.py), [runtime/scope.py](../backend/app/modules/runtime/scope.py), [frontend/src/features](../frontend/src/features).

## 1. Luồng tổng quát

```mermaid
flowchart LR
  A[Phiên sinh<br/>POST /builder-sessions] --> B[agent sinh M case kế hoạch]
  B -->|case_done| C[Test case PENDING]
  B -->|case_failed| E[Lỗi trong phiên sinh]
  C -->|Phê duyệt| D[APPROVED]
  C -->|Không phê duyệt| R[REJECTED]
  C -->|Loại bỏ| X[DISCARDED]
  D --> S[Test Suite<br/>danh sách APPROVED]
  S -->|POST /simulator-runs| L[Khóa vĩnh viễn<br/>locked_at]
  L --> J[Job chạy trên CARLA]
  J --> V[Phán quyết<br/>PASS / FAIL / INVALID / ERROR]
  V --> H[Lịch sử chạy]
```

## 2. Từ phiên sinh tới test case

### 2.1. Đầu vào phiên sinh

Frontend gửi `BuilderSessionCreate` ([builder/schemas.py](../backend/app/modules/builder/schemas.py)) từ form "Bạn muốn kiểm thử tình huống nào?" ([composer.tsx](../frontend/src/features/agent-sessions/composer.tsx)).

| Trường | Ràng buộc Backend | Cách Frontend nhập |
|---|---|---|
| `title` | Tùy chọn, ≤ 290 ký tự | Ô "Tiêu đề" trong "Tùy chọn". Để trống thì agent đặt tiêu đề. |
| `description` | 3–3800 ký tự | Ô "Mô tả tình huống bạn muốn test…". |
| `ego_vehicle_code` | PHẢI có đúng một xe ego cho cả phiên | Ô "Xe ego" (bắt buộc). |
| `maps` | 1–20 bản đồ, không trùng | Ô "Bản đồ" (bắt buộc). |
| `maps[].adversary_types`, `maps[].environment_codes` | ≤ 50 giá trị; danh sách rỗng = agent tự chọn | Tab "Bản đồ", nhóm "Tác nhân", "Môi trường". |
| `maps[].catalog_snapshot_id` | Tùy chọn | Frontend ghim snapshot dùng để liệt kê lựa chọn. |
| `tag_names` | ≤ 20 thẻ | Ô "Thẻ (cách nhau bởi dấu phẩy)". |
| `difficulty_levels` | 1–4 giá trị `DangerLevel`, mặc định `["HIGH"]` | Checkbox "Trung bình", "Khó", "Rất khó", "Vượt người lái". Mặc định chỉ tích "Rất khó". Frontend KHÔNG cho bỏ tích mức cuối cùng. |
| `catalog_source` | `DEFAULT` hoặc `PROJECT` | Frontend tính từ chế độ chạy: SHARED → `DEFAULT`, còn lại → `PROJECT` (`catalogSourceFor()`). |

Form KHÔNG có ô nhập số lượng test case. Số test case M bằng số dòng bảng pairwise agent lập từ các yếu tố mô tả không nói rõ: họ kịch bản, thời tiết, ánh sáng, dải tốc độ và mức độ khó (`cases()` trong [agent/app/scenario/coverage.py](../agent/app/scenario/coverage.py), chi tiết ở [06](06-agent-sinh-kich-ban.md)).

### 2.2. Kiểm tra trước khi tạo phiên

`POST /builder-sessions` yêu cầu `testcase:create` ([builder/router.py](../backend/app/modules/builder/router.py)).

1. Backend gọi `resolve_llm()`. Không có key dùng được → `409 LLM_KEY_REQUIRED` và không tạo phiên.
2. Backend kiểm tra xe ego có trong dữ liệu CARLA của mọi bản đồ đã chọn (`check_ego_vehicles()`).
3. Backend lưu phiên với `status = GENERATING`, `target_count = 0`, rồi trả `202`.
4. Backend chạy phiên trong nền (`start_run()`). Frontend chuyển tới `/test-case-builder/{id}`.

### 2.3. Sự kiện từ agent

`run_session()` ([builder/service.py](../backend/app/modules/builder/service.py)) đọc luồng sự kiện của agent (`POST /v1/builder/run`).

| Sự kiện | Backend làm gì |
|---|---|
| `plan` | Đặt `target_count` = số case kế hoạch. Ghi `AgentCall` loại `PLAN`. |
| `rejected`, `failed` | Ghi lỗi `variant_no = 0` vào `errors` (câu hỏi của planner nối vào `message`). |
| `case_done` | `save_case()`: tạo test case `PENDING` qua `save_generation_as_case()`, tăng `succeeded_count`. |
| `case_failed` | Ghi lỗi của case vào `errors`, tăng `failed_count`. |

Test case sinh từ `case_done` có:

| Trường | Giá trị |
|---|---|
| `title` | Tiêu đề planner đặt cho case, hoặc tiêu đề phiên, kèm `(#n)`; thêm `· <map>` khi phiên có > 1 bản đồ (`case_title()`). |
| `description` | Mô tả của phiên. |
| `danger_level` | `generation.result.danger.level` do agent tính. Thiếu thì dùng `BUILDER_DANGER_LEVEL = "CRITICAL"`. |
| `tag_names` | Thẻ của phiên; phiên không có thẻ thì dùng thẻ agent gợi ý. |
| `builder_session_id`, `builder_variant_no` | Phiên và số thứ tự case trong phiên. |
| `case_key` | `TC-` + `id` 6 chữ số, ví dụ `TC-000042` (`create_test_case()`). |
| `revision` | `1` |

### 2.4. Trạng thái phiên sinh

`finish_session()` đặt trạng thái cuối khi luồng sự kiện kết thúc:

| Trạng thái | Điều kiện | Nhãn |
|---|---|---|
| `GENERATING` | Đang chạy | Đang sinh |
| `FAILED` | `succeeded_count == 0` | Sinh lỗi |
| `PARTIAL` | `0 < succeeded_count < target_count` | Hoàn tất một phần |
| `COMPLETED` | `succeeded_count >= target_count` | Hoàn tất |

Khi Backend khởi động lại, `fail_interrupted_sessions()` đặt mọi phiên còn `GENERATING` thành `FAILED`. Case đã lưu trước đó vẫn giữ. Frontend hiện case kế hoạch chưa có kết quả là "Phiên bị gián đoạn trước khi sinh xong biến thể này."

Frontend poll chi tiết phiên mỗi 4000 ms khi phiên còn `GENERATING` ([05](05-frontend.md)).

## 3. Trạng thái test case

Test case không có bản nháp và không có version. Test case tạo ra ở `PENDING` và được sửa tại chỗ.

```mermaid
stateDiagram-v2
  [*] --> PENDING: tạo (phiên sinh hoặc POST /test-cases)
  PENDING --> APPROVED: Phê duyệt
  PENDING --> REJECTED: Không phê duyệt
  PENDING --> DISCARDED: Loại bỏ (người tạo)
  DISCARDED --> PENDING: Khôi phục (người tạo)
  APPROVED --> PENDING: Hoàn tác / Sửa
  REJECTED --> PENDING: Hoàn tác / Sửa
  PENDING --> PENDING: Sửa (revision + 1)
  APPROVED --> APPROVED: Đưa vào phiên chạy (locked_at, khóa vĩnh viễn)
```

### 3.1. Bảng chuyển trạng thái

| Thao tác | Endpoint | Quyền route | Điều kiện trong service | Kết quả |
|---|---|---|---|---|
| Phê duyệt / Không phê duyệt | `POST /test-cases/{id}/decision` | `review:decide` | `status = PENDING` (`ensure_pending`). Người duyệt không phải người tạo hoặc người sửa gần nhất, trừ khi có `review:decide_own` (`ensure_can_decide`). `expected_revision` (nếu gửi) PHẢI bằng `revision`. | `APPROVED` / `REJECTED`; thêm một dòng `test_case_decisions` ghi `revision`, `config_sha256`. |
| Duyệt hàng loạt | `POST /test-cases/batch/decision` | `review:decide` | Như trên, từng case trong transaction riêng. Case lỗi không chặn case khác. | `results[]` có `status` hoặc `error`. |
| Hoàn tác quyết định | `POST /test-cases/{id}/decision/undo` | `review:decide` | Quyết định mới nhất chưa hoàn tác PHẢI của chính người gọi. `status` và `revision` chưa đổi từ lúc quyết định. Test case chưa bị khóa. | `PENDING`; dòng quyết định có `undone_at`. |
| Loại bỏ | `POST /test-cases/{id}/discard` | đăng nhập | `testcase:discard`, người gọi là người tạo, chưa khóa, `status = PENDING`. | `DISCARDED`, `discarded_at`. |
| Loại bỏ hàng loạt | `POST /test-cases/batch/discard` | `testcase:discard` | Như trên, từng case. | `results[]`. |
| Khôi phục | `POST /test-cases/{id}/restore` | đăng nhập | `testcase:discard`, người gọi là người tạo, chưa khóa, `status = DISCARDED`. | `PENDING`. |
| Sửa | `PATCH /test-cases/{id}` | đăng nhập | `testcase:edit`, chưa khóa, `status ≠ DISCARDED`, `expected_revision = revision`. | `PENDING`, `revision + 1` (xem mục 4). |
| Thay `.xosc` | `POST /test-cases/{id}/xosc` | đăng nhập | Như "Sửa". File PHẢI có đuôi `.xosc`, không rỗng, ≤ `max_xosc_size_bytes` = 10 MiB. | `PENDING`, `revision + 1`. |
| Đưa vào phiên chạy | `POST /simulator-runs` | `suite:run` | `status = APPROVED` và có `.xosc` (xem mục 6). | Đặt `locked_at` nếu chưa có. |

Nguồn: [testcase/service.py](../backend/app/modules/testcase/service.py), [policies.py](../backend/app/shared/domain/policies.py).

### 3.2. Ai làm được gì

| Thao tác | `TESTCASE_CREATE` | `TESTCASE_REVIEW` | `TESTCASE_REVIEW` + `TESTCASE_SELF_REVIEW` | Không nhiệm vụ |
|---|---|---|---|---|
| Tạo phiên sinh | Có | Không | Không | Không |
| Sửa test case | Có | Có | Có | Không |
| Loại bỏ / Khôi phục | Chỉ test case mình tạo | Không | Không | Không |
| Duyệt test case người khác | Không | Có | Có | Không |
| Duyệt test case mình tạo hoặc sửa gần nhất | Không | Không | Có | Không |
| Đưa vào phiên chạy, xem kết quả | Có | Có | Có | Có |

"Mình tạo hoặc sửa gần nhất" theo `is_own_case()`: `actor_id` bằng `created_by` hoặc `last_edited_by`. Người sửa một test case KHÔNG ĐƯỢC tự duyệt bản sửa đó nếu thiếu `review:decide_own`.

Backend trả danh sách thao tác hợp lệ cho người gọi trong `TestCase.can` (`actions_for()`). Frontend chỉ hiện nút có trong danh sách này. Khi test case `PENDING` mà người xem không có `decide`, Frontend hiện "Bạn không thể tự duyệt test case mình tạo hoặc sửa gần nhất." (khi `can` không rỗng) hoặc "Bạn chỉ có quyền xem." (khi `can` rỗng).

## 4. Sửa test case

Sửa là ghi đè tại chỗ. Sửa KHÔNG gọi lại agent và KHÔNG tạo version mới.

| Quy tắc | Chi tiết | Nguồn |
|---|---|---|
| Trường sửa được | `title`, `description`, `map_code`, `ego_vehicle_code`, `adversary_type`, `environment_code`, `danger_level`, `scenario_input`, `tag_names`, file `.xosc` | `EDITABLE_FIELDS` |
| Trường bỏ trống | Trường gửi `null` hoặc không gửi thì giữ giá trị cũ. `description` rỗng thì xóa mô tả | `edit_test_case()` |
| Khóa lạc quan | Request PHẢI gửi `expected_revision`. Khác `revision` hiện tại → `409`, `error.code = CONFLICT`, `error.details.code = REVISION_CONFLICT`, kèm `error.details.current_revision`. | `_check_edit()` |
| Không có thay đổi | Dữ liệu sau bằng dữ liệu trước → không đổi `status`, không tăng `revision`. Frontend báo "Không có thay đổi nào." | `edit_test_case()` |
| Có thay đổi | `status = PENDING`, `revision + 1`, `last_edited_by/at` = người sửa, xóa `decided_by/at`, tính lại `config_sha256`, cập nhật tài liệu tìm kiếm. | `_back_to_pending()` |
| Quyết định cũ | Dòng trong `test_case_decisions` giữ nguyên. Trang chi tiết đánh dấu "trước khi sửa" khi `revision` của dòng khác `revision` hiện tại. | [console/screens.tsx](../frontend/src/features/console/screens.tsx) |
| `config_sha256` | SHA-256 của title, description, metadata, `scenario_input`, `xosc_sha256` và thẻ đã sắp xếp. | `config_sha256()` |

Frontend lưu form "Sửa test case" theo thứ tự: `PATCH /test-cases/{id}`, rồi `POST /test-cases/{id}/xosc` với `revision` mới (nếu người dùng chọn file).

## 5. Khóa test case

| Câu hỏi | Trả lời từ code |
|---|---|
| Khi nào khóa? | Khi test case được đưa vào một phiên chạy: `lock_for_run()` đặt `locked_at` cho test case `APPROVED` chưa khóa. |
| Khóa bao lâu? | Vĩnh viễn. Không có endpoint nào xóa `locked_at`. |
| Khóa chặn gì? | Sửa, thay `.xosc`, loại bỏ, khôi phục, hoàn tác quyết định (`ensure_unlocked` → `409`, `error.details.code = TEST_CASE_LOCKED`). |
| Frontend báo gì? | "🔒 Đã đưa vào chạy mô phỏng lúc … — khóa chỉnh sửa." Hộp xác nhận chạy ghi "Test case đưa vào chạy sẽ bị khóa chỉnh sửa vĩnh viễn." |

Muốn đổi nội dung một test case đã khóa: tạo test case mới bằng phiên sinh mới. UNKNOWN: code không có chức năng nhân bản test case đã khóa.

## 6. Test Suite và đưa vào chạy

### 6.1. Test Suite trên Frontend

Màn hình "Test Suite" (`/projects/{id}/test-suite`) là danh sách mọi test case `APPROVED` của project trong chế độ chạy hiện tại (`GET /test-cases?approved_only=true`). Người dùng không tạo, không đặt tên Test Suite trên giao diện. Người dùng tích chọn test case rồi chạy.

Backend còn module bộ test có tên ([testsuite/router.py](../backend/app/modules/testsuite/router.py): `/test-suites`, `/test-suites/{id}/items`). Thêm test case vào bộ này PHẢI có `status = APPROVED` (`ensure_suite_eligible`). Frontend không gọi các endpoint này ([05](05-frontend.md)).

### 6.2. Phạm vi theo chế độ chạy

Danh sách test case, facet, tìm kiếm và danh sách phiên chạy chỉ trả dữ liệu của chế độ chạy hiện tại (`case_in_mode()` trong [runtime/scope.py](../backend/app/modules/runtime/scope.py)):

- SHARED: test case sinh từ snapshot do máy CARLA mặc định đồng bộ.
- OWN, hoặc project chưa chọn chế độ: các test case còn lại.

### 6.3. Tạo phiên chạy

`POST /simulator-runs` ([runs_router.py](../backend/app/modules/bridge/runs_router.py)), quyền `suite:run`.

| Kiểm tra | Chế độ | Lỗi khi sai |
|---|---|---|
| Hệ thống có máy CARLA mặc định | SHARED | `409` "Hệ thống chưa có máy CARLA mặc định" |
| Số test case ≤ `shared_run_max_cases` = 10 | SHARED | `422` |
| Số phiên chạy của người gọi trong 1 giờ < `shared_runs_per_user_per_hour` = 5 | SHARED | `429 RATE_LIMITED` |
| ADS có cờ `shared` | SHARED | `422` |
| Có `connection_uid` và `ads` | OWN | `422` "Chọn Bridge để chạy" / "Chọn ADS điều khiển xe ego" |
| Mọi test case thuộc chế độ hiện tại | cả hai | `422 CASE_NOT_IN_RUNTIME_MODE` |
| Còn ít nhất một test case chạy được | cả hai | `409` "Không có test case nào chạy được (cần Đã phê duyệt và có tệp .xosc)" |

Test case bị bỏ qua (`skipped`) với lý do `NOT_APPROVED`, `NOT_FOUND` hoặc `NO_XOSC`. Test case `NO_XOSC` không bị khóa. Backend tạo một job cho mỗi test case chạy được, sắp theo `map_code`. Hiện chỉ có ADS `simple` ("ADS Simple", `ADS_OPTIONS` trong [bridge/schemas.py](../backend/app/modules/bridge/schemas.py)).

Chi tiết gửi job xuống Bridge và chạy trên CARLA ở [07](07-bridge-va-chay-kich-ban.md).

## 7. Kết quả và lịch sử chạy

### 7.1. Phán quyết

| Phán quyết | Nhãn | Ý nghĩa theo `judge()` ([runner.py](../bridge/scenario_forge_bridge/runner.py)) |
|---|---|---|
| `PASS` | Xử lý được | Ego không va chạm. |
| `FAIL` | Không xử lý được | Va chạm đầu tiên của ego là với tác nhân gây sự cố. |
| `INVALID` | Không hợp lệ | Va chạm đầu tiên là với vật khác, hoặc kịch bản kết thúc trước khi sự cố bắt đầu. Lý do nằm trong `metrics.invalid_reason`. |
| `ERROR` | Lỗi (trong bảng job: "Lỗi kịch bản") | Lỗi khi chạy. Nguồn đặt `ERROR` ở [07](07-bridge-va-chay-kich-ban.md). |

Bộ đếm của phiên chạy: `passed`, `failed`, `invalid`, `errors`. `errors` = số phán quyết `ERROR` + số job `FAILED` (`run_views()` trong [runs_router.py](../backend/app/modules/bridge/runs_router.py)).

Bảng "Tỉ lệ xử lý được theo yếu tố" ([run-screens.tsx](../frontend/src/features/simulator-runs/run-screens.tsx)) chỉ tính job có phán quyết `PASS` hoặc `FAIL`. Tỉ lệ = số `PASS` / (số `PASS` + số `FAIL`) cho từng giá trị của: mức độ khó, hành vi (`behaviour`), thời tiết (`weather_preset`), ánh sáng (`lighting`), dải tốc độ (`speed_band`).

### 7.2. Lịch sử

| Lịch sử | Nguồn dữ liệu | Hiện ở |
|---|---|---|
| Lịch sử duyệt | `GET /test-cases/{id}/decisions` | Bảng "Lịch sử duyệt" trên trang chi tiết: quyết định, lần sửa, người duyệt, thời điểm, "đã hoàn tác". |
| Lịch sử chạy | `GET /simulator-runs/by-case/{id}` | Bảng "Lịch sử chạy" trên trang chi tiết: mỗi phiên chạy có test case, va chạm / TTC, kết quả, link "Xem preview". |
| Số lần chạy | Đếm trong `GET /simulator-runs` | Cột "Số lần chạy" trên Test Suite. |

INFERENCE: Frontend gọi `GET /simulator-runs` không truyền `limit`, Backend mặc định `limit = 100`. Cột "Số lần chạy" vì vậy chỉ đếm trong 100 phiên chạy mới nhất của project.

### 7.3. Audit

Backend ghi `audit_logs` cho mỗi thao tác: `TEST_CASE_CREATED`, `TEST_CASE_EDITED`, `TEST_CASE_XOSC_REPLACED`, `TEST_CASE_APPROVED`, `TEST_CASE_REJECTED`, `TEST_CASE_DECISION_UNDONE`, `TEST_CASE_DISCARDED`, `TEST_CASE_RESTORED`, `TEST_CASES_LOCKED`, `BUILDER_SESSION_CREATED`, `SCENARIO_GENERATED`, `SIMULATOR_RUN_REQUESTED`.

## 8. Tìm kiếm

### 8.1. Tìm test case trên Test Suite

Frontend gửi `GET /test-cases?approved_only=true&q=<mô tả>&semantic=true` khi ô tìm kiếm có chữ ([test-suite-screen.tsx](../frontend/src/features/test-suite/test-suite-screen.tsx)). Backend xếp hạng bằng `rank_library()` ([library.py](../backend/app/modules/search/library.py)).

| Bước | Quy tắc |
|---|---|
| 1. Lọc | Áp bộ lọc SQL trước: bản đồ, tác nhân, môi trường, mức độ khó, thẻ, ngày duyệt. Các giá trị trong một bộ lọc nối bằng OR; các bộ lọc nối bằng AND. |
| 2. Vector | Nếu embedding bật, Backend tính cosine similarity với `test_case_search_documents.embedding` (pgvector). Tài liệu chưa `READY` không có similarity. |
| 3. Từ khóa | `keyword` = tỉ lệ từ (dài > 1 ký tự) của câu tìm có trong tiêu đề, `case_key` và `search_text`, bỏ dấu tiếng Việt. |
| 4. Giữ kết quả | Giữ khi `keyword ≥ MIN_KEYWORD = 0.6` hoặc `similarity ≥ MIN_SIMILARITY = 0.46`. |
| 5. Điểm | Có similarity: `0.75 × similarity + 0.25 × keyword` (`SEMANTIC_WEIGHT = 0.75`). Không có: `keyword`. |
| 6. Chế độ | `retrieval_mode = "hybrid"` khi có vector, `"keyword"` khi embedding tắt. Frontend hiện "Sắp xếp theo mức liên quan" hoặc "Chỉ khớp từ khóa". |

`search_text` gồm tiêu đề, mô tả, metadata, thẻ, mô tả hành vi trong `scenario_ir` và câu tiếng Việt cho tác nhân, hành vi, đường, thời tiết (`index_keyword_document()`). Backend cập nhật `search_text` khi tạo và khi sửa test case, rồi đặt `embedding_status = PENDING`.

Không có `semantic=true`, `q` lọc theo chuỗi con của tiêu đề, mô tả hoặc `case_key` (`ILIKE`).

### 8.2. Tìm phiên sinh

`GET /builder-sessions?q=...`: mỗi từ của `q` (đã bỏ dấu) PHẢI có trong `search_text` của phiên. `search_text` gồm `#id`, tiêu đề, mô tả, bản đồ đã sinh và thẻ. Lọc theo bản đồ dùng `generated_maps`, nên phiên còn `GENERATING` không khớp bộ lọc bản đồ.

### 8.3. Endpoint tìm kiếm Frontend không dùng

| Endpoint | Việc |
|---|---|
| `POST /test-cases/search` | Lọc và chấm điểm từ khóa trong Python, `semantic_fallback` khi không có provider embedding. |
| `POST /rag-search` | Suy bộ lọc từ câu tiếng Việt (`infer_filters()`), trả kèm kết quả mô phỏng. |
