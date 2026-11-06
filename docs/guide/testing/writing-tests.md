---
title: "Writing Tests"
description: "Cách viết test cho Backend, Agent và Bridge của Scenario Forge"
weight: 1
---

# Writing Tests

## Cấu trúc

```
backend/tests/unit/     # quyền, Bridge, catalog, Builder, SHARED/OWN, key OpenAI, mã email, tìm kiếm
agent/tests/            # lane graph, mô phỏng + tune, planner, graph, tool, kiểm CARLA, client LLM, XOSC
agent/tests/world.py    # snapshot CARLA tổng hợp
bridge/tests/           # vị trí tạt đầu, catalog, chuẩn hoá XOSC, ADS, trace, upload, kênh WS
bridge/tests/fake_carla/carla/   # gói carla giả
```

## Bản giả cho thành phần ngoài

| Thành phần thật | Bản giả | Dùng để |
|---|---|---|
| CARLA | gói `carla` giả trong `bridge/tests/fake_carla` | chạy code đọc map của Bridge không cần GPU |
| OpenAI SDK | `FakeCompletions` | kiểm tra client, ánh xạ lỗi OpenAI thành mã, key/model cá nhân |
| LLM trong graph và planner | `ScriptedLLM` trả chuỗi tool call soạn sẵn, cùng giao diện `chat` | chạy cả graph, kiểm tra các nhánh sửa lỗi và lượt cuối buộc nộp |
| Backend (node `save`) | `httpx.MockTransport`, `FakeBackend` | kiểm tra đường dẫn, tham số, header xác thực |
| Bridge (kiểm CARLA) | `FakeBridges` | va chạm / không va chạm / ScenarioRunner lỗi / Bridge vắng |
| Agent (phía Backend) | `FakeAgent` trả luồng sự kiện Builder | kiểm tra sự kiện → test case đã lưu |
| Hàm có truy cập DB | tách phần tính toán thuần để test riêng; `FakeSession`, `monkeypatch` | kiểm tra chống trùng, Builder session |

## Những gì nên kiểm tra

- **Hợp đồng giữa các thành phần:** dữ liệu Bridge gửi phải qua contract của Backend và không mất trường khi lưu; catalog v1 cũ vẫn giữ nguyên hash.
- **Đầu ra của LLM luôn qua kiểm tra:** test cố tình đưa số hoặc cấu trúc sai để chắc chắn graph tự chỉnh số hoặc gửi lỗi lại cho LLM, không xuất XOSC sai; kịch bản không va chạm trên CARLA không được lưu.
- **XOSC hợp lệ:** chạy `xmllint --schema OpenSCENARIO_1_0.xsd` (bỏ qua nếu máy không có `xmllint`); kiểm tra xe ego có `type="ego_vehicle"`, có tiêu chí đánh giá, có sự kiện giữ thời lượng.
- **Hồi quy cho từng lỗi đã gặp:** mỗi lỗi thật (snapshot trùng do ID actor, tag ngã tư không khớp, môi trường bị gộp sai…) đều có một test mô tả đúng tình huống đó.

## Đánh giá trên dữ liệu thật

Test tự động không thay được việc chạy trên dữ liệu thật. Khi sửa prompt hoặc logic chọn dữ liệu:

1. chạy lại bộ prompt mẫu với model thật và so với kết quả mong đợi;
2. sinh XOSC từ snapshot đã xuất từ DB và đối chiếu với vị trí đã chọn;
3. chạy trên CARLA bằng Bridge, xem thời lượng, cột va chạm, TTC nhỏ nhất và replay từ trace có hợp lý không.
