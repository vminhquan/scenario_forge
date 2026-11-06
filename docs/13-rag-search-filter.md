# 13 — RAG / Semantic Search và Filter Test Case

Code: `backend/app/modules/search/` (`library.py`, `embedding.py`, `service.py`, `router.py`) và `backend/app/modules/testcase/router.py`.

## 1. Nguyên tắc

- Filter SQL luôn là nguồn sự thật; vector chỉ xếp hạng các dòng filter để lại.
- Chỉ phần **retrieval**: không có bước LLM sinh câu trả lời.
- Mọi endpoint luôn giới hạn: project của URL, `archived_at IS NULL`, chế độ runtime đang bật ([22](22-shared-runtime.md)).
- Không có version: một dòng `test_cases` = một case, `revision` tăng khi sửa ([20](20-kich-ban-khong-version.md)).
- Agent không có RAG: `agent/knowledge/` chỉ chứa `schemas/OpenSCENARIO_1_0.xsd`.

## 2. Ba endpoint tìm kiếm (quyền `testcase:read`, prefix `/api/v1/projects/{pid}`)

| Endpoint | Vector | Dùng bởi |
|---|---|---|
| `GET /test-cases?q=…&semantic=true` | có (khi bật) | màn Test Suite |
| `POST /test-cases/search` | không | client `searchCases` trong `frontend/src/lib/api.ts`, chưa màn hình nào gọi |
| `POST /rag-search` | không | client `ragSearch` trong `frontend/src/lib/api.ts`, chưa màn hình nào gọi |

### 2.1 `GET /test-cases` + `semantic=true`

Filter và công thức xếp hạng: [08 §1](08-search-audit-storage.md). Tóm tắt:

- `keyword` = tỉ lệ từ prompt có trong `title + case_key + search_text` (bỏ dấu).
- `semantic` = cosine similarity với `embedding` (chỉ `READY`).
- Giữ nếu `keyword ≥ 0.6` hoặc `semantic ≥ 0.46`; `score = 0.75·semantic + 0.25·keyword` (chưa có vector → `keyword`).
- `retrieval_mode`: `hybrid` khi embed được prompt, ngược lại `keyword`.

### 2.2 `POST /test-cases/search`

```json
{"query": "pedestrian rain", "mode": "hybrid",
 "filters": {"map_code": [], "adversary_type": [], "environment_code": [], "danger_level": [], "status": [], "creator_id": [], "tag": []},
 "page": 1, "page_size": 20}
```

- `mode` ∈ `filter | keyword | semantic | hybrid`; bỏ DISCARDED.
- `score` = tỉ lệ từ query có trong `title, description, adversary, environment, tags` (substring, không bỏ dấu); `null` khi query trống.
- `keyword`/`hybrid` loại hit có `score = 0`.
- `semantic_fallback = true` khi mode `semantic`/`hybrid` mà không có embedding provider. Endpoint này **không** dùng vector.

Hit: `case_id, case_key, revision, title, status, map_code, adversary_type, environment_code, danger_level, tags, score, matched_by`.

### 2.3 `POST /rag-search`

```json
{"prompt": "xe máy cắt ngang trong mưa ở Town03",
 "filters": {"map_code": [], "adversary_type": [], "environment_code": [], "danger_level": [],
             "status": [], "tag": [], "verdict": [], "collision_only": false},
 "limit": 12}
```

`RAG_DATA_SOURCE` phải là `postgres` (mặc định), khác ⇒ lỗi validation.

**Suy filter từ prompt** (`infer_filters`, chỉ điền field client để trống, so khớp nguyên từ sau khi bỏ dấu):

| Field | Từ khoá → giá trị |
|---|---|
| `map_code` | `town03` → `Town03`, `town 3` → `Town3` (giữ nguyên số trong prompt) |
| `adversary_type` | xe may/motorcycle → `motorcycle`; nguoi di bo/pedestrian → `pedestrian`; xe dap/cyclist → `cyclist`; xe phia truoc/truck/vehicle → `vehicle` |
| `environment_code` | mua to/heavy rain → `heavy_rain`; mua/rain/duong uot → `heavy_rain, wet_cloudy`; ban dem/night → `night`; suong mu/fog → `fog` |
| `danger_level` | nghiem trong/critical → `CRITICAL`; nguy hiem cao/dangerous → `HIGH, CRITICAL` |
| `status` | trống ⇒ `APPROVED` |
| `verdict` | that bai/fail/va cham/collision/dam → `FAIL` |
| `collision_only` | va cham/collision/dam → `true` |

**Lọc** trong Python trên case của project (bỏ DISCARDED); `verdict`/`collision_only` xét `run_results` mới nhất của case (`collision` hoặc `collision_count > 0`).

**Điểm**: `0.2 + 0.6·overlap` (overlap từ prompt với `search_text`, title, description, metadata, tags, `scenario_input`, metrics) + thưởng nhỏ khi có filter adversary/environment/map/verdict/collision; tối đa `0.99`.

Response: `prompt, interpreted_filters, items, total, retrieval_mode = "postgres_keyword_taxonomy", semantic_fallback = true`. Mỗi hit có `match_reasons` (tiếng Việt) và `simulation` (`verdict, collision, min_ttc_seconds, duration_ms, metrics`).

## 3. Search document và embedding

Bảng `test_case_search_documents` (một dòng mỗi `test_case_id`):

```text
id, project_id, test_case_id (unique), search_text, content_hash,
embedding vector(768), embedding_model, embedding_status (PENDING|READY|FAILED),
indexed_at, last_error
```

Index HNSW `vector_cosine_ops` trên dòng `embedding_status = 'READY'`.

- `search_text` do `index_keyword_document` dựng khi lưu case; `content_hash` đổi ⇒ `PENDING`.
- `embedding_loop` (trong process API) chỉ embed case `APPROVED` chưa archive, lô 32; đổi `EMBEDDING_MODEL` ⇒ embed lại.
- Khởi động API chạy `refresh_search_documents` (dựng lại `search_text` theo format mới; text không đổi giữ vector). Không có API re-index riêng.

Bật embedding: `EMBEDDING_PROVIDER=openai` + key hệ thống bật (`SYSTEM_LLM_ENABLED`, `OPENAI_API_KEY`). Key cá nhân không dùng ([23](23-user-llm-key.md)). `EMBEDDING_DIM` phải là `768`.

## 4. Fallback

| Tình huống | Kết quả |
|---|---|
| Embedding tắt / không có key hệ thống | `GET /test-cases` xếp theo keyword, `retrieval_mode = keyword` |
| Embed prompt lỗi | như trên (log warning) |
| Case vừa APPROVED, chưa có vector | vẫn tìm được theo keyword |
| Provider lỗi tạm (mạng, 429, 5xx) | document giữ `PENDING`, thử lại sau 60 s |
| Provider từ chối (4xx) | document `FAILED` + `last_error` |

## 5. Test hiện có

`backend/tests/unit/test_library_search.py`: `keyword_score` bỏ dấu, dòng mô tả scenario. Chưa có test ranking vector với pgvector thật ([10](10-testing-and-acceptance.md)). Dữ liệu mẫu: [14](14-mock-test-case-data.md).
