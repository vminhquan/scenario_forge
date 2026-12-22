# 06 — agent sinh kịch bản

Tài liệu này mô tả cách agent biến một mô tả của người dùng thành các kịch bản OpenSCENARIO 1.0 (`.xosc`) đã kiểm tra. Tài liệu trả lời các câu hỏi: agent nhận gì và trả gì cho Backend, mỗi bước chạy ra sao, quy tắc nào quyết định một kịch bản hợp lệ, và cấu hình agent thế nào.

Nguồn code: [agent/app/](../agent/app/) ([api.py](../agent/app/api.py), [service.py](../agent/app/service.py), [graph.py](../agent/app/graph.py), [contracts.py](../agent/app/contracts.py), [bridges.py](../agent/app/bridges.py), [config.py](../agent/app/config.py), [llm/](../agent/app/llm/), [scenario/](../agent/app/scenario/)), [agent/eval/](../agent/eval/), [agent/tests/](../agent/tests/). Phía gọi: [backend/app/modules/builder/service.py](../backend/app/modules/builder/service.py), [backend/app/modules/generation/agent_client.py](../backend/app/modules/generation/agent_client.py).

## 1. Vai trò

Agent là service FastAPI trong thư mục `agent/`, chạy ở cổng 8100 ([Dockerfile](../agent/Dockerfile)).

Agent làm các việc sau:

1. Đánh giá mô tả của người dùng bằng một lần gọi LLM (bước ASSESS).
2. Dựng bảng case kế hoạch bằng code, theo phương pháp pairwise.
3. Với mỗi họ kịch bản, gọi LLM để dựng kịch bản gốc (anchor) trên bản đồ, qua một graph LangGraph.
4. Kiểm tra kịch bản bằng mô phỏng động học, tự chỉnh số liệu, tính `t_avail` và mức độ khó.
5. Sinh file XOSC bằng code.
6. Gửi XOSC tới Bridge để chạy trên CARLA với ego không phản ứng.
7. Lưu kịch bản qua API nội bộ của Backend.

Agent KHÔNG truy cập PostgreSQL. Agent nhận catalog CARLA của từng map trong request từ Backend. Agent lưu kết quả bằng cách gọi Backend.

Thuật ngữ dùng trong tài liệu này theo [README](README.md): kịch bản, test case, phiên sinh, case kế hoạch, họ kịch bản, biến thể, tác nhân gây sự cố, ego, ego không phản ứng, mức độ khó, `t_avail`, dải tốc độ.

## 2. Bản đồ mã nguồn

| File | Trách nhiệm |
|---|---|
| [api.py](../agent/app/api.py) | Endpoint HTTP và WebSocket, kiểm tra khóa, tạo `CarlaCheck` theo cấu hình |
| [service.py](../agent/app/service.py) | `run_builder` (phiên sinh nhiều case), `generate` (một case), chia họ kịch bản, chạy song song |
| [graph.py](../agent/app/graph.py) | Graph LangGraph `planned_case_v3`: node `llm`, `tools`, `build_xosc`, `save`; `run_variant`; kiểm tra CARLA |
| [contracts.py](../agent/app/contracts.py) | Request/response API, `GraphState`, `GraphContext` |
| [bridges.py](../agent/app/bridges.py) | `BridgeRegistry`, token Bridge, `CarlaVerdict` |
| [config.py](../agent/app/config.py) | Biến môi trường (`Settings`) |
| [llm/planner.py](../agent/app/llm/planner.py) | Bước ASSESS (`assess`, `assessment_verdict`, `plan_cases`) |
| [llm/capabilities.py](../agent/app/llm/capabilities.py) | `capabilities()`: danh mục khả năng gửi cho LLM, đọc từ code |
| [llm/prompts.py](../agent/app/llm/prompts.py) | Prompt hệ thống của composer, message đầu tiên |
| [llm/tools.py](../agent/app/llm/tools.py) | Tool `find_locations`, `describe_location`, `submit_scenario`; `CatalogApi` gọi Backend |
| [llm/client.py](../agent/app/llm/client.py) | `OpenAILLM`, ánh xạ lỗi OpenAI sang mã lỗi |
| [scenario/plan.py](../agent/app/scenario/plan.py) | `BEHAVIOURS`, `CasePlan`, loại tác nhân, loại đường |
| [scenario/coverage.py](../agent/app/scenario/coverage.py) | `families`, `pairwise`, `cases`, dải tốc độ |
| [scenario/check.py](../agent/app/scenario/check.py) | `check`, `tune`, `t_avail`, `measure_difficulty`, `lead_in` |
| [scenario/solve.py](../agent/app/scenario/solve.py) | Tìm số liệu bằng tìm kiếm cục bộ có seed |
| [scenario/compose.py](../agent/app/scenario/compose.py) | Cấu trúc mặc định theo hành vi, dùng khi LLM hết lượt |
| [scenario/simulate.py](../agent/app/scenario/simulate.py) | Mô phỏng động học, bước 0.1 s, ego không phản ứng |
| [scenario/render.py](../agent/app/scenario/render.py) | Sinh XOSC từ `ScenarioPlan` |
| [scenario/ads.py](../agent/app/scenario/ads.py) | Điểm xuất phát đứng yên và điểm T0 (gate) cho lần chạy có ADS (`ads_start`) |
| [scenario/spec.py](../agent/app/scenario/spec.py) | `ScenarioSpec` (LLM nộp), `ScenarioPlan` (đã kiểm tra) |
| [scenario/lanes.py](../agent/app/scenario/lanes.py), [explore.py](../agent/app/scenario/explore.py) | Đồ thị làn từ waypoint của catalog, tìm vị trí xuất phát |
| [scenario/physics.py](../agent/app/scenario/physics.py) | Giới hạn vật lý theo loại xe (`LIMITS`) |
| [scenario/environment.py](../agent/app/scenario/environment.py) | Đọc preset thời tiết CARLA thành điều kiện, ánh sáng, giờ, ma sát |

## 3. API agent cung cấp

### 3.1. Danh sách endpoint

| Phương thức, đường dẫn | Bên gọi | Mục đích |
|---|---|---|
| `POST /v1/builder/run` | Backend (module builder) | Chạy một phiên sinh. Trả luồng sự kiện NDJSON |
| `POST /v1/scenarios/generate` | Backend (module generation) | Sinh một kịch bản. Trả `GenerationResponse` |
| `GET /health` | Docker healthcheck | Trả `{"status": "ok", "model": <AGENT_MODEL_NAME>}` |
| `WS /v1/bridge/ws` | Bridge | Kênh để agent gửi `validate.request` tới Bridge |

### 3.2. Xác thực và kiểm tra trước khi chạy

Hàm `_ready` trong [api.py](../agent/app/api.py) chạy trước mọi việc của hai endpoint POST.

| Điều kiện | Mã HTTP | `code` |
|---|---|---|
| `AGENT_API_KEY` có giá trị và header `X-API-Key` khác giá trị đó | 401 | (detail: `Invalid Agent API key`) |
| Không có key LLM dùng được (không có `llm` trong request và không có `OPENAI_API_KEY`) | 503 | `OPENAI_NOT_CONFIGURED` |
| Thiếu `BACKEND_URL` | 503 | `BACKEND_NOT_CONFIGURED` |

Khi `AGENT_API_KEY` rỗng, agent không kiểm tra header `X-API-Key`.

Kênh `WS /v1/bridge/ws` yêu cầu header `Authorization: Bearer <token>`. Token có dạng `<bridge_uid>.<expires>.<hmac-sha256>`. Backend ký token bằng `BRIDGE_AGENT_SECRET` và gửi cho Bridge trong `bridge.welcome`. Agent kiểm tra token bằng cùng secret (`verify_bridge_token`). Token sai hoặc hết hạn: agent đóng socket với mã 1008. Khi `BRIDGE_AGENT_SECRET` rỗng, không Bridge nào kết nối được.

### 3.3. `POST /v1/builder/run`: request

Model: `BuilderRunRequest` trong [contracts.py](../agent/app/contracts.py).

| Trường | Kiểu, giới hạn | Ý nghĩa |
|---|---|---|
| `session_id` | chuỗi 1–100 ký tự | Backend gửi `builder-<id>` |
| `prompt` | chuỗi 3–4000 ký tự | Mô tả của người dùng |
| `selected_snapshots` | 1–20 phần tử, mỗi map tối đa một lần | `{ref: {snapshot_id, map_name, content_hash}, catalog}` |
| `difficulty_levels` | tập con của `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` | Rỗng: agent dùng `HIGH` |
| `seed` | số nguyên ≥ 0 hoặc null | Backend gửi id của phiên sinh. Null: agent sinh seed ngẫu nhiên 32 bit |
| `max_proposal_attempts` | 1–5, mặc định 5 | Số lần nộp `submit_scenario` được kiểm tra trong một lần chạy graph |
| `ego_blueprint_id` | chuỗi hoặc null | Khóa blueprint của ego |
| `form` | `map_name → {actor_types, environment_codes}` | Giá trị người dùng chọn trên form cho từng map |
| `save_to` | `{project_id, user_id, prompt, request_hash}` hoặc null | Null: agent không lưu, chỉ trả kịch bản trong sự kiện |
| `validator_bridge_uid` | chuỗi ≤ 64 ký tự hoặc null | Bridge của project. Null: không có Bridge để kiểm tra CARLA |
| `llm` | `{api_key, model}` hoặc null | Key và model của người dùng. Null: agent dùng key hệ thống |

### 3.4. `POST /v1/builder/run`: sự kiện tiến độ

Agent trả `application/x-ndjson`: mỗi dòng là một object JSON có trường `event`.

| `event` | Khi nào | Trường chính |
|---|---|---|
| `plan` | ASSESS đạt và bảng case kế hoạch có ít nhất một dòng | `cases` (danh sách `CasePlan`), `from_prompt`, `usage`, `model_name` |
| `rejected` | Mô tả thiếu tác nhân/tình huống, hoặc có yêu cầu agent không dựng được | `code`, `message`, `missing`, `questions`, `usage`, `model_name` |
| `failed` | Bước ASSESS lỗi, hoặc không có case nào dựng được, hoặc LLM lỗi ngoài các case | `code`, `message`, `usage`, `model_name` |
| `case_done` | Một case đã qua mọi kiểm tra và đã lưu | `case_no`, `map_name`, `title`, `generation_id`, `snapshot_id`, `usage`, `model_name`, `scenario` |
| `case_failed` | Một case không tạo được | `case_no`, `map_name`, `code`, `message`, `usage` |
| `heartbeat` | Sau `plan`, không có sự kiện nào trong `HEARTBEAT_S = 15.0` s ([service.py](../agent/app/service.py)). Trước `plan` (bước ASSESS) agent không gửi `heartbeat` | không có |
| `done` | Mọi case đã kết thúc | không có |

Quy tắc của luồng sự kiện:

- Sự kiện đầu tiên là `plan`, `rejected` hoặc `failed`. Sau `rejected` hoặc `failed`, luồng dừng.
- Sau `plan`, mỗi case trong `cases` nhận đúng một `case_done` hoặc `case_failed`. Thứ tự các sự kiện case theo thời điểm case kết thúc, không theo `case_no`.
- `case_done.scenario` chỉ có giá trị khi agent không lưu (`generation_id` null). Khi đã lưu, Backend đọc kịch bản theo `generation_id`.

Backend xử lý sự kiện trong `on_event` ([builder/service.py](../backend/app/modules/builder/service.py)): `plan` đặt `target_count` của phiên sinh bằng số case; `case_done` tạo test case trạng thái PENDING; `rejected`, `failed`, `case_failed` ghi vào `errors` của phiên sinh.

### 3.5. `POST /v1/scenarios/generate`

Model request: `GenerationRequest`. Endpoint này sinh đúng một kịch bản trên map của case kế hoạch.

Khác biệt so với `BuilderRunRequest`:

| Trường | Ý nghĩa |
|---|---|
| `target_count` | Luôn bằng 1 (`ge=1, le=1`) |
| `weather_preset`, `weather_conditions`, `lighting`, `actor_type` | Giá trị form khóa. `_single_form` đổi chúng sang dạng `form` của phiên sinh |
| `case_plan` | Case kế hoạch đã có. Null: agent chạy ASSESS và lấy case đầu tiên |
| `difficulty` | Mức độ khó cần đạt. Null: chấp nhận mọi mức giữ lại (xem mục 10) |

Response `GenerationResponse`: `session_id`, `status` (`completed`, `partial`, `failed`, `needs_clarification`), `target_count`, `seed`, `model_name`, `usage`, `scenarios` (tối đa 1 `GeneratedScenario`), `map_failures`, `clarification_questions`.

Khi `status` là `failed` hoặc `needs_clarification`, agent trả lỗi HTTP:

- 503 khi mã lỗi đầu tiên thuộc `SERVICE_CODES` (lỗi dịch vụ LLM, xem mục 16).
- 422 với các mã còn lại. `detail` có `code`, `message`, `details.map_failures`, `details.clarification_questions`, `details.usage`.

### 3.6. `GeneratedScenario`

| Trường | Ý nghĩa |
|---|---|
| `scenario_id` | 24 ký tự đầu của SHA-256 của `<session_id>:<xosc_sha256>` |
| `snapshot` | Snapshot catalog của map |
| `site_id` | Vị trí xuất phát của ego dạng `road:lane:s` |
| `plan` | `ScenarioPlan`: ego, tác nhân, hành động, môi trường, `metrics`, `tuning`, `danger_level`, `danger_reason`, `lead_in_s` |
| `case_plan` | Case kế hoạch của kịch bản |
| `xosc`, `xosc_sha256` | Nội dung XOSC và SHA-256 |
| `generation_id` | Id bản ghi `ScenarioGeneration` Backend đã lưu. Null khi không có `save_to` |
| `carla_validation` | Kết quả chạy CARLA (`CarlaVerdict.as_metrics`). Null khi agent không chạy CARLA |
| `carla_trace` | trace của lần chạy CARLA (gzip + base64). Chỉ gửi tới endpoint lưu của Backend, không có trong response API |

### 3.7. Agent gọi Backend

Agent gọi đúng một endpoint của Backend: `POST {BACKEND_URL}/api/v1/internal/agent/scenario-generations` (`CatalogApi.save_scenario` trong [tools.py](../agent/app/llm/tools.py)). Header `X-API-Key` mang `AGENT_API_KEY`. Timeout: 10 s.

Payload: `save_to`, `snapshot_id`, `model_name`, `scenario` (gồm cả `carla_trace`). Backend trả `{"generation_id": <id>}` với mã 201. Backend lưu trace thành artifact xem trước của test case. Chi tiết phía Backend: [03-backend.md](03-backend.md).

## 4. Luồng một phiên sinh

```mermaid
sequenceDiagram
    participant BE as Backend
    participant AG as agent
    participant LLM as OpenAI
    participant BR as Bridge (CARLA)
    BE->>AG: POST /v1/builder/run
    AG->>LLM: assess_prompt (ASSESS)
    LLM-->>AG: đánh giá mô tả
    alt mô tả thiếu hoặc không dựng được
        AG-->>BE: rejected / failed
    else hợp lệ
        AG->>AG: coverage.cases: bảng pairwise
        AG-->>BE: plan (danh sách case kế hoạch)
        loop mỗi họ kịch bản (tối đa 3 việc song song)
            AG->>LLM: composer: find_locations, describe_location, submit_scenario
            AG->>AG: tune / solve, t_avail, render XOSC
            AG->>BR: validate.request (ego không phản ứng)
            BR-->>AG: validate.result
            AG->>BE: POST /api/v1/internal/agent/scenario-generations
            AG-->>BE: case_done / case_failed
            AG->>AG: run_variant cho các case còn lại của họ (không gọi LLM)
            AG->>BR: validate.request
            AG->>BE: lưu kịch bản
            AG-->>BE: case_done / case_failed
        end
        AG-->>BE: done
    end
```

Các bước trong `run_builder` ([service.py](../agent/app/service.py)):

1. Agent tạo đồ thị làn cho từng map từ waypoint của catalog (`lane_graph`).
2. Agent gọi `plan_cases`: chạy ASSESS (mục 5), rồi dựng bảng case kế hoạch (mục 7).
3. Agent gửi sự kiện `plan`.
4. Agent nhóm các case kế hoạch theo họ kịch bản: khóa `(map_name, behaviour, critical_actor_kind)`.
5. Agent chạy mỗi họ trong một thread pool `MAX_PARALLEL_CASES = 3`.
6. Với mỗi họ, agent chạy graph composer cho case đầu tiên (anchor) với `save_to = None` (mục 8).
7. Nếu anchor thành công và tốc độ ego nằm trong dải tốc độ đọc lại tại điểm xuất phát thực tế (`at_start`), agent lưu anchor nguyên trạng (`save_scenario`). Nếu không, agent đưa anchor vào hàng đợi như một biến thể.
8. Agent đưa mọi case còn lại của họ vào hàng đợi `run_variant` (mục 14), dùng `ScenarioSpec` của anchor làm cấu trúc.
9. Khi mọi việc kết thúc, agent gửi `done`.

Quy tắc khi anchor thất bại:

| Trường hợp | Hành động |
|---|---|
| Anchor lỗi với mã thuộc `STOP_CODES` (`CARLA_VALIDATION_UNAVAILABLE` và `SERVICE_CODES`) | Dừng họ. Các case còn lại nhận `case_failed` cùng mã đó |
| Anchor lỗi với mã khác | Thử case kế tiếp của họ làm anchor. Tối đa `MAX_ANCHORS = 2` anchor |
| Hết số anchor được thử | Các case còn lại nhận `case_failed` với mã `FAMILY_UNBUILDABLE` |

Seed: case số `n` dùng seed `seed + n` (`_case_request`). `session_id` của case là `<session_id>-<case_no>`.

## 5. Bước ASSESS

ASSESS là bước LLM duy nhất trước bảng case kế hoạch. Code: `assess` và `assessment_verdict` trong [planner.py](../agent/app/llm/planner.py).

Đầu vào LLM nhận (một message user dạng JSON):

| Trường | Nguồn |
|---|---|
| `prompt` | Mô tả của người dùng |
| `form_actor_types` | Loại tác nhân người dùng chọn trên form. Chỉ có giá trị khi mọi map đã chọn đều có chọn loại tác nhân (`_form_actor_types`) |
| `capabilities` | `capabilities()` trong [capabilities.py](../agent/app/llm/capabilities.py): `placement`, `background`, `actor_kinds`, `actor_actions`, `behaviours`, `roads`, `lighting`, `weather_conditions`, `actor_limits` |

LLM PHẢI gọi tool `assess_prompt` (`AssessPrompt`). Các trường chính:

| Trường | Ý nghĩa |
|---|---|
| `actor_quote`, `actor_kinds` | Cụm từ nêu tác nhân gây sự cố; các loại tác nhân cụm từ đó có thể chỉ |
| `situation_quote`, `situation_behaviours` | Cụm từ nêu hành động gây nguy hiểm; các hành vi tương ứng |
| `occluder_quote`, `occluder_kinds` | Cụm từ nêu xe khác che khuất tác nhân hoặc tránh ra để lộ tác nhân (không phải tác nhân); các loại xe cụm từ đó có thể chỉ |
| `unsupported` | Cụm từ nêu phần agent không dựng được |
| `questions` | 1–2 câu hỏi khi thiếu tác nhân hoặc tình huống |
| `weather_quote`/`weather`, `lighting_quote`/`lighting`, `road_quote`/`road`, `side_quote`/`side`, `speed_quote`/`ego_speed_kmh` | Bối cảnh mô tả nêu rõ |
| `scene_quote`, `parked_vehicles`, `bystanders` | Cụm từ nêu xe đỗ ven đường hoặc người đứng xung quanh không tham gia sự cố; số xe đỗ và số người (xem mục 6.3) |
| `objective_quote`, `requirement_ref` | Mục tiêu kiểm thử, mã yêu cầu |

Quy tắc kiểm tra (`assessment_verdict`):

1. Mỗi trường `*_quote`, `unsupported`, `requirement_ref` PHẢI là cụm từ nguyên văn trong mô tả. So sánh không phân biệt hoa thường, gộp khoảng trắng (`_quoted`).
2. Có `actor_quote` thì `actor_kinds` KHÔNG ĐƯỢC rỗng. Có `situation_quote` thì `situation_behaviours` KHÔNG ĐƯỢC rỗng.
   Có `occluder_quote` thì (`_occluder_problem`): nó KHÔNG ĐƯỢC trùng hoặc chứa `actor_quote`; `occluder_kinds` KHÔNG ĐƯỢC rỗng; `situation_behaviours` PHẢI có ít nhất một hành vi bị che khuất (`OCCLUDER_KINDS` trong [plan.py](../agent/app/scenario/plan.py): `occluded_cut_in`, `cut_out_reveal`, `occluded_pedestrian`). Lỗi gặp thực tế: xe tải che xe máy bị lấy làm tác nhân, và agent dựng một case tạt đầu thường.
   Mô tả có từ chỉ che khuất hoặc làm lộ (`OCCLUSION_WORDS`: "khuất", "để lộ", "lộ ra", "hidden", "occlud", "reveal") mà `situation_behaviours` không có hành vi bị che khuất: hỏi lại, kể cả khi LLM bỏ `occluder_quote`. `occluder_quote` chỉ là một từ trong danh sách đó (ví dụ "khuất") cũng bị hỏi lại. Mọi lỗi về xe che gửi trong một lượt.
   Trước khi kiểm tra, `_occluded` sửa bằng code khi xe che đã đọc đúng (là một xe, khác tác nhân, có loại) mà hành vi chưa phải loại bị che khuất: tác nhân là người đi bộ → `occluded_pedestrian`; mô tả có "để lộ", "lộ ra", "reveal" → `cut_out_reveal`; hành vi họ cut-in → `occluded_cut_in`. Lỗi gặp thực tế: gpt-4o-mini đọc "Trẻ em lao ra từ sau xe đỗ" là `pedestrian_crossing` qua cả 3 lượt.
3. Nếu quy tắc 1 hoặc 2 sai, agent gửi lỗi lại cho LLM và hỏi lại. Tối đa `MAX_ASSESS_TURNS = 3` lượt. Hết lượt: `failed` với mã `PLAN_FAILED`.
4. Thiếu tác nhân (không có `actor_quote` và không có `form_actor_types`) hoặc thiếu tình huống: `rejected` với mã `PROMPT_INCOMPLETE`.
5. Có `unsupported`: `rejected` với mã `UNSUPPORTED_REQUIREMENT`.
6. Có `occluder_quote`, hoặc có hành vi bị che khuất trong `situation_behaviours`, thì `plan_cases` chỉ giữ các hành vi bị che khuất, và loại xe phụ của case là loại `occluder_kinds` đầu tiên hành vi đó dùng được và map có (`_supporting`).
7. Bối cảnh (thời tiết, ánh sáng, đường, phía, tốc độ) KHÔNG bắt buộc. Agent chỉ cố định một giá trị bối cảnh khi cụm từ trích dẫn của nó có trong mô tả (`AssessPrompt.fixed`).

Prompt hệ thống `ASSESS_SYSTEM` viết bằng tiếng Anh và không liệt kê hành vi cụ thể. Danh mục hành vi, loại xe, thời tiết đến từ `capabilities()`. Thêm hoặc bỏ một hành vi chỉ cần sửa `BEHAVIOURS`, không sửa prompt. Thông báo lỗi gửi người dùng viết bằng tiếng Việt.

Mỗi loại xe và mỗi hành vi có `also_called`: các tên thường dùng bằng tiếng Việt và tiếng Anh (`KIND_NAMES`, `BEHAVIOUR_NAMES` trong [capabilities.py](../agent/app/llm/capabilities.py)), ví dụ "xe con" → `car`, "lạng lách" → `weaving`, "trẻ em" → `pedestrian`. Thêm hành vi mới thì thêm cả tên vào đây. Một cụm từ không khớp loại tác nhân hoặc hành vi nào mà LLM chép vào `unsupported` thì là lời từ chối rõ ràng (ví dụ "con chó"), không bị hỏi lại.

## 6. Hành vi và tác nhân hỗ trợ

### 6.1. Hành vi (`BEHAVIOURS` trong [plan.py](../agent/app/scenario/plan.py))

| Khóa | Tên tiếng Việt (`BEHAVIOUR_VI`) | Cách dựng (tóm tắt `recipe`) | Cần làn kề cùng chiều | Xe phụ (`_supporting`) |
|---|---|---|---|---|
| `cut_in` | tạt đầu | Tác nhân ở làn kề phía trước ego, đổi làn `into_ego_lane` sát trước ego, rồi chậm hơn ego | Có | Không |
| `cut_in_brake` | tạt đầu rồi phanh gấp | Như `cut_in`, sau khi vào làn và trước va chạm thì `brake_to_stop` hoặc giảm mạnh tốc độ (phanh sau va chạm không tính) | Có | Không |
| `overtake_cut_in` | vượt rồi tạt đầu | Tác nhân ở làn kề phía sau ego (`ds_m < 0`), nhanh hơn ego, vượt lên rồi đổi làn vào và giảm tốc | Có | Không |
| `occluded_cut_in` | bị che khuất lao ra | Một xe lớn ở làn kề phía trước ego; tác nhân cùng làn kề, trước xe lớn; đổi làn vào rồi giảm tốc | Có | Một xe lớn: truck, bus hoặc van (loại mô tả nêu ở `occluder_kinds`, nếu không thì loại đầu tiên map có) |
| `weaving` | lạng lách | Tác nhân ở làn kề, đổi làn vào làn ego rồi ra lại; ít nhất 2 lần đổi làn | Có | Không |
| `sudden_brake` | phía trước phanh gấp | Tác nhân cùng làn ego, phía trước, gần tốc độ ego, rồi `brake_to_stop` | Không | Không |
| `slow_vehicle` | phía trước chạy chậm | Tác nhân cùng làn ego, phía trước, chậm hơn ego rõ rệt, không đổi làn | Không | Không |
| `stopped_vehicle` | dừng giữa làn | Tác nhân cùng làn ego, phía trước, `speed_kmh = 0`, không có hành động | Không | Không |
| `cut_out_reveal` | lộ ra sau xe đổi làn | Tác nhân đứng yên hoặc rất chậm, xa phía trước trong làn ego; một xe phụ giữa ego và tác nhân đổi sang làn kề | Có | Loại xe mô tả nêu ở `occluder_kinds` (car, van, truck, bus), nếu không thì `car` |
| `pedestrian_crossing` | băng qua đường | Người đi bộ đứng yên ở mép đường (`road_edge`: `case_plan.side`, mặc định phải) phía trước ego; một hành động `speed` cho người đó đi thẳng qua đường vào làn ego | Không | Không; vị trí cần tag `outer_lane_<side>` |
| `occluded_pedestrian` | lao ra từ sau xe đỗ | Một xe đỗ ở mép đường (`road_edge`, `speed_kmh = 0`, không hành động); người đi bộ đứng cùng mép, ngay trước đầu xe đỗ (tối đa nửa thân xe + 3 m); một hành động `speed` cho người đó đi qua đường | Không | Loại xe mô tả nêu ở `occluder_kinds` (car, van, truck, bus), nếu không thì `car` (xe đỗ); vị trí cần tag `outer_lane_<side>` và `roadside_parking_<side>` |

Tác nhân `pedestrian` chỉ đi với hai hành vi người đi bộ; loại xe không đi với hai hành vi này (`families` trong [coverage.py](../agent/app/scenario/coverage.py)).

Agent không có hành vi `rear_approach`. Kiểm tra `REAR_INCIDENT` từ chối mọi sự cố xảy ra phía sau ego.

Phạm vi không gian (`PLACEMENT` trong [capabilities.py](../agent/app/llm/capabilities.py)): xe chạy trên làn cùng chiều với làn ego, hoặc đỗ ở mép đường; người đi bộ đứng ở mép đường rồi đi thẳng qua đường vào làn ego. Ego giữ làn và đi thẳng theo đường của nó.

### 6.2. Loại tác nhân (`LIMITS` trong [physics.py](../agent/app/scenario/physics.py))

| Loại | Tốc độ tối đa (km/h) | Gia tốc tối đa (m/s²) | Giảm tốc tối đa (m/s²) | Tốc độ ngang khi đổi làn (m/s) | Kích thước mặc định D×R×C (m) |
|---|---|---|---|---|---|
| `car` | 130 | 4.0 | 9.0 | 2.0 | 4.5 × 1.9 × 1.5 |
| `van` | 110 | 3.0 | 8.0 | 1.6 | 5.0 × 2.0 × 2.0 |
| `truck` | 100 | 2.0 | 6.0 | 1.2 | 8.0 × 2.5 × 3.2 |
| `bus` | 90 | 1.5 | 6.0 | 1.2 | 11.0 × 2.6 × 3.2 |
| `motorcycle` | 120 | 5.0 | 8.0 | 2.5 | 2.2 × 0.8 × 1.5 |
| `bicycle` | 35 | 1.5 | 4.0 | 1.0 | 1.8 × 0.6 × 1.7 |
| `pedestrian` | 15 | 8.0 | 8.0 | — | 0.5 × 0.5 × 1.8 |

Thời gian đổi một làn tối thiểu bằng `LANE_WIDTH_M = 3.5` m chia cho tốc độ ngang. Agent lấy kích thước từ bounding box trong catalog khi có; nếu không có thì dùng kích thước mặc định. `kind_of` xác định loại xe từ `base_type`, hoặc từ số bánh và id blueprint khi thiếu `base_type`.

Ego PHẢI là blueprint loại `car` trong catalog (`EGO_NOT_CAR`). Blueprint `walker.*` (danh sách `walkers` của catalog) có loại `pedestrian`. Người đi bộ không đổi làn. Trên CARLA, walker tăng hoặc giảm tới tốc độ mới với gia tốc khoảng `WALKER_ACCEL_MPS2 = 4.5` m/s², không theo gia tốc hành động yêu cầu (đo trên trace CARLA 0.9.16: từ 0 lên 10 km/h mất khoảng 0.6 s). Mô phỏng dùng đúng gia tốc này cho người đi bộ.

### 6.3. Mép đường, người đi bộ, xe đỗ và nền ([scene.py](../agent/app/scenario/scene.py))

Mép đường: mép ngoài cùng của các làn xe chạy về một phía của hướng ego, kể cả làn ngược chiều (`LaneGraph.road_edge` trong [lanes.py](../agent/app/scenario/lanes.py)). Khoảng cách tính bằng độ rộng làn thật của map. Bên ngoài mép là làn kề không phải `Driving` (`Shoulder`, `Parking`, `Sidewalk`...) hoặc không có gì.

| Đối tượng | Vị trí ngang tính từ tâm làn ego | Điều kiện |
|---|---|---|
| Người đi bộ (tác nhân) | mép + `STEP_OFF_M = 0.6` m, quay mặt vào đường | Bên ngoài mép là `Shoulder`, `Parking`, `Sidewalk`, `Border`, `Curb`, `NONE` hoặc không có gì |
| Xe đỗ | mép + max(nửa bề rộng xe + 0.2 m, nửa bề rộng lề), quay theo làn | Bên ngoài mép là `Shoulder` hoặc `Parking`, rộng ≥ `MIN_PARKING_WIDTH_M = 2.0` m khi catalog có độ rộng |
| Người đứng (nền) | mép + độ rộng lề/làn đỗ (mặc định 2.5 m khi catalog không có) + `SIDEWALK_M = 1.2` m, quay mặt vào đường | Như người đi bộ |

Không đặt được thì `NO_ROAD_EDGE`. Catalog đồng bộ bằng Bridge mới có độ rộng làn kề (`lane_width` của `left_lane`/`right_lane`). Catalog cũ không có trường này: agent coi lề đủ rộng để đỗ và dùng giá trị mặc định ở trên.

ActorSpec có `road_edge` (`left`/`right`): tác nhân đó đứng ở mép đường tại `ds_m`, `lane_offset` là 0. Người đi bộ PHẢI có `road_edge` (`PEDESTRIAN_OFF_EDGE`). Xe có `road_edge` là xe đỗ: `speed_kmh = 0` và không hành động (`PARKED_MOVES`). Hành động `speed` về 0 của tác nhân đứng yên ở mép đường không đổi gì, nên `check` bỏ nó trước khi kiểm tra (`_without_held_stops`). Người đi bộ chạy lao ra, không đi chậm: khi prompt không nêu tốc độ, hành động `speed` đầu tiên phải trong `PEDESTRIAN_RUN_KMH = (8, 15)` km/h (Euro NCAP: người lớn chạy băng qua 8 km/h), nếu không thì `PLAN_BEHAVIOUR_MISMATCH`. Người đó xuất phát cách mép đường `run_up_m` mét (0.6–4 m, mặc định `RUN_UP_M = 2.5`): đà chạy càng dài, ego càng có nhiều thời gian. Va chạm với người đi bộ chỉ tính là chắc chắn (`solid_collision_at_s`) khi tâm người đó cách đầu ego tối đa `FRONT_HIT_M = 1` m: chạm hông hoặc đuôi xe khi ego đã chạy qua không phải corner case. Người đi bộ đứng ở phía gần: giữa làn ego và mép đường đó không có làn xe chạy nào khác (`LaneGraph.outer_lane`, tag `outer_lane_<side>`), nếu không thì `PEDESTRIAN_FAR_SIDE`. ResolvedActor của tác nhân ở mép đường có `pose` (tọa độ CARLA, hướng mặt); mô phỏng cho nó đi thẳng theo hướng mặt.

Trong `solve`, tốc độ xuất phát của tác nhân ở mép đường giữ là 0. Với người đi bộ, `search` tính số trước khi tìm ngẫu nhiên (`_walk_to_meet`): người đó chạy với tốc độ người dùng nêu, nếu không thì `RUN_KMH = 10` km/h, và bắt đầu chạy (T0) khi đầu ego còn cách G m, để tới giữa đầu xe đúng lúc ego tới (G / v_ego = thời gian chạy hết khoảng cách ngang, kể cả lúc tăng tốc với `WALKER_ACCEL_MPS2`: d / v_chạy + v_chạy / (2a)). Khoảng cách người dùng nêu thì giữ nguyên và suy ra tốc độ. Không nêu số nào thì `run_up_m` được tìm bằng phương pháp dây cung (tối đa `MEET_STEPS = 6` lần đo) cho t_avail ở giữa mức khó yêu cầu. Run-up đã ngắn nhất (0.6 m) mà ego vẫn còn nhiều thời gian hơn mức yêu cầu (mép đường xa tim làn ego) thì người đó chạy nhanh hơn, mỗi lần thêm 1 km/h, tối đa 15 km/h. Search còn chỉnh `run_up_m` và tốc độ chạy theo bước 0.1 km/h. Xe đỗ che người đi bộ (`occluded_pedestrian`) đi theo `ds_m` của người đi bộ, giữ khoảng cách nửa thân xe + 1 tới 3 m (`_screens`): gần hơn thì mô phỏng coi xe và người chồng nhau lúc xuất phát (nửa hai thân + 0.5 m). Phía sau ego không đủ đường cho lead-in thì người đi bộ bắt đầu chạy sau `MIN_LEAD_S = 4` s. Hết vòng tìm mà chưa hợp lệ, `search` tính lại `_walk_to_meet` tại vị trí search đã dời tới (vị trí đầu có thể nằm trong giao lộ).

Tác nhân ở mép đường đứng ngang đúng `ds_m`, nội suy giữa hai điểm làn (cách nhau 2 m), không làm tròn về điểm làn gần nhất: 1 m lệch là 0.12 s ở 30 km/h, lớn hơn một mức khó.

Nền: CasePlan có `parked_vehicles` và `bystanders` (0 tới `MAX_BACKGROUND = 10`). Hai giá trị này chỉ khác 0 khi mô tả có `scene_quote` nguyên văn, ví dụ "đông người", "3 xe đỗ ven đường". Không có số: 8 cho "đông/nhiều", 3 cho một lần nhắc. Chỉ nêu nơi chốn (ví dụ "khu dân cư") thì không có nền. `background` đặt nền sau khi kịch bản đã hợp lệ:

1. Dọc đường đi của ego, từ `FIRST_M = 8` m tới quãng ego chạy trong kịch bản + 20 m (tối đa 150 m).
2. Xe đỗ: bên phải trước, rồi bên trái; cách nhau 1.5 m; chỉ ở nơi đỗ được.
3. Người đứng: mỗi 2.5 m, xen kẽ hai bên, trên vỉa hè.
4. Không đặt trong giao lộ hoặc cách giao lộ dưới 5 m; không cách tác nhân nào dưới 2 m; không đặt xe đỗ trong 15 m trước người đi bộ gây sự cố, cùng phía (case tự nói người đó có bị che hay không).
5. Không đủ chỗ thì chỉ đặt số vừa đủ.

Nền đứng yên, ngoài làn xe chạy, không tham gia mô phỏng sự cố. Trên CARLA, ego đâm nền trước thì run là `INVALID` (Bridge `judge`).

## 7. Bảng case kế hoạch (pairwise)

Code: `cases`, `families`, `pairwise` trong [coverage.py](../agent/app/scenario/coverage.py). Bảng không dùng LLM.

### 7.1. Yếu tố

| Yếu tố | Giá trị khi mô tả/form không nêu | Giá trị khi mô tả/form nêu |
|---|---|---|
| Họ kịch bản (`family`) | Mọi bộ (map, hành vi, loại tác nhân) mà map dựng được | Hành vi theo `situation_behaviours`; loại tác nhân theo `actor_kinds` giao với loại form cho phép |
| Thời tiết (`weather`) | Mọi nhóm điều kiện thời tiết có trong preset của các map (ví dụ `rain+wet`) | Chỉ các nhóm chứa mọi điều kiện mô tả nêu |
| Ánh sáng (`lighting`) | `day`, `sunset`, `night` | Giá trị mô tả nêu |
| Dải tốc độ (`speed_band`) | `slow`, `legal`, `over` | `stated` |
| Mức độ khó (`difficulty`) | `HIGH` (`DEFAULT_LEVELS`) | Các mức người dùng chọn (`difficulty_levels`) |

Loại đường (`road`) và phía (`side`) không phải yếu tố pairwise. Khi mô tả nêu, giá trị đó áp cho mọi case. Khi mô tả không nêu, giá trị là null và agent không ràng buộc.

Một họ kịch bản chỉ có mặt khi map thỏa cả ba điều kiện:

- Map có blueprint của loại tác nhân.
- Map có xe phụ hành vi cần.
- Map có vị trí xuất phát mang tag cần thiết: loại đường mô tả nêu, `multi_lane` khi hành vi cần làn kề, làn kề ở phía mô tả nêu.

Form ánh xạ loại tác nhân qua `ADVERSARY_KINDS`: `car` → {car, van}; `van` → {van, car}; `truck` → {truck, bus}; `bus` → {bus, truck}; `motorcycle` → {motorcycle}; `cyclist`, `bicycle` → {bicycle}.

### 7.2. Thuật toán pairwise

1. Agent lập mọi tổ hợp giá trị của các yếu tố, giữ các dòng hợp lệ.
2. Agent xáo trộn các dòng theo `seed`.
3. Mỗi bước, agent chọn dòng phủ nhiều cặp giá trị chưa phủ nhất.
4. Agent dừng khi đã phủ mọi cặp giá trị có trong ít nhất một dòng hợp lệ.

Một dòng hợp lệ khi:

- Có ít nhất một preset thời tiết của map thuộc nhóm thời tiết đó và khớp mã môi trường form chọn (`environment_matches`).
- Với `overtake_cut_in`: cận dưới dải tốc độ nhỏ hơn tốc độ tối đa của tác nhân trừ 5 km/h.

Số case kế hoạch của một phiên sinh không cố định. Số này phụ thuộc số giá trị của mỗi yếu tố. Các case được đánh số 1..M, xếp theo họ kịch bản. Case đầu tiên của mỗi họ là anchor.

Không có dòng nào: `failed` với mã `NO_BUILDABLE_CASE`.

### 7.3. Dải tốc độ (`speed_range`)

| Dải tốc độ | Có giới hạn OpenDRIVE `L` | Không có giới hạn |
|---|---|---|
| `slow` | 0.5·L – 0.7·L | 30–45 km/h |
| `legal` | 0.9·L – 1.0·L | 50–70 km/h |
| `over` | 1.1·L – 1.2·L | 80–110 km/h |
| `stated` (mô tả nêu tốc độ `v`) | max(10, v − 10) – v + 10 km/h | như cột trái |

Cận trên của mọi dải bị cắt ở 130 km/h (tốc độ tối đa của `car`).

Khi lập bảng, agent dùng giới hạn phổ biến nhất của map (`reference_limit`). Khi đã biết điểm xuất phát của ego, agent đọc lại dải tốc độ theo giới hạn tại `road_id`, `s` đó (`at_start` trong [service.py](../agent/app/service.py)). Tốc độ dự kiến của case là trung điểm của dải.

### 7.4. Thời tiết, ánh sáng, tiêu đề, mục tiêu

- Agent chọn ngẫu nhiên (theo seed) một preset của nhóm thời tiết. Agent ưu tiên preset có ánh sáng gốc trùng ánh sáng của case.
- Khi ánh sáng của case khác ánh sáng gốc của preset, XOSC dùng giờ theo `LIGHTING_HOUR`: `day` 12 h, `sunset` 18 h, `night` 22 h.
- Tiêu đề case: `<loại xe> <hành vi> · <thời tiết> · <ánh sáng> · <dải tốc độ> · <mức độ khó>`, viết bằng tiếng Việt (`title`).
- Mục tiêu kiểm thử (`CaseObjective`): `category = SOTIF`. `statement` lấy từ `objective_quote` nếu mô tả nêu. `odd_position = BOUNDARY` khi mức độ khó là `HIGH`/`CRITICAL`, hoặc dải `over`, hoặc ban đêm, hoặc thời tiết có mưa/sương mù/bụi. Còn lại: `INSIDE`.

## 8. Composer LangGraph

Graph `planned_case_v3` trong [graph.py](../agent/app/graph.py) dựng một case kế hoạch.

```mermaid
flowchart TD
    S([START]) --> L[llm]
    L -->|có tool đọc bản đồ| T[tools]
    L -->|chỉ có submit_scenario| B[build_xosc]
    L -->|lỗi LLM| E([END])
    T -->|có submit_scenario chờ| B
    T -->|không| L
    B -->|hợp lệ| SV[save]
    B -->|chưa hợp lệ, còn lượt| L
    B -->|hết lượt hoặc CARLA không có kết quả ở chế độ required| E
    SV --> E
```

| Node | Gọi LLM | Việc |
|---|---|---|
| `llm` | Có | Gửi lịch sử message và 3 tool. Lượt thứ `MAX_LLM_TURNS = 10` bắt buộc gọi `submit_scenario` |
| `tools` | Không | Chạy song song mọi `find_locations`, `describe_location` của lượt, trả kết quả từ đồ thị làn |
| `build_xosc` | Không | `tune` → `render_xosc` → kiểm tra CARLA; trả phản hồi cho LLM như kết quả tool |
| `save` | Không | Gọi Backend lưu kịch bản. Không có `save_to`: chỉ đặt `status = completed` |

Message đầu tiên cho LLM (`initial_messages` trong [prompts.py](../agent/app/llm/prompts.py)) gồm: `prompt`, `case_plan`, `behaviour_recipe`, `map`, `ego_blueprint_id`, `variant_seed`, `actor_limits`, `incident_rules`, `catalog` (chỉ xe thuộc các loại case cần, và các ô tô cho ego).

Tool:

| Tool | Đầu vào chính | Kết quả |
|---|---|---|
| `find_locations` | `tags`, `adjacent_lane`, `min_adjacent_m`, `min_path_m`, `max_junction_ahead_m`, `limit` (1–20, mặc định 10) | Vị trí xuất phát của ego, thứ tự theo seed |
| `describe_location` | `road_id`, `lane_id`, `s`, `ahead_m` (≤ 300, mặc định 150), `behind_m` (≤ 100, mặc định 40) | Làn hai bên, giao lộ, độ cong, mỗi 20 m dọc trục `ds_m` |
| `submit_scenario` | `ScenarioSpec`: `map_name`, `title`, `ego`, `actors`, `actions`, `critical_actor`, `duration_s` | Định tuyến sang `build_xosc` |

LLM quyết định cấu trúc: vị trí, xe, làn, loại và thứ tự hành động. Code tìm số liệu. LLM KHÔNG viết XML hoặc tọa độ.

Giới hạn của một lần chạy graph:

| Hằng số | Giá trị | Vị trí |
|---|---|---|
| `MAX_LLM_TURNS` | 10 lượt | graph.py |
| `max_proposal_attempts` | 1–5 lần nộp (Backend gửi 5) | contracts.py |
| `recursion_limit` | 3 × `MAX_LLM_TURNS` + 6 = 36 bước | graph.py |
| `CARLA_RUN_TRIES` | 2 lần chạy CARLA cho một lần nộp khi ScenarioRunner lỗi | graph.py |

Fallback: khi LLM dùng hết lượt nộp mà chưa có kịch bản hợp lệ, `_fallback` dựng cấu trúc mặc định của hành vi (`compose` trong [compose.py](../agent/app/scenario/compose.py)). Agent thử tối đa `MAX_SITES = 8` vị trí trong `TIME_LIMIT_S = 40.0` s, và chạy CARLA tối đa `FALLBACK_CARLA_RUNS = 3` kịch bản. Ghi chú `tuning` của kịch bản fallback bắt đầu bằng `FALLBACK:`. Fallback không có kịch bản nào qua CARLA: case lỗi `NO_VALID_PLAN`.

## 9. Kiểm tra kịch bản

### 9.1. Thứ tự kiểm tra (`check` trong [check.py](../agent/app/scenario/check.py))

1. Map khớp case kế hoạch và nằm trong các map đã chọn.
2. Dữ kiện (`_facts`): ego, blueprint, id tác nhân, hành động, thời lượng, người đi bộ và xe đỗ ở mép đường.
3. Đặt xe lên làn thật, hoặc tác nhân ở mép đường (`_place`).
4. Giới hạn vật lý (`_physics`).
5. Mô phỏng động học với ego không phản ứng (`simulate`, bước `DT_S = 0.1` s).
6. Chồng lấn lúc bắt đầu, sự cố (`_incident`), khớp case kế hoạch (`_plan_checks`).
7. Đo `t_avail` và mức độ khó (`measure_difficulty`).
8. Tính lead-in (`lead_in`), đặt nền (`scene.background`) và tạo `ScenarioPlan`.

Mỗi bước sai trả `ValidationResult` với danh sách lỗi. Thông báo lỗi viết bằng tiếng Việt và có số liệu để LLM tự sửa.

### 9.2. Mã lỗi chính

| Nhóm | Mã | Điều kiện |
|---|---|---|
| Dữ kiện | `PLAN_MAP_MISMATCH`, `MAP_NOT_SELECTED` | Map khác case kế hoạch hoặc không được chọn |
| | `EGO_LOCKED`, `EGO_NOT_CAR` | Ego khác blueprint đã khóa, hoặc không phải ô tô trong catalog |
| | `NO_ACTOR`, `BAD_ACTOR_ID`, `UNKNOWN_BLUEPRINT`, `CRITICAL_NOT_AN_ACTOR` | Thiếu tác nhân, id sai dạng hoặc trùng, blueprint không có, `critical_actor` không phải tác nhân |
| | `ACTION_UNKNOWN_ACTOR`, `LANE_CHANGE_INCOMPLETE`, `SPEED_INCOMPLETE`, `ACTION_OUT_OF_TIME` | Hành động sai đối tượng, thiếu tham số, ngoài khoảng `[0, duration_s)` |
| | `BAD_DURATION` | `duration_s` ngoài [5, 30] s (`MIN_DURATION_S`, `MAX_DURATION_S`) |
| | `INVALID_ARGUMENTS` | Tham số `submit_scenario` không đúng schema (graph.py) |
| | `PEDESTRIAN_OFF_EDGE`, `PARKED_MOVES`, `PEDESTRIAN_LANE_CHANGE` | Người đi bộ thiếu `road_edge`; xe đỗ có tốc độ hoặc hành động; người đi bộ đổi làn |
| Vị trí | `EGO_LANE_NOT_FOUND`, `ACTOR_OFF_ROAD`, `NO_SUCH_LANE` | Không có làn tại vị trí, `ds_m` ra ngoài đoạn đường, không có làn ở `lane_offset` |
| | `NO_ROAD_EDGE` | Mép đường ở phía `road_edge` không đặt được người đi bộ hoặc xe đỗ (mục 6.3) |
| | `PEDESTRIAN_FAR_SIDE` | Người đi bộ phải băng qua làn xe chạy khác trước khi vào làn ego (mục 6.3) |
| | `PEDESTRIAN_ON_CURVE` | 30 m đường ego chạy tới chỗ người đi bộ băng qua đổi hướng quá 10° (`CROSSING_STRAIGHT_M`, `CROSSING_MAX_TURN_DEG`): trên đường cong ego rẽ còn người đi bộ chạy thẳng, nên chỗ gặp nhau bị lệch (trên CARLA người đi bộ chạm hông xe) |
| | `ROAD_EDGE_IN_JUNCTION` | Người đi bộ hoặc xe đỗ ở mép đường nằm trong giao lộ hoặc cách giao lộ dưới 5 m (cộng nửa thân xe): trong giao lộ các làn khác cắt ngang lề nên không có mép đường |
| Vật lý | `SPEED_LIMIT`, `ACCELERATION_LIMIT`, `LANE_CHANGE_TOO_FAST` | Vượt `LIMITS` của loại xe |
| Mô phỏng | `ALREADY_IN_EGO_LANE`, `EGO_LANE_NOT_ADJACENT`, `NO_TARGET_LANE`, `ACTOR_LANE_NOT_FOUND`, `EGO_RUNS_OUT_OF_ROAD`, `ACTOR_RUNS_OUT_OF_ROAD` | Lỗi khi chạy mô phỏng (simulate.py) |
| | `INITIAL_OVERLAP` | Hai xe chồng lên nhau lúc bắt đầu |
| Sự cố | `NO_INCIDENT` | Tác nhân gây sự cố không bao giờ vào đường đi của ego |
| | `CUT_IN_TOO_FAR` | Hành vi họ cut-in: khoảng cách lúc vào làn > max(`CUT_IN_MIN_GAP_M = 6.0` m, `CUT_IN_HEADWAY_S = 1.0` s × tốc độ ego) |
| | `INCIDENT_TOO_MILD` | Không va chạm và TTC nhỏ nhất > `TTC_CRITICAL_S = 3.0` s, hoặc xảy ra sau `duration_s − MIN_OBSERVE_S` (1.0 s) |
| | `INCIDENT_OUT_OF_VIEW` | Sự cố cách ego hơn `MAX_VIEW_M = 60` m |
| | `SIDE_INCIDENT` | Xe khác va chạm ego hoặc có TTC < `SIDE_TTC_S = 1.0` s |
| Khớp case | `PLAN_ACTOR_MISMATCH`, `PLAN_ACTOR_MISSING` | Sai loại tác nhân gây sự cố, thiếu xe phụ |
| | `PLAN_SPEED_MISMATCH` | Tốc độ ego ngoài `speed_bounds()` của case |
| | `PLAN_BEHAVIOUR_MISMATCH` | Cấu trúc không đúng hành vi (làn xuất phát, đổi làn, phanh, xe che khuất...) |
| | `REAR_INCIDENT` | Sự cố xảy ra phía sau ego |
| | `PLAN_ROAD_MISMATCH` | Đường không đúng loại: `curve`/`straight` theo độ đổi hướng 15° trong 120 m; giao lộ hoặc ngã tư phía trước |
| | `INCIDENT_NOT_AT_JUNCTION` | Sự cố ngoài khoảng 40 m trước tới 15 m trong giao lộ |
| Mức độ khó | `NO_HAZARD_MOMENT` | Không xác định được lúc nguy hiểm xuất hiện |
| | `INCIDENT_UNAVOIDABLE` | `t_avail < 0` |
| | `DIFFICULTY_MISMATCH` | `t_avail` ngoài khoảng của mức cần đạt |
| Tự chỉnh | `TUNING_TRIED` | Đã tự chỉnh số liệu mà vẫn còn lỗi: LLM PHẢI sửa cấu trúc |

### 9.3. Tự chỉnh số liệu (`tune`)

`tune` chạy sau mỗi lần nộp và trong `run_variant`.

1. `tune` gọi `check`. Một số lỗi đi kèm bản sửa chỉ đổi số liệu, đã thử bằng mô phỏng (`fix`): `ACCELERATION_LIMIT`, `LANE_CHANGE_TOO_FAST`, `NO_SUCH_LANE` (đổi sang phía có làn), `ALREADY_IN_EGO_LANE`/`EGO_LANE_NOT_ADJACENT` (họ cut-in), `CUT_IN_TOO_FAR`, `INCIDENT_TOO_MILD`, `INCIDENT_NOT_AT_JUNCTION`.
2. `tune` áp bản sửa đầu tiên rồi kiểm tra lại. Tối đa `MAX_TUNING_ROUNDS = 4` vòng.
3. Nếu kịch bản hợp lệ và ego không phản ứng va chạm sớm hơn thời điểm kết thúc ít nhất `COLLISION_SPARE_S = 1.5` s, `tune` trả kịch bản.
4. Nếu không, `tune` gọi `solve` ([solve.py](../agent/app/scenario/solve.py)).
5. `solve` tìm cục bộ có seed trên mọi số liệu của cấu trúc: vị trí ego dọc làn (±150 m), tốc độ ego trong dải, `ds_m` (−80 đến 100 m), tốc độ tác nhân, thời điểm, tốc độ đích, gia tốc, thời gian đổi làn, thời lượng.
6. `solve` ưu tiên kịch bản bền với sai lệch CARLA: hành động sớm/muộn 0.3 s, tốc độ lệch 5 %, không xuất phát trong giao lộ, khoảng cách lúc spawn ≥ 2.0 m.
7. Tìm ngẫu nhiên bước theo tỉ lệ toàn dải của mỗi số, trong khi mức khó yêu cầu thường chỉ đúng trong khoảng 1 m hoặc 0.1 s (xe dừng cách 26–28 m ở 50 km/h). Hết vòng tìm mà chưa hợp lệ, `_refine_difficulty` đổi từng số một (`ds_m`, thời điểm hành động, `run_up_m`, tác nhân gây sự cố trước): quét `REFINE_POINTS = 24` điểm trên toàn dải rồi chia đôi tối đa `REFINE_HALVINGS = 8` lần quanh chỗ t_avail cắt giữa mức yêu cầu, hoặc chỗ t_avail không còn đo được. Mỗi số bắt đầu từ kịch bản gần hợp lệ nhất đã gặp; kịch bản chỉ sai mức khó đứng trước kịch bản còn lỗi khác.
8. Chi phí: kịch bản đúng sự cố nhưng sai mức khó (`ISSUE_COST / 2` + 10 × độ lệch giây), sai độ bền va chạm hoặc thiếu lead-in (`ISSUE_COST / 4`) luôn thấp hơn kịch bản còn một lỗi khác (`ISSUE_COST = 100`). Như vậy search không đổi một kịch bản đúng hành vi lấy kịch bản sai hành vi.
9. Xe tác nhân không có thời điểm xuất phát `speed_kmh` > 0 và không có hành động nào (xe dừng, xe hỏng) giữ `speed_kmh = 0` khi tìm.
10. Khi kế hoạch không cần giao lộ hoặc làn kề, `sites` xếp trước các vị trí còn ít nhất `ROOM_AHEAD_M = 40` m tới giao lộ kế tiếp.
11. Nếu vị trí hiện tại không dựng được, `solve` thử tối đa `MAX_SITES = 6` vị trí khác cùng tag. Giới hạn: `MAX_EVALUATIONS = 400` lần đánh giá mỗi vị trí, `TIME_LIMIT_S = 15.0` s mỗi lần gọi.

Ghi chú của `solve` trong `tuning` bắt đầu bằng `SOLVER:`. `check` vẫn là bên quyết định hợp lệ duy nhất.

## 10. Mức độ khó và `t_avail`

Code: `hazard_s`, `t_avail`, `level_of`, `measure_difficulty` trong [check.py](../agent/app/scenario/check.py).

Định nghĩa: `t_avail` là độ trễ lớn nhất, tính từ lúc nguy hiểm xuất hiện, mà ego vẫn tránh được tác nhân gây sự cố nếu sau độ trễ đó ego phanh hết lực.

Lực phanh: `a_phys = min(MAX_BRAKE_MPS2, max_brake_mps2)`. `MAX_BRAKE_MPS2 = 8.8` m/s². `max_brake_mps2` là trường của blueprint ego trong catalog. Bridge đo trường này trên CARLA khi thu thập catalog ([carla_catalog.py](../bridge/scenario_forge_bridge/carla_catalog.py)). Catalog không có giá trị: `a_phys = 8.8` m/s².

Lúc nguy hiểm xuất hiện (`hazard_s`):

| Hành vi | Thời điểm |
|---|---|
| Họ cut-in (`cut_in`, `cut_in_brake`, `overtake_cut_in`, `occluded_cut_in`, `weaving`) | Lúc tác nhân bắt đầu đổi làn |
| `sudden_brake` | max(lúc tác nhân bắt đầu phanh/giảm tốc, lúc tác nhân vào tầm nhìn) |
| `cut_out_reveal` | max(lúc xe phụ bắt đầu đổi làn, lúc tác nhân vào tầm nhìn) |
| `slow_vehicle`, `stopped_vehicle` | Lúc tác nhân vào tầm nhìn |
| `pedestrian_crossing`, `occluded_pedestrian` | Lúc người đi bộ bắt đầu bước (hành động `speed` đầu tiên có tốc độ > 0), khi đó cách đầu ego trong (0, 60] m. Tốc độ tại T0 là tốc độ đi bộ từ lúc đó (`at_hazard`) |

Tầm nhìn: tác nhân nằm trong đường đi của ego, phía trước, khoảng cách ≤ `VIEW_M = 60.0` m ([simulate.py](../agent/app/scenario/simulate.py)).

Cách tính:

1. Mô phỏng ego phanh với `a_phys` ngay tại `hazard_s`. Vẫn va chạm: `t_avail = −0.01` s (`UNAVOIDABLE`).
2. Mô phỏng ego phanh tại `hazard_s + 1.75` s. Không va chạm: `t_avail = 1.75` s (`EASY`).
3. Còn lại: tìm nhị phân trên [0, 1.75] s, bước `T_AVAIL_STEP_S = 0.01` s.

| Mức (`DangerLevel`) | Tên hiển thị | `t_avail` (s) | Khoảng agent giữ lại (s) |
|---|---|---|---|
| `LOW` | Trung bình | 1.25 – 1.75 | 1.30 – 1.70 |
| `MEDIUM` | Khó | 0.95 – 1.25 | 1.00 – 1.20 |
| `HIGH` | Rất khó | 0.75 – 0.95 | 0.80 – 0.90 |
| `CRITICAL` | Vượt người lái | 0 – 0.75 | 0.05 – 0.70 |

Khoảng giữ lại thu hẹp mỗi đầu `LEVEL_MARGIN_S = 0.05` s, để sai lệch nhỏ trên CARLA không đổi mức. Khi request không nêu `difficulty`, agent giữ mọi `t_avail` trong [0.05, 1.70] s.

`ScenarioPlan.metrics` lưu `hazard_s`, `t_avail_s`, `brake_mps2`. `danger_level` và `danger_reason` (tiếng Việt) đi vào kết quả Backend lưu.

## 11. Lead-in

Mục đích: ego và mọi xe chạy ổn định ít nhất `MIN_LEAD_S = 4.0` s ([check.py](../agent/app/scenario/check.py)) trước lúc nguy hiểm xuất hiện (T0). Cả hệ thống ADAS đang thử (nhận diện, bám mục tiêu, lập kế hoạch, điều khiển) cần thời gian này để khởi động xong. Nếu sự cố đến quá sớm, ví dụ nhận diện mới có vài khung hình nên chưa phân biệt được mục tiêu đang chạy hay đang dừng, thì phản ứng muộn là lỗi của kịch bản chứ không phải của ADAS. Trước đây giá trị là 2 s và có thể bị rút về 0.

Quy tắc (`lead_in`):

1. `lead = max(0, MIN_LEAD_S − hazard_s)`, làm tròn lên theo bước 0,1 s.
2. Với mỗi xe đang chuyển động (ego và tác nhân có tốc độ > 0), agent lùi điểm xuất phát trên chính làn của xe một đoạn `tốc độ × lead`.
3. Nếu làn phía sau một xe không đủ dài hoặc đi qua giao lộ, agent không rút ngắn `lead`. Kịch bản bị loại với lỗi `NO_WARM_UP`; solver và LLM phải chọn vị trí ego khác. Lý do loại đoạn qua giao lộ: trên CARLA, mỗi xe tự chọn hướng khi qua giao lộ, nên có thể tới điểm sự cố khác kế hoạch.
4. Xe đứng yên giữ nguyên điểm xuất phát.

Kết quả: `lead_in_s` và `lead_in_starts` trong `ScenarioPlan`. XOSC cộng `lead_in_s` vào mọi mốc thời gian. Mô phỏng và `t_avail` vẫn đo trên mốc thời gian gốc.

## 12. Render XOSC

Code: `render_xosc` trong [render.py](../agent/app/scenario/render.py). Đầu vào: `ScenarioPlan` đã kiểm tra. Đầu ra: XML và SHA-256.

| Phần XOSC | Nội dung |
|---|---|
| `FileHeader` | `revMajor=1`, `revMinor=0`, `author="Scenario Forge agent"` |
| `ParameterDeclarations` | `critical_actor` (string) và `incident_start_s` (double). Storyboard không dùng hai tham số này. Có `plan.ads_start`: thêm `sf_ads` (string, JSON của `AdsStart`) và `sf_t0_elapsed` (double, `-1000000`), xem mục 12.1 |
| `RoadNetwork/LogicFile` | Tên map |
| `Entities` | Ego tên `hero` (property `type=ego_vehicle`); mỗi tác nhân một `ScenarioObject` tên theo id, property `type=simulation`; người đi bộ là `Pedestrian` (`model` = blueprint `walker.*`); nền tên `parked<n>`, `bystander<n>` |
| `Init` | `EnvironmentAction`; ego và mỗi xe trên làn `TeleportAction` tới `WorldPosition` lấy từ `plan.start_poses` (điểm lead-in trên đúng đường làn mô phỏng đã chạy, tọa độ CARLA, do `start_poses` trong check tính), và `SpeedAction` dạng step. ScenarioRunner không phải tự đổi `LanePosition` sang tọa độ, nên ego không lệch vài mét ở chỗ nối đường. Tác nhân ở mép đường và nền: `WorldPosition` với `y` và `h` đổi dấu so với CARLA (OpenSCENARIO là hệ tay phải), `h` tính bằng radian; người đi bộ đặt cao hơn mặt đất `WALKER_DROP_M = 1.0` m rồi rơi xuống, không kẹt trong bó vỉa |
| `Story/Act` | Mỗi tác nhân một `ManeuverGroup`; mỗi hành động một `Event` có `SimulationTimeCondition` = `at_time_s + lead_in_s` |
| ManeuverGroup `Timeline` | Event `HoldUntilEnd` bắt đầu tại `duration_s + lead_in_s`, giữ Act chạy tới hết thời lượng |
| Act `StopTrigger` | Hết thời gian, hoặc ego va chạm (`CollisionCondition`), hoặc ego đứng yên `STAND_STILL_S = 2.0` s (`StandStillCondition`) |
| Storyboard `StopTrigger` | Hết thời gian, hoặc ego va chạm; một nhóm `criteria_*` riêng (CollisionTest, KeepLaneTest, RunningRedLightTest, RunningStopTest, OnSidewalkTest, WrongLaneTest) |

CARLA `role_name` của mỗi xe bằng tên `ScenarioObject` (`hero` hoặc id tác nhân). ScenarioRunner 0.9.15 và 0.9.16 đặt `role_name` từ tên này trong `CarlaDataProvider.create_blueprint`. Property `role_name` trong XOSC chỉ vào `args`, không ghi đè. Bridge dựa vào quy tắc này để so va chạm với `critical_actor`.

`incident_start_s` = thời điểm hành động sớm nhất của tác nhân gây sự cố + `lead_in_s`. Tác nhân không có hành động (`slow_vehicle`, `stopped_vehicle`): `incident_start_s = lead_in_s`.

Hành động:

| `type` | XOSC |
|---|---|
| `speed` | `SpeedAction` tuyến tính; thời gian = chênh lệch tốc độ / gia tốc. Người đi bộ: dạng step |
| `brake_to_stop` | `SpeedAction` về 0; gia tốc mặc định = `max_decel_mps2` của loại xe |
| `lane_change` | `LaneChangeAction` theo quãng đường = tốc độ lúc bắt đầu × `duration_s` (tối thiểu 1 m); làn đích `RelativeTargetLane` ±1 |

Môi trường:

| Thuộc tính | Quy tắc |
|---|---|
| `TimeOfDay` | `2020-06-01T<giờ>`; giờ theo preset hoặc theo `LIGHTING_HOUR` |
| `cloudState` | `rainy` khi có mưa; `cloudy` khi có mây; còn lại `free` |
| `Sun.elevation` | 0.8 khi 6 ≤ giờ < 18; còn lại −0.2 |
| `Fog.visualRange` | 80 m khi có sương mù hoặc bụi; còn lại 100000 m |
| `Precipitation` | `rain`, cường độ 0.7 khi có mưa; còn lại `dry` |
| `RoadCondition.frictionScaleFactor` | 1.0 (khô) hoặc 0.8 (ướt, khi có mưa hoặc `wet`) |

Bộ test [test_scenario.py](../agent/tests/test_scenario.py) kiểm tra XOSC bằng `xmllint` theo [OpenSCENARIO_1_0.xsd](../agent/knowledge/schemas/OpenSCENARIO_1_0.xsd). Agent không kiểm tra XSD khi chạy.

### 12.1. Xuất phát đứng yên cho ADS (`ads_start`, [ads.py](../agent/app/scenario/ads.py))

Lần kiểm tra no-brain bắt đầu mọi xe đã chạy đúng tốc độ (lead-in). ADS xuất phát từ đứng yên. `check` tính thêm `plan.ads_start` (`AdsStart` trong [spec.py](../agent/app/scenario/spec.py)) để Bridge chạy lần có ADS mà T0 vẫn đúng tốc độ và tình huống của prompt:

| Trường | Cách tính |
|---|---|
| Thời điểm đồng bộ | `sync_s` = min(`hazard_s`, thời điểm của mọi hành động). Trước thời điểm này mọi xe chạy đều, nên cả cảnh chỉ phụ thuộc vị trí của ego |
| `gate` | Pose của ego tại thời điểm đồng bộ, trên đường làn mô phỏng. `gate_time_s` = `sync_s + lead_in_s` |
| `ego` | Điểm xuất phát, lùi `run_up_m(v) = v²/(2·ADS_ACCEL_MPS2) + v·ADS_STEADY_S` so với `gate` (`ADS_ACCEL_MPS2 = 1.5`, `ADS_STEADY_S = 4.0`) |
| `route` | Điểm mỗi `ROUTE_STEP_M = 5` m từ điểm xuất phát tới hết thời lượng kịch bản + `ROUTE_TAIL_M = 30` m. Được đi qua giao lộ |
| `speed_mps`, `tolerance_mps` | Tốc độ ego của prompt; dung sai `HAZARD_SPEED_TOLERANCE_KMH` |
| `actors` | Mỗi xe trên làn đang chạy (không có `pose`, tốc độ > 0): `ratio` = tốc độ của xe / tốc độ ego; xuất phát lùi `ratio × run_up` so với vị trí của nó tại thời điểm đồng bộ (`gate`); có `route` riêng. Người đi bộ, xe đỗ, nền đứng tại chỗ |

Làn phía sau quá ngắn: `ads_start = None`. Đây không phải lỗi kiểm tra (bản đồ thử của test có đường ngắn). Bridge từ chối chạy ADS `cruise` cho case đó (`ADS_START_UNAVAILABLE`).

## 13. Kiểm tra trên CARLA

Mục đích: xác nhận kịch bản cũng tạo sự cố trên CARLA. Một kịch bản chỉ hợp lệ khi ego không phản ứng va chạm với tác nhân gây sự cố.

Kênh: Bridge mở WebSocket tới `/v1/bridge/ws` vì Bridge nằm sau NAT. Agent giữ các kết nối trong `BridgeRegistry` (bộ nhớ của tiến trình). Một Bridge kết nối lại thì kết nối mới thay kết nối cũ (mã đóng 4000).

Giao thức (`bridges.py`):

| Hướng | Thông điệp | Trường |
|---|---|---|
| agent → Bridge | `agent.welcome` | `bridge_uid` |
| agent → Bridge | `validate.request` | `request_id`, `xosc`, `xosc_sha256`, `timeout_s` |
| Bridge → agent | `validate.result` | `request_id`, `status` (`ok`/`error`), `collision`, `collision_count`, `collision_with`, `scenario_duration_s`, `wall_time_ms`, `error_code`, `error_message`, `trace_gz_b64` |

Agent chờ `timeout_s + WAIT_MARGIN_S` (60 s). Phía Bridge chạy XOSC với ego không phản ứng và chấm theo `critical_actor`: `collision = true` chỉ khi vật đầu tiên ego va chạm là tác nhân gây sự cố. Chi tiết phía Bridge: [07-bridge-va-chay-kich-ban.md](07-bridge-va-chay-kich-ban.md).

Chế độ `AGENT_CARLA_VALIDATION`:

| Chế độ | Không có `validator_bridge_uid` | Bridge không trả kết quả (`BRIDGE_NOT_CONNECTED`, `VALIDATION_TIMEOUT`, `BRIDGE_DISCONNECTED`) |
|---|---|---|
| `off` | Không kiểm tra CARLA | Không kiểm tra CARLA |
| `optional` (mặc định) | Bỏ qua, lưu theo mô phỏng | Bỏ qua, lưu theo mô phỏng, `carla_validation.ran = false` |
| `required` | Case lỗi `CARLA_VALIDATION_UNAVAILABLE` | Case lỗi `CARLA_VALIDATION_UNAVAILABLE` |

Kết quả khi Bridge có trả lời (`_carla_validate` trong [graph.py](../agent/app/graph.py)):

| Kết quả | Hành động |
|---|---|
| Chạy được, `collision = true` | Kịch bản hợp lệ. Agent giữ `carla_validation` và trace |
| Chạy được, không va chạm hoặc va chạm vật khác | Lỗi `NO_COLLISION_IN_CARLA` gửi lại LLM, kèm vật ego va chạm nếu có |
| ScenarioRunner lỗi (chạy lại tối đa `CARLA_RUN_TRIES = 2` lần) | `CARLA_SPAWN_FAILED` khi thông điệp chứa `Cannot spawn actor` hoặc `Unable to add actors`; còn lại `CARLA_RUN_FAILED`. Gửi lại LLM, gợi ý chọn `ego.start` khác |

Với `run_variant` và fallback, lỗi CARLA không gửi cho LLM: agent thử lần kế tiếp hoặc vị trí kế tiếp.

## 14. Biến thể (`run_variant`)

`run_variant` ([graph.py](../agent/app/graph.py)) dựng một case kế hoạch không cần LLM.

1. Agent lấy `ScenarioSpec` của anchor. Agent thay tiêu đề và tốc độ ego theo case.
2. Agent đọc lại dải tốc độ tại điểm xuất phát của anchor (`at_start`).
3. Agent gọi `tune` với seed của case. Thời tiết, ánh sáng và mức độ khó lấy từ case kế hoạch.
4. Kịch bản hợp lệ: agent chạy CARLA, rồi lưu như case do LLM dựng.
5. Chưa đạt: agent thử lại với seed `seed + 1000 × lần thử`. Tối đa `VARIANT_TRIES = 2` lần.
6. Hết lần thử: case lỗi `VARIANT_UNREACHABLE`.

Sự kiện `case_done` của biến thể có `usage` bằng 0 vì biến thể không gọi LLM.

## 15. Mã lỗi dừng phiên và mã lỗi case

### 15.1. Dừng cả phiên sinh (sự kiện `rejected` hoặc `failed`)

| Mã | Sự kiện | Nguyên nhân trong code |
|---|---|---|
| `PROMPT_INCOMPLETE` | `rejected` | Mô tả thiếu tác nhân hoặc tình huống |
| `UNSUPPORTED_REQUIREMENT` | `rejected` | Mô tả có phần agent không dựng được |
| `PLAN_FAILED` | `failed` | LLM không trả đánh giá hợp lệ sau 2 lượt |
| `NO_BUILDABLE_CASE` | `failed` | Các map đã chọn không dựng được tình huống với các lựa chọn hiện có |
| Mã lỗi LLM (mục 16) | `failed` | Lỗi khi gọi OpenAI ở bước ASSESS |

### 15.2. Lỗi một case (sự kiện `case_failed`)

| Mã | Nguyên nhân |
|---|---|
| `NO_VALID_PLAN` | Hết lượt nộp và fallback không có kịch bản hợp lệ. `message` chứa các lỗi cuối |
| `CARLA_VALIDATION_UNAVAILABLE` | Chế độ `required` và CARLA không có kết quả. Dừng cả họ |
| `SAVE_FAILED` | Backend không lưu được kịch bản |
| `VARIANT_UNREACHABLE` | Biến thể không đạt sau `VARIANT_TRIES` lần |
| `FAMILY_UNBUILDABLE` | Các anchor của họ đều lỗi |
| `GENERATION_FAILED` | Ngoại lệ không lường trước trong một case |
| Mã lỗi LLM (mục 16) | Lỗi OpenAI khi dựng anchor. Các mã thuộc `SERVICE_CODES` dừng cả họ |

## 16. LLM và model

Chọn key và model (`from_settings` trong [client.py](../agent/app/llm/client.py)):

| Request có `llm` | Key | Model |
|---|---|---|
| Có | `llm.api_key` của người dùng | `llm.model` người dùng chọn |
| Không | `OPENAI_API_KEY` của agent | `AGENT_MODEL_NAME` (mặc định `gpt-4o-mini`) |

Backend quyết định có gửi `llm` hay không (`resolve` trong [llm/service.py](../backend/app/modules/llm/service.py)). Chi tiết: [03-backend.md](03-backend.md).

Client `OpenAILLM`:

- Timeout 30 s, `max_retries = 2`.
- Gửi `tool_choice = "required"` ở composer; mỗi lượt PHẢI gọi tool.
- Gửi `parallel_tool_calls = true` và `temperature = 0`. Khi API trả 400 với mã `unsupported_parameter` hoặc `unsupported_value` cho một trong hai tham số, client bỏ tham số đó và gửi lại.
- Mỗi họ kịch bản dùng một client mới (`new_llm()`).

Mã lỗi LLM:

| Mã | Điều kiện | Thuộc `SERVICE_CODES` |
|---|---|---|
| `OPENAI_NOT_CONFIGURED` | Không có key | Không |
| `LLM_QUOTA_EXHAUSTED` | 429 với `insufficient_quota` hoặc `credit_balance_exhausted` | Có |
| `LLM_RATE_LIMITED` | 429 khác | Có |
| `LLM_AUTH_FAILED` | Key không hợp lệ | Có |
| `LLM_MODEL_UNSUPPORTED` | Model không tồn tại, hoặc model không hỗ trợ tool calling | Có |
| `LLM_UNAVAILABLE` | Lỗi kết nối hoặc timeout | Có |
| `LLM_API_ERROR_<status>` | Lỗi HTTP khác | Không |
| `LLM_EMPTY_RESPONSE`, `LLM_REFUSAL`, `LLM_NO_TOOL_CALL` | Trả lời rỗng, từ chối, không gọi tool | Không |

## 17. Cấu hình

Agent đọc biến môi trường và file `.env` ở thư mục gốc repo (`Settings` trong [config.py](../agent/app/config.py)).

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `OPENAI_API_KEY` | rỗng | Key hệ thống |
| `AGENT_MODEL_NAME` | `gpt-4o-mini` | Model dùng với key hệ thống |
| `AGENT_API_KEY` | rỗng | Khóa Backend gửi trong `X-API-Key`; agent cũng gửi khóa này khi gọi Backend. Rỗng: agent không kiểm tra |
| `BACKEND_URL` | rỗng | URL Backend, ví dụ `http://backend:8000`. Bắt buộc để sinh |
| `BRIDGE_AGENT_SECRET` | rỗng | Secret kiểm tra token Bridge. PHẢI trùng `BRIDGE_AGENT_SECRET` của Backend |
| `AGENT_CARLA_VALIDATION` | `optional` | `off`, `optional`, `required` (mục 13) |
| `AGENT_CARLA_VALIDATION_TIMEOUT_S` | 120 | Giới hạn một lần chạy ScenarioRunner trên Bridge (s) |
| `AGENT_LOG_LEVEL` | `INFO` | `INFO`: mọi lượt LLM, tool, kiểm tra. `DEBUG`: thêm prompt hệ thống và XOSC |
| `AGENT_LOG_MAX_CHARS` | 4000 | Độ dài tối đa một giá trị trong log. 0: không cắt |
| `PORT` | 8100 | Cổng uvicorn trong [Dockerfile](../agent/Dockerfile) |

Biến phía Backend liên quan: `AGENT_SERVICE_URL`, `AGENT_API_KEY`, `AGENT_BRIDGE_WS_URL`, `BRIDGE_AGENT_SECRET`, `agent_timeout_seconds` (mặc định 600 s) trong [config.py](../backend/app/shared/config.py). Chi tiết vận hành: [09-van-hanh.md](09-van-hanh.md).

Agent PHẢI chạy một worker uvicorn (`--workers 1`). `BridgeRegistry` giữ kết nối Bridge trong bộ nhớ của một tiến trình.

## 18. Log, kiểm thử, eval

Log: logger `agent` ghi ra stdout ([logs.py](../agent/app/logs.py)). Mỗi dòng có `session_id`. Nội dung log viết bằng tiếng Việt.

Kiểm thử: thư mục [agent/tests/](../agent/tests/). CI chạy trong thư mục `agent/`: `ruff check .` rồi `pytest`. Chi tiết: [10-kiem-thu.md](10-kiem-thu.md).

Eval bước ASSESS với model thật:

```bash
cd agent && OPENAI_API_KEY=sk-... python -m eval.run_assess [--model gpt-4o-mini] [--out report.json]
```

Script đọc các case trong [agent/eval/prompts/](../agent/eval/prompts/) (`ambiguous`, `clear`, `context_only`, `english`, `numbers`, `unsupported`). Mỗi case có `prompt`, `form_actor_types` (tùy chọn), `expect`. Script in PASS/FAIL từng case, tổng token, và trả mã thoát 0 khi mọi case đạt.

## 19. Giới hạn đã biết

| Giới hạn | Căn cứ trong code |
|---|---|
| Chỉ có xe trên làn cùng chiều với ego, xe đỗ ở mép đường và một người đi bộ đi thẳng từ mép đường sát làn ego (phía gần) vào làn ego. Không có người đi bộ băng qua từ phía xa (qua làn khác trước), xe ngược chiều, ego rẽ, nhóm người cùng băng qua, nền di chuyển | `PLACEMENT` (capabilities.py); thông báo `UNSUPPORTED_REQUIREMENT` (planner.py) |
| `occluded_pedestrian` lấy T0 là lúc người đi bộ bắt đầu bước, trước lúc người đó ra khỏi bóng xe đỗ: `t_avail` dài hơn thời gian ego thực sự nhìn thấy | `hazard_s` (check.py) |
| Vị trí người đi bộ và nền tính từ mép làn xe chạy; vỉa hè cao hơn mặt đường và chiều rộng vỉa hè không có trong catalog | scene.py |
| Chỉ hỗ trợ OpenAI | [client.py](../agent/app/llm/client.py) |
| Mô phỏng là động học, bước 0.1 s. Kết quả trên CARLA có thể khác; CARLA là bước xác nhận cuối | simulate.py, `_carla_validate` |
| `t_avail` dùng cùng `a_phys` cho mọi thời tiết. `friction_scale_factor` chỉ ghi vào XOSC | `braking_mps2` (check.py), render.py |
| Ở chế độ `optional`, case có thể được lưu khi Bridge không trả kết quả. Case đó không có trace xem trước | `_carla_validate` (graph.py) |
| Kết nối Bridge nằm trong bộ nhớ một tiến trình. Không chạy được nhiều worker hoặc nhiều bản agent | api.py, Dockerfile |
| Agent không lưu checkpoint của graph. Backend đánh dấu FAILED mọi phiên sinh còn GENERATING khi khởi động lại | `build_graph` không dùng checkpointer (graph.py); `fail_interrupted_sessions` ([builder/service.py](../backend/app/modules/builder/service.py)) |
| Agent không kiểm tra XOSC theo XSD khi chạy; chỉ bộ test kiểm tra | test_scenario.py |
| Số case của một phiên sinh không có giới hạn trên trong code. Số case tăng theo số map, hành vi, loại tác nhân, nhóm thời tiết và mức độ khó | coverage.py |
