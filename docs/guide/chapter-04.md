---
title: "Xây dựng AI Agent với LangGraph"
weight: 4
---

# Chương 4: Xây dựng AI Agent với LangGraph

Agent của Scenario Forge (`agent/`) biến một mô tả tiếng Việt thành file OpenSCENARIO chạy được trên CARLA. Tình huống được hỗ trợ: một hay nhiều xe (ô tô, van, xe tải, xe buýt, xe máy, xe đạp) gây sự cố trên làn cùng chiều với ô tô ego. Chương này giải thích vì sao agent được thiết kế như một **workflow có kiểm soát** chứ không phải một vòng ReAct tự do, và từng bước làm gì.

---

## 4.1 Workflow có kiểm soát thay vì agent tự do

Một kịch bản kiểm thử sai (xe đặt lệch làn, sự cố không xảy ra, thời tiết không tồn tại trên CARLA) còn tệ hơn không có kịch bản. Vì vậy agent tuân theo ba nguyên tắc:

1. **LLM chỉ làm phần cần hiểu ngôn ngữ và cần sáng tạo:** đánh giá mô tả, lập khung các case, dựng từng case từ dữ liệu tool trả, chấm mức nguy hiểm.
2. **Mọi dữ kiện về map đều lấy từ dữ liệu thật:** vị trí từ lane graph của snapshot, blueprint và preset thời tiết từ catalog.
3. **Mọi đầu ra của LLM đều được code kiểm tra lại** (mô phỏng, rồi chạy thật trên CARLA) trước khi lưu; sai thì gửi lỗi kèm số đo lại cho LLM.

LangGraph phù hợp vì cho phép vẽ rõ luồng, có nhánh sửa lỗi lặp lại có giới hạn, và tách dữ liệu lớn khỏi state.

---

## 4.2 Sơ đồ: planner rồi graph cho từng case

```mermaid
flowchart TD
    subgraph P[Planner — một lần mỗi phiên]
        A1[assess_prompt<br/>LLM: tác nhân, tình huống, bối cảnh] -->|thiếu / không hỗ trợ| RJ([rejected])
        A1 --> A2[submit_plan<br/>LLM: target_count CasePlan]
    end
    A2 -->|mỗi case, 3 song song| S
    subgraph G[LangGraph — mỗi case]
        S([START]) --> L[llm<br/>gọi tool]
        L -->|đọc map| T[tools<br/>find_locations, describe_location]
        T --> L
        L -->|submit_scenario| B[build_xosc<br/>mô phỏng, chỉnh số, XOSC,<br/>kiểm CARLA, chấm nguy hiểm]
        B -->|chưa hợp lệ| L
        B -->|hợp lệ| SV[save<br/>lưu qua Backend]
        B -->|hết lượt / lỗi bắt buộc| E([END])
        SV --> E
    end
```

Planner nằm trong `agent/app/llm/planner.py`; graph nằm trong `agent/app/graph.py` (4 node: `llm`, `tools`, `build_xosc`, `save`). `agent/app/service.py` nối hai phần: `generate` cho một case, `run_builder` cho một phiên Builder (NDJSON: `plan` | `rejected` | `failed`, rồi `case_done` / `case_failed`, `heartbeat`, `done`).

---

## 4.3 Các bước

### Planner: assess_prompt và submit_plan (LLM)

Mỗi bước là một tool bắt buộc gọi (`pydantic_function_tool`, `tool_choice` chỉ định đúng tool đó).

- `assess_prompt` (tối đa 2 lượt): trích **nguyên văn** cụm từ chỉ tác nhân và tình huống (động từ gây sự cố), các hành vi tình huống đó có nghĩa, phần không hỗ trợ, và bối cảnh có nói (thời tiết, ánh sáng, loại đường, phía, tốc độ ego, kết quả mong đợi). Code kiểm tra câu trích có thật trong mô tả.
- **Thiếu bối cảnh không bao giờ chặn sinh kịch bản.** Chỉ chặn khi thiếu tác nhân hoặc tình huống (`PROMPT_INCOMPLETE`, kèm câu hỏi gợi ý) hoặc có yêu cầu ngoài miền hỗ trợ như người đi bộ, xe ngược chiều, tuyết (`UNSUPPORTED_REQUIREMENT`). Loại tác nhân tick trong form cũng tính là có tác nhân.
- `submit_plan` (tối đa 3 lượt): đúng `target_count` `CasePlan` (map, hành vi, loại xe, đường, phía, tốc độ ego, preset thời tiết, ánh sáng, kết quả mong đợi). Code kiểm tra khung với dữ liệu từng map và kiểm tra các chiều mô tả không nói được trải đều; sai thì trả danh sách lỗi để LLM sửa.

Hành vi hỗ trợ (`scenario/plan.py`): `cut_in`, `cut_in_brake`, `overtake_cut_in`, `occluded_cut_in`, `weaving`, `sudden_brake`, `slow_vehicle`, `stopped_vehicle`, `cut_out_reveal`, `rear_approach`.

### llm và tools

- Node `llm` gọi model với `tool_choice="required"`, nên mỗi lượt đều là tool call. Tối đa 10 lượt; lượt cuối buộc gọi `submit_scenario`.
- Node `tools` trả lời mọi lệnh đọc map của lượt đó song song, từ lane graph trong bộ nhớ (không gọi Backend).
- `submit_scenario` mang một `ScenarioSpec`: ego (vị trí `road_id`/`lane_id`/`s` lấy từ `find_locations`, tốc độ), các tác nhân (blueprint, làn tương đối `lane_offset`, khoảng cách dọc `ds_m`, tốc độ) và hành động theo thời gian (`speed`, `lane_change`, `brake_to_stop`).

### build_xosc (code, trừ bước chấm nguy hiểm)

1. **Kiểm tra và mô phỏng** (`scenario/check.py`, `scenario/simulate.py`): dữ kiện có trong catalog, tác nhân nằm trên làn thật, không vượt giới hạn vật lý của loại xe, và mô phỏng động học bước 0.1 s với ego không phản ứng cho thấy sự cố thật sự xảy ra (tác nhân vào đường của ego với TTC ≤ 3 s, trong tầm nhìn 60 m, kịp quan sát kết quả). Thời lượng kịch bản 5–30 s. Kịch bản phải đúng khung của planner (loại xe, hành vi, phía, đường, tốc độ ego lệch tối đa 10 km/h).
2. **Tự chỉnh số** (`tune`, tối đa 4 vòng): lỗi chỉ do số (vị trí xuất phát, thời điểm, tốc độ) thì code tự áp bản sửa đã kiểm bằng mô phỏng; lỗi cấu trúc (làn, hành động, vị trí) thì gửi lại LLM.
3. **Xuất XOSC** (`scenario/render.py`): OpenSCENARIO 1.0, vị trí theo `LanePosition` (road, lane, s). Chi tiết dành riêng cho ScenarioRunner ở Chương 8.
4. **Kiểm trên CARLA** (`AGENT2_CARLA_VALIDATION` = `off` | `optional` mặc định | `required`): gửi XOSC cho Bridge của project chạy với ego không phản ứng; **phải va chạm**. Không va chạm ⇒ `NO_COLLISION_IN_CARLA` gửi lại LLM. ScenarioRunner lỗi ⇒ chạy lại 1 lần, rồi `CARLA_SPAWN_FAILED` / `CARLA_RUN_FAILED` gửi lại LLM. Bridge vắng: `optional` vẫn lưu theo mô phỏng, `required` thì case thất bại.
5. **Chấm mức nguy hiểm** (`llm/danger.py`, một lệnh LLM nhỏ): `LOW` / `MEDIUM` / `HIGH` / `CRITICAL` từ số đo (thời gian, khoảng cách còn lại, tốc độ áp sát) và điều kiện thời tiết, ánh sáng, đường. Không có câu trả lời thì case vẫn được giữ, không có mức.

Mỗi lần nộp sai, lỗi kèm số đo được trả về như kết quả của tool `submit_scenario`. Hết `max_proposal_attempts` (mặc định 5) hoặc hết lượt LLM mà vẫn sai ⇒ `NO_VALID_PLAN`.

### save (code)

Gọi `POST /api/v1/internal/agent/scenario-generations` (header `X-API-Key`) với XOSC, kế hoạch đã kiểm, số đo và trace CARLA. Backend lưu XOSC, lưu trace thành artifact `TRACE` làm bản xem trước, và (trong phiên Builder) tạo test case `PENDING`.

---

## 4.4 State và dữ liệu lớn

State của graph (`GraphState` trong `agent/app/contracts.py`) chỉ giữ: `session_id`, `seed`, danh sách message gửi model, số lượt LLM, số lần nộp, `pending_submit`, kịch bản đã dựng, token đã dùng, lỗi theo map, trạng thái. Catalog đầy đủ, lane graph của từng map, client LLM, client gọi Backend và kênh kiểm CARLA được truyền qua **runtime context** (`GraphContext`), không nằm trong state, để state không phình to. Chi tiết ở [State Management](langgraph/state.md).

---

## 4.5 Tool call

Graph có 2 tool đọc map và 1 tool nộp, khai báo bằng `pydantic_function_tool` (chế độ strict của OpenAI):

| Tool | Trả về |
|---|---|
| `find_locations` | vị trí xuất phát cho ego trên làn xe chạy, lọc theo tag đường, làn kề cùng chiều và độ dài, giao lộ phía trước, quãng đường đi tiếp; thứ tự xáo theo `seed` |
| `describe_location` | con đường của ego quanh một vị trí, mỗi 20 m theo trục `ds_m`: số làn cùng chiều hai bên, giao lộ, vạch kẻ, độ cong |
| `submit_scenario` | nộp `ScenarioSpec`; graph chuyển sang `build_xosc` |

Hai tool đọc map trả lời từ lane graph của snapshot trong request, không đi qua Backend. Lỗi của tool (map không thuộc request, vị trí không có làn, tham số sai) được trả cho model dưới dạng `{"error": ...}` thay vì làm hỏng cả lượt sinh. Chi tiết ở [Agent Tools](langgraph/tools.md).

---

## 4.6 Bài học khi làm việc với LLM

Model mặc định là `gpt-4o-mini` (`AGENT2_MODEL_NAME`); người dùng có thể dùng key và model của riêng mình ([docs/23](../23-user-llm-key.md)). Các cách xử lý dưới đây đều có trong code:

| Hiện tượng | Cách xử lý |
|---|---|
| Model coi "thiếu thông tin" là lý do chặn, hoặc tự bịa lý do | Chỉ chặn khi thiếu tác nhân / tình huống hoặc có yêu cầu ngoài miền; mọi lý do phải là câu trích nguyên văn, code kiểm tra câu trích có trong mô tả |
| Model lặp lại các lệnh đọc map sai và không chịu nộp | Giới hạn 10 lượt LLM, lượt cuối buộc `submit_scenario` |
| Model chọn cấu trúc đúng nhưng số sai (xuất phát quá xa, đổi làn quá muộn) | `tune`: code tự chỉnh số bằng mô phỏng, chỉ gửi lại LLM lỗi cấu trúc |
| Kịch bản đúng trên mô phỏng nhưng trên CARLA ego không va chạm, hoặc không đặt được xe | Chạy thật trên CARLA qua Bridge, trả `NO_COLLISION_IN_CARLA` / `CARLA_SPAWN_FAILED` kèm gợi ý sửa cho LLM |
| Kết quả kém đa dạng khi mô tả không nói rõ bối cảnh | Planner nhận `variety_seed`; code kiểm tra các chiều không cố định được trải đều trên các case |

Nguyên tắc rút ra: **việc gì kiểm tra được bằng code hoặc bằng CARLA thì kiểm tra ở đó**; LLM chỉ quyết định phần cần hiểu ngôn ngữ và dựng tình huống.

---

## Tóm tắt

- Agent gồm planner (2 bước LLM, một lần mỗi phiên) và một graph LangGraph 4 node cho mỗi case.
- Mỗi đầu ra của LLM đi qua kiểm tra mô phỏng, tự chỉnh số, rồi chạy thật trên CARLA; sai thì lặp có giới hạn.
- Dữ liệu lớn nằm ngoài state; tool đọc map trả lời từ lane graph của snapshot thật.
