# 19 — Agent sinh kịch bản dựa trên dữ liệu CARLA

> **Trạng thái (2026-10-17):** catalog đến từ Bridge (`scenario-forge-bridge sync` → `POST /bridge/catalog`) hoặc import tay. Không còn "worker" và `/integration/worker/ws`. Kịch bản được kiểm trên CARLA thật qua Bridge của project ([21](21-simulator-runner-bridge.md), [22](22-shared-runtime.md)).

Agent (`agent/`, "agent2") nhận mô tả tự nhiên, sinh tệp OpenSCENARIO 1.0 (`.xosc`) trên **một snapshot catalog CARLA cụ thể**. Mọi vị trí, làn, blueprint lấy từ catalog.

---

## 1. Kiến trúc

```text
Trình duyệt ─JWT─▶ Backend ─X-API-Key─▶ Agent  POST /v1/scenarios/generate | /v1/builder/run
                     ▲                    │  planner LLM → LangGraph (llm ⇄ tools → build_xosc → save)
                     │                    ├─ WS /v1/bridge/ws ◀── Bridge (validate.request / validate.result)
                     └── POST /internal/agent/scenario-generations (node save)
Bridge ── POST /bridge/catalog ──▶ Backend (carla_catalog_snapshots)
```

- Backend giữ catalog; request gửi Agent mang `selected_snapshots` (catalog của map được chọn).
- Agent không có DB. Node `save` lưu XOSC qua `POST /internal/agent/scenario-generations` (header `X-API-Key`).
- Bridge tự mở WS tới Agent bằng URL + token ký HMAC (`BRIDGE_AGENT_SECRET`) nhận trong `bridge.welcome`; XOSC và kết quả đi Agent ⇄ Bridge, không qua Backend.
- `agent/knowledge/` chỉ có `schemas/OpenSCENARIO_1_0.xsd`. Không có RAG trong Agent.

## 2. Nguồn catalog

`carla_catalog_snapshots.source`:

| Source | Ai đưa vào | Phạm vi |
|---|---|---|
| `DEFAULT` | shared bridge: `scenario-forge-bridge sync --shared` (upload không có `connection_uid`) | toàn cục (`project_id` NULL), project ở `SHARED` |
| `WORKER` | Bridge đã pair: `scenario-forge-bridge sync` hoặc nút **Đồng bộ dữ liệu CARLA** trên Start up | project của connection |
| `IMPORT` | `POST /carla-catalog/snapshots/import` hoặc `/upload` (quyền `catalog:import`) | project hiện tại |

- Tên `WORKER` là tên enum cũ; `worker_installation_id` lưu `bridges.id` của bridge gửi.
- `ingest_snapshot` (`backend/app/modules/catalog/service.py`) là đầu vào chung: kiểm contract, chống trùng theo `content_hash` trong cùng phạm vi, waypoint + OpenDRIVE tách sang `carla_map_data`. Sync bằng Bridge đã pair xong, Backend phát `catalog.synced` trên WS project.
- Snapshot dùng để sinh luôn lọc theo chế độ runtime (`resolve_for_generation`): `SHARED` ⇒ chỉ snapshot DEFAULT của shared bridge; `OWN` ⇒ chỉ IMPORT/WORKER của project.
- Không đóng gói catalog mặc định trong code (`catalog/default_data/` rỗng). `backend/tests/fixtures/Town10HD_Opt.json` chỉ dùng cho test.

## 3. Contract catalog

Backend: `backend/app/modules/catalog/contract.py`; Agent: `agent/app/catalog/models.py`. `format` ∈ `scenario-forge.catalog.v1` | `scenario-forge.catalog.v2` (v2 thêm luật làn, junction, topology, `opendrive_xml`). Trường chính: `carla_version`, `map_name`, `available_maps`, `opendrive_hash`, `vehicles` (`id`, `base_type`), `walkers`, `spawn_points`, `waypoints`, `weather_presets`, `cut_in_sites`. `content_hash` do Backend tính.

Toạ độ hệ CARLA (mét, tay trái, yaw độ). Bridge trích catalog: [bridge/README.md](../bridge/README.md).

## 4. Luồng sinh trong Agent

1. **Planner** (`agent/app/llm/planner.py`), một lần mỗi request/session:
   - `assess_prompt` (LLM, prompt tiếng Anh, danh mục lấy từ `llm/capabilities.py`): trích tác nhân + tình huống + bối cảnh từ mô tả. Thiếu ⇒ `PROMPT_INCOMPLETE`; yêu cầu không hỗ trợ ⇒ `UNSUPPORTED_REQUIREMENT`.
   - Các case do **code** lập (`scenario/coverage.py`), không dùng LLM: bảng pairwise trên họ (map, hành vi, loại xe), thời tiết, ánh sáng, dải tốc độ (0.5–0.7 / 0.9–1.0 / 1.1–1.2 × giới hạn OpenDRIVE; không có giới hạn: 30–45 / 50–70 / 80–110 km/h) và các mức độ khó người dùng chọn. Điều mô tả nêu hoặc form chọn thì cố định. Số case M là kích thước bảng.
2. **LangGraph** (`agent/app/graph.py`), mỗi **họ** một lần, tại ô neo (case đầu của họ). Các case còn lại của họ không dùng LLM: lấy cấu trúc của ô neo, solver chỉnh số theo tốc độ, thời tiết, ánh sáng, mức độ khó của case, rồi chạy CARLA và lưu (`run_variant`, thử 2 lần, không được ⇒ `VARIANT_UNREACHABLE`). Ô neo hỏng ⇒ case kế tiếp làm ô neo (tối đa 2).
   - `llm ⇄ tools`: tool `find_locations`, `describe_location` trả lời từ lane graph; tối đa 10 lượt LLM, lượt cuối buộc `submit_scenario`.
   - `build_xosc`: kiểm mô phỏng + tuning (`scenario/check.py`), render XOSC (`scenario/render.py`).
     - LLM chọn **cấu trúc** (vị trí, xe, làn, loại và thứ tự hành động); **số** do solver (`scenario/solve.py`) tìm bằng mô phỏng: điểm xuất phát ego dọc làn, tốc độ ego (trong dải tốc độ của case; tốc độ mô tả nêu: ±10 km/h), `ds_m`, tốc độ, `at_time_s`, gia tốc, thời gian đổi làn, `duration_s`. `check()` vẫn là trọng tài duy nhất; solver không nới điều kiện nào.
     - Đã hợp lệ, solver ưu tiên kịch bản CARLA sẽ xác nhận: ego không phản ứng va chạm trước khi hết ít nhất 1.5 s, vẫn va chạm khi hành động lệch ±0.3 s hoặc tốc độ lệch 5 %, không xe nào spawn trong giao lộ hay sát nhau.
     - Vị trí không dựng được ⇒ thử tối đa 6 vị trí khác cùng tag. Cấu trúc sai (vd. xe ở làn kề mà không đổi làn) ⇒ không tìm số, gửi lỗi lại LLM.
     - Ghi chú trong `plan.tuning`: `SOLVER: …` (solver chỉnh số), `FALLBACK: …` (hệ thống tự dựng).
   - Hết lượt nộp mà chưa có kịch bản ⇒ **fallback** (`scenario/compose.py`): hệ thống tự dựng cấu trúc mặc định của behaviour theo `recipe`, giải số tại từng vị trí phù hợp, chạy CARLA tối đa 3 vị trí. Vẫn không được ⇒ `NO_VALID_PLAN`.
   - Kiểm CARLA (`AGENT2_CARLA_VALIDATION`): chạy XOSC trên Bridge của project với ego không phản ứng; **phải va chạm tác nhân gây sự cố** (va vật khác, ví dụ lan can, không tính). Không va chạm ⇒ `NO_COLLISION_IN_CARLA` gửi lại LLM. ScenarioRunner lỗi ⇒ thử 2 lần, rồi `CARLA_RUN_FAILED`/`CARLA_SPAWN_FAILED`.
   - Độ khó đo bằng `t_avail` (`scenario/check.py`), không hỏi LLM.
   - Phán quyết khi chạy test (Bridge `runner.judge`): XOSC khai báo tham số `critical_actor` và `incident_start_s`. Không va chạm ⇒ PASS (Xử lý được). Va chạm đầu tiên là tác nhân gây sự cố ⇒ FAIL (Không xử lý được). Va vật khác trước, hoặc kịch bản kết thúc trước khi sự cố bắt đầu ⇒ INVALID (Không hợp lệ). Trang phiên chạy hiện tỉ lệ xử lý được theo mức độ khó, hành vi, thời tiết, ánh sáng, dải tốc độ.
   - `save` → Backend; trace CARLA lưu thành artifact `TRACE` để xem trước.
   - XOSC (`scenario/render.py`): ego chạy ổn định ít nhất 2 s trước lúc nguy hiểm xuất hiện. Nếu kịch bản đã kiểm có nguy hiểm sớm hơn, mọi xe đang chạy xuất phát lùi về sau trên làn của nó (`lead_in_s`, `lead_in_starts`) và mọi mốc thời gian dời theo. Trigger hành động giữ theo thời gian (khớp với mô phỏng và `t_avail`). Act dừng khi hết giờ, ego va chạm, hoặc ego đứng yên 2 s. Khi chạy với ADS, Bridge cho event giữ Act (`KeepEgoSpeed`) bắt đầu sau giờ dừng, nên SR không điều khiển ego.

Hành vi hỗ trợ (`scenario/plan.py`): `cut_in`, `cut_in_brake`, `overtake_cut_in`, `occluded_cut_in`, `weaving`, `sudden_brake`, `slow_vehicle`, `stopped_vehicle`, `cut_out_reveal`. Loại đường: `straight`, `curve`, `junction_approach`, `intersection_4way_approach`.

Bridge kiểm tra: shared bridge nếu project `SHARED`, ngược lại Bridge pair gần nhất (`project_bridge_uid`).

| `AGENT2_CARLA_VALIDATION` | Không có Bridge / không có kết quả |
|---|---|
| `off` | không kiểm |
| `optional` (mặc định) | vẫn lưu theo mô phỏng |
| `required` | case thất bại |

## 5. API

### Backend (`/api/v1/projects/{pid}`)

| Method | Path | Quyền | Mô tả |
|---|---|---|---|
| GET | `/carla-catalog/snapshots?source=DEFAULT\|PROJECT` | `testcase:read` | danh sách snapshot của chế độ hiện tại |
| GET | `/carla-catalog/snapshots/{id}` | `testcase:read` | một snapshot |
| GET | `/carla-catalog/snapshots/{id}/lanes` | `testcase:read` | polyline làn cho sơ đồ ([22](22-shared-runtime.md)) |
| GET | `/carla-catalog/metadata-options` | `testcase:read` | giá trị chọn map/ego/tác nhân/môi trường |
| POST | `/carla-catalog/snapshots/import` | `catalog:import` | `{catalog, label?}` → `IMPORT` |
| POST | `/carla-catalog/snapshots/upload` | `catalog:import` | multipart `.zip`/`.json`, ≤ 50 MB |
| POST | `/scenario-generations` | `testcase:create` | sinh một kịch bản (cache theo `request_hash`) |
| GET | `/scenario-generations/{id}` | `testcase:read` | kết quả |
| POST | `/scenario-generations/refine` | `testcase:create` | còn route nhưng Agent client trả `UNSUPPORTED_FORM` |
| POST | `/builder-sessions` | `testcase:create` | Builder session (202): 1–30 case, 1–20 map, đúng 1 ego |
| GET | `/builder-sessions`, `/builder-sessions/{id}`, `/builder-sessions/facets` | | danh sách / chi tiết phiên |

Không có endpoint `accept`: Builder lưu mỗi `case_done` thành test case `PENDING` qua `save_generation_as_case`.

Bridge: `POST /api/v1/bridge/catalog` (device token, body gzip được).

Nội bộ cho Agent (`X-API-Key`, không có trong OpenAPI): `POST /api/v1/internal/agent/scenario-generations` (node `save`) và các route đọc `/internal/agent/catalog/snapshots/{id}/summary|cut-in-sites|vehicles|weather-presets` — code Agent hiện chỉ gọi route save.

### Agent

| Method | Path | Mô tả |
|---|---|---|
| GET | `/health` | `{status, model}` |
| POST | `/v1/scenarios/generate` | một case; `X-API-Key`. Lỗi planner/LLM ⇒ 422, lỗi dịch vụ LLM ⇒ 503 |
| POST | `/v1/builder/run` | NDJSON: `plan` \| `rejected` \| `failed`, `case_done`/`case_failed`, `heartbeat` (≤ 15 s), `done`; 3 case song song |
| WS | `/v1/bridge/ws` | kênh của Bridge, `Authorization: Bearer <token>` |

Mã lỗi Backend: `CATALOG_NOT_SYNCED` (409, project OWN chưa có dữ liệu map), `CATALOG_NOT_INSTALLED` (409, máy mặc định chưa có map), `LLM_KEY_REQUIRED` (409, [23](23-user-llm-key.md)), `GENERATION_REJECTED` (422), `AGENT_UNAVAILABLE` (503).

## 6. Cấu hình

| Biến | Dịch vụ | Mặc định |
|---|---|---|
| `AGENT_SERVICE_URL` | backend | `http://localhost:8100` (compose `http://agent:8100`) |
| `AGENT_API_KEY` | backend + agent | trống; bắt buộc ngoài `development`/`test` |
| `AGENT_TIMEOUT_SECONDS` | backend | 600 |
| `AGENT_BRIDGE_WS_URL`, `BRIDGE_AGENT_SECRET`, `AGENT_BRIDGE_TOKEN_TTL_HOURS` (24) | backend | URL + secret gửi Bridge trong `bridge.welcome` |
| `BACKEND_URL` | agent | bắt buộc (compose `http://backend:8000`), thiếu ⇒ 503 `BACKEND_NOT_CONFIGURED` |
| `OPENAI_API_KEY`, `AGENT2_MODEL_NAME` (`gpt-4o-mini`) | agent | key/model hệ thống; key cá nhân đi trong request ([23](23-user-llm-key.md)) |
| `BRIDGE_AGENT_SECRET` | agent | trống ⇒ không Bridge nào kết nối |
| `AGENT2_CARLA_VALIDATION` | agent | `optional` |
| `AGENT2_CARLA_VALIDATION_TIMEOUT_S` | agent | 120 (Agent chờ thêm 60 s) |
| `AGENT2_LOG_LEVEL`, `AGENT2_LOG_MAX_CHARS` | agent | `INFO`, 4000 |

Agent chạy một tiến trình uvicorn (registry Bridge nằm trong bộ nhớ).

## 7. Kiểm thử

`cd agent && pytest -q` — xem [10](10-testing-and-acceptance.md). XOSC kiểm bằng `xmllint` + XSD nếu máy có `xmllint`. Nhật ký thiết kế từng bước: [agent/docs/](../agent/docs/).

## 8. Chưa làm / hạn chế

- `/scenario-generations/refine` (form tinh chỉnh) chưa có hợp đồng với agent2.
- `AgentClient.profile` (hồ sơ map cho ODD) tính tại Backend từ `cut_in_sites`, chỉ ra `urban_straight`/`urban_curve`, `has_oncoming_lane = false`.
- Fallback giữ mọi điều case_plan đã chốt nhưng không đọc `details` (vd. tốc độ cụ thể của xe gây sự cố trong prompt): chỉ LLM dùng `details`.
- Đo trên map tổng hợp của tests (200 kịch bản cấu trúc đúng, số ngẫu nhiên): hợp lệ sau tune 108 → 184/200, ego không phản ứng va chạm 104 → 184/200. [Chưa xác minh] tỉ lệ trên map CARLA thật (Town03…) và trên CARLA.
- Closed-loop tìm kịch bản làm ADS thất bại: [Chưa xác minh] chưa có.
