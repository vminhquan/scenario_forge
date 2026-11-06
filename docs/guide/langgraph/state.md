---
title: "State Management"
description: "State của agent Scenario Forge và runtime context"
weight: 1
---

# State Management

## State chỉ giữ thứ nhỏ

`GraphState` (`agent/app/contracts.py`) là một `TypedDict`. Mỗi node chỉ trả về những khoá nó thay đổi.

| Nhóm | Khoá | Ý nghĩa |
|---|---|---|
| Phiên | `session_id`, `seed` | định danh để ghi log; `seed` xáo thứ tự vị trí `find_locations` trả |
| Hội thoại | `messages`, `llm_turns`, `usage` | message gửi OpenAI (system, user, tool call, kết quả tool); số lượt LLM; token đã dùng |
| Vòng nộp | `submit_attempts`, `pending_submit` | số lần nộp; lệnh `submit_scenario` đang chờ `build_xosc` |
| Kết quả | `scenario`, `map_failures`, `status` | kịch bản đã kiểm, lỗi theo map, `completed` / `failed` |

Khung của case (`CasePlan` từ planner) nằm trong request, không nằm trong state.

## Dữ liệu lớn đi qua runtime context

`GraphContext` (runtime context của LangGraph) giữ: request, snapshot đã chọn (catalog đầy đủ), lane graph của từng map (dựng một lần mỗi lần chạy), client LLM, client gọi Backend (`CatalogApi`) và kênh kiểm CARLA qua Bridge (`CarlaCheck`). Lợi ích:

- state nhỏ, dễ đọc khi gỡ lỗi;
- không nhân bản catalog vào mỗi bước khi lưu checkpoint;
- test thay client LLM, Backend, Bridge bằng bản giả mà không đụng logic graph.

## Nguyên tắc

- Kết quả trong state là dữ liệu đã kiểm tra (`GeneratedScenario` chứa `ScenarioPlan` là model Pydantic), không phải chuỗi thô của LLM.
- Mỗi case trong phiên Builder có `seed` riêng (`seed + case_no`), nên thứ tự vị trí tool trả tái lập được. Kết quả cuối vẫn phụ thuộc LLM.
