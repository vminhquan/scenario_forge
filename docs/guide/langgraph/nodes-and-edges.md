---
title: "Nodes & Edges"
description: "Các node và cạnh điều kiện trong graph sinh kịch bản"
weight: 2
---

# Nodes & Edges

Graph `planned_case_v3` trong `agent/app/graph.py` dựng **một** case đã được planner (`agent/app/llm/planner.py`) lập khung. Planner chạy trước graph, không phải node của graph.

## Các node

| Node | Loại | Việc |
|---|---|---|
| `llm` | LLM | một lượt chat với `tool_choice="required"`; lượt thứ 10 buộc gọi `submit_scenario` |
| `tools` | code | chạy song song mọi lệnh `find_locations` / `describe_location` của lượt vừa rồi trên lane graph |
| `build_xosc` | code (+ 1 lệnh LLM chấm nguy hiểm) | kiểm tra `ScenarioSpec` bằng mô phỏng, `tune` số liệu, xuất XOSC, kiểm trên CARLA qua Bridge, chấm mức nguy hiểm |
| `save` | code | lưu kịch bản qua `POST /api/v1/internal/agent/scenario-generations`; không có `save_to` thì chỉ trả kết quả |

## Cạnh điều kiện

- `START` → `llm`.
- Sau `llm` (`after_llm`): đã có `status` (lỗi LLM) thì `END`; có lệnh đọc map thì `tools`; chỉ có `submit_scenario` thì `build_xosc`.
- Sau `tools` (`after_tools`): có `submit_scenario` đang chờ thì `build_xosc`, ngược lại về `llm`.
- Sau `build_xosc` (`after_build`):
  - hợp lệ thì `save`;
  - chưa hợp lệ, còn lượt thì về `llm`, lỗi kèm số đo nằm trong kết quả tool `submit_scenario`;
  - hết `max_proposal_attempts` (mặc định 5) hoặc hết lượt LLM ⇒ `NO_VALID_PLAN`; CARLA bắt buộc mà không kiểm được ⇒ `CARLA_VALIDATION_UNAVAILABLE`; cả hai về `END`.
- `save` → `END`.

## Giới hạn số bước

Mặc định LangGraph dừng sau 25 bước. Mỗi lượt LLM có thể kéo theo `tools` và `build_xosc`, nên `run_graph` đặt `recursion_limit = 3 × MAX_LLM_TURNS + 6` (36).

## Vì sao không dùng ReAct tự do

LLM được chọn gọi tool nào, bao nhiêu lần, nhưng chỉ trong vòng `llm ⇄ tools` có giới hạn lượt. Đường ra duy nhất là `submit_scenario`, và mọi lần nộp đều đi qua `build_xosc`; không có cách nào lưu kịch bản chưa kiểm.
