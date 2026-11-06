---
title: "Agent Tools"
description: "Tool call của agent Scenario Forge"
weight: 3
---

# Agent Tools

## Ba tool

| Tool | Nguồn dữ liệu | Trả về |
|---|---|---|
| `find_locations` | lane graph của snapshot | tối đa 20 vị trí xuất phát cho ego (mặc định 10): tag đường, quãng đường đi tiếp, giao lộ phía trước, số làn cùng chiều mỗi bên, làn kề kéo dài bao xa |
| `describe_location` | lane graph của snapshot | con đường của ego quanh một vị trí, mỗi 20 m theo trục `ds_m` (tối đa 300 m phía trước, 100 m phía sau): road/lane/s, số làn cùng chiều, giao lộ, vạch kẻ, độ cong |
| `submit_scenario` | — | nộp `ScenarioSpec`; graph chuyển sang `build_xosc` |

Tool nằm trong `agent/app/llm/tools.py`. Tag đường: `straight`, `gentle_curve`, `curve`, `junction_approach`, `intersection_4way_approach`, `multi_lane`, `single_lane`.

## Kiến trúc: tool đọc dữ liệu trong bộ nhớ

Hai tool đọc map trả lời từ lane graph dựng từ waypoint và topology của snapshot trong request (`agent/app/scenario/lanes.py`, `explore.py`), không gọi Backend. Map phải thuộc các snapshot của request. Backend chỉ được gọi ở node `save`. Backend vẫn còn các route đọc `/api/v1/internal/agent/catalog/snapshots/{id}/...` nhưng code Agent hiện không gọi.

## Định nghĩa và vòng lặp

- Tool khai báo bằng model Pydantic và `pydantic_function_tool` (chế độ strict của OpenAI). Ở chế độ strict, mọi trường phải bắt buộc; "không đặt" được biểu diễn bằng `null`.
- Mỗi lượt đặt `tool_choice="required"`, cho phép nhiều tool call song song. Tối đa 10 lượt; lượt cuối buộc gọi `submit_scenario`. Model trả lời mà không gọi tool ⇒ lỗi `LLM_NO_TOOL_CALL`.
- Lỗi của tool (map không thuộc request, vị trí không có làn, tham số sai) được trả cho model dưới dạng `{"error": ...}`, không làm hỏng cả lượt sinh. Hai `submit_scenario` trong một lượt: lệnh thứ hai nhận lỗi.

## Kết quả tool phải nhỏ

Kết quả đi thẳng vào ngữ cảnh của LLM: giới hạn số phần tử, lấy mẫu mỗi 20 m, giới hạn khoảng nhìn. Toạ độ thế giới không được đưa cho LLM; vị trí luôn là `road_id`/`lane_id`/`s`.
