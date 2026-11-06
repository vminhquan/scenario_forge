---
title: "System Design"
description: "Tổng quan kiến trúc Scenario Forge"
weight: 1
---

# System Design

## Sơ đồ thành phần

```mermaid
flowchart LR
    FE[Frontend<br/>Next.js 16] -->|REST + WebSocket| BE[Backend<br/>FastAPI]
    BE --> DB[(PostgreSQL 17<br/>pgvector)]
    BE -->|X-API-Key| AG[Agent<br/>planner + LangGraph]
    AG -->|lưu XOSC| BE
    BR[Bridge<br/>máy có CARLA] -->|WebSocket + HTTP| BE
    BR -->|WebSocket: kiểm XOSC| AG
    BR --> C[CARLA + ScenarioRunner]
```

| Thành phần | Trách nhiệm | Không làm |
|---|---|---|
| Frontend | màn hình, gọi API, nhận tiến độ realtime | không giữ trạng thái nghiệp vụ |
| Backend | lưu dữ liệu, phân quyền, điều phối Agent và phiên chạy | không gọi CARLA trực tiếp |
| Agent | mô tả → khung n case → kịch bản OpenSCENARIO đã kiểm bằng mô phỏng và CARLA | không có database |
| Bridge | đọc map CARLA, chạy ScenarioRunner (test run và kiểm tra cho Agent), ghi trace, gửi kết quả | không giữ dữ liệu lâu dài |

Artifact (XOSC, trace) lưu trong Postgres; không có object storage, Redis hay worker riêng.

## Ba luồng dữ liệu

1. **Đồng bộ:** Backend gửi lệnh qua WebSocket, Bridge đọc từng map và POST catalog (gzip) lên Backend. Backend kiểm tra contract, tính hash nội dung, lưu snapshot; phần nặng (waypoint, OpenDRIVE) nén vào bảng dùng chung `carla_map_data`.
2. **Sinh:** Backend gọi Agent một lần cho cả phiên Builder (1–30 case, mặc định 10). Planner chọn map, hành vi, xe, môi trường cho từng case; graph dựng từng case, chạy thử trên CARLA qua Bridge, lưu qua Backend thành test case chờ duyệt.
3. **Chạy:** Backend giao test case đã duyệt cho Bridge (shared bridge ở `SHARED`, Bridge đã pair ở `OWN`), Bridge chạy ScenarioRunner với ADS đã chọn và gửi PASS/FAIL theo va chạm của ego, số va chạm, thời lượng, TTC nhỏ nhất cùng `trace.json` để replay.

## Quyết định chính

- **Bridge mở kết nối ra ngoài** để vượt NAT; máy chủ không cần gọi vào máy người dùng.
- **Agent đặt xe trên lane graph dựng từ waypoint thật**; vị trí LLM dùng phải lấy từ tool.
- **LLM hiểu ngôn ngữ, lập khung và dựng kịch bản**; kiểm tra, mô phỏng, tự chỉnh số và sinh XML là việc của code; CARLA xác nhận kịch bản thật sự gây va chạm.
- **Hai chế độ runtime** `SHARED` / `OWN` loại trừ nhau; mọi danh sách lọc theo chế độ đang bật.
- **Dữ liệu lớn được nén và dùng chung**, vì Postgres gói free không chịu được một lần ghi hơn 10 MB.

Chi tiết: [Chương 3](../chapter-03.md).
