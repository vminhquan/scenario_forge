---
title: "Thiết kế kiến trúc hệ thống"
weight: 3
---

# Chương 3: Thiết kế kiến trúc hệ thống

Scenario Forge sinh và chạy test case kiểm thử xe tự lái trên CARLA. Người dùng mô tả tình huống bằng tiếng Việt (ví dụ "xe máy tạt đầu ô tô ở ngã tư trời mưa"). Hệ thống chọn đoạn đường có thật trên map CARLA của họ, sinh file OpenSCENARIO (`.xosc`), cho người duyệt phê duyệt, rồi chạy bằng ScenarioRunner trên chính máy có CARLA.

Chương này mô tả các thành phần, cách chúng nói chuyện với nhau và những quyết định kiến trúc quan trọng.

---

## 3.1 Bốn thành phần

```mermaid
flowchart LR
    U[Người dùng<br/>trình duyệt] --> FE[Frontend<br/>Next.js]
    FE -->|REST + WebSocket| BE[Backend<br/>FastAPI]
    BE --> DB[(PostgreSQL<br/>+ pgvector)]
    BE -->|HTTP, X-API-Key| AG[Agent<br/>planner + LangGraph<br/>gpt-4o-mini mặc định]
    AG -->|lưu XOSC, X-API-Key| BE
    BR[Bridge<br/>máy có CARLA] -->|WebSocket + HTTP| BE
    BR -->|WebSocket: kiểm XOSC| AG
    BR --> CARLA[CARLA server<br/>+ ScenarioRunner]
```

| Thành phần | Thư mục | Vai trò |
|---|---|---|
| **Frontend** | `frontend/` | Next.js App Router. Màn hình Start up (ghép Bridge, đồng bộ CARLA), Test Case Builder, duyệt test case, test suite, kết quả chạy. |
| **Backend** | `backend/` | FastAPI theo kiểu modular monolith. Giữ toàn bộ trạng thái: project, người dùng, snapshot CARLA, test case, phiên chạy. Là cầu nối duy nhất giữa các thành phần. |
| **Agent** | `agent/` | Dịch vụ sinh kịch bản: xe (ô tô, van, xe tải, xe buýt, xe máy, xe đạp) gây sự cố trên làn cùng chiều với ego (tạt đầu, phanh gấp, chạy chậm, dừng…). Không có database: nhận catalog trong request, lưu kết quả qua endpoint nội bộ của Backend. |
| **Bridge** | `bridge/` | CLI cài trên máy có CARLA. Đọc dữ liệu map, chạy test case bằng ScenarioRunner, ghi trace, gửi kết quả về. |

Backend là trung tâm: Frontend chỉ nói chuyện với Backend. Ngoại lệ duy nhất: Bridge mở thêm một WebSocket tới Agent (URL và token ký HMAC nhận trong `bridge.welcome`) để Agent chạy thử XOSC vừa sinh trên CARLA; XOSC và kết quả đi Agent ⇄ Bridge, không qua Backend.

---

## 3.2 Vì sao cần Bridge

CARLA chạy trên máy của người dùng (cần GPU). Máy chủ trên cloud không gọi vào máy người dùng được (NAT, tường lửa). Vì vậy Bridge **chủ động mở kết nối ra ngoài**:

- Một WebSocket dài hạn tới Backend: heartbeat kèm trạng thái CARLA, nhận lệnh "đồng bộ dữ liệu" và "chạy test case".
- Một WebSocket tới Agent: nhận `validate.request` (chạy XOSC với ego không phản ứng), trả `validate.result`.
- Dữ liệu lớn (catalog của một map, vài MB; `trace.json` của một lần chạy) gửi bằng HTTP POST, nén gzip.

Bridge đọc CARLA bằng Python API của chính bản CARLA người dùng cài (0.9.15 hoặc 0.9.16), chạy trong một tiến trình Python riêng (môi trường do `setup-runner` tạo) để không phụ thuộc phiên bản Python của Bridge.

Có hai chế độ runtime cho mỗi project (`projects.runtime_mode`, xem [docs/22](../22-shared-runtime.md)): `SHARED` dùng máy CARLA mặc định của hệ thống (một shared bridge, không cần pair, hàng đợi FIFO chung), `OWN` dùng Bridge trên máy người dùng. Bật chế độ này thì chế độ kia bị ngắt.

---

## 3.3 Dữ liệu trung tâm: catalog snapshot

Mọi quyết định của Agent đều dựa trên **catalog snapshot**: ảnh chụp dữ liệu một map CARLA tại lần đồng bộ (định dạng `scenario-forge.catalog.v2`).

| Nhóm dữ liệu | Ví dụ | Dùng để |
|---|---|---|
| Danh mục | blueprint xe (kèm kích thước), người đi bộ, preset thời tiết | chọn xe, thời tiết hợp lệ |
| Mạng đường | waypoint kèm luật đổi làn và vạch kẻ, OpenDRIVE, topology | dựng vị trí, kiểm tra hình học |
| Vị trí tạt đầu (`cut_in_sites`) | cặp làn cùng chiều Bridge đã kiểm chứng, độ dài hành lang, tag loại đường | hồ sơ map (ODD) ở Backend |
| Sự vật trên đường | giới hạn tốc độ, giao lộ, đèn, biển báo, vạch qua đường | bối cảnh cho LLM |

Hai quyết định đáng chú ý:

1. **Agent đặt xe trên dữ liệu làn thật.** Agent dựng lane graph từ waypoint (mỗi 2 m, kèm luật đổi làn) và topology của snapshot; mọi vị trí xuất phát LLM dùng phải lấy từ tool `find_locations` trên lane graph này, không suy ra từ toạ độ.
2. **Phần nặng lưu riêng, nén, dùng chung.** Waypoint và OpenDRIVE của một map (Town04 khoảng 13 MB) được nén gzip và lưu một lần theo hash trong bảng `carla_map_data`. Bản `Town04` và `Town04_Opt` dùng chung một dòng. Lý do: một lần ghi 13 MB JSONB đã làm Postgres gói free bị hết bộ nhớ và khởi động lại (xem Chương 7).

---

## 3.4 Luồng chính

### Đồng bộ CARLA

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant BE as Backend
    participant BR as Bridge
    participant C as CARLA
    FE->>BE: Bấm "Đồng bộ dữ liệu CARLA"
    BE->>BR: catalog.sync.request (WebSocket)
    loop từng map
        BR->>C: load_world, đọc waypoint, đèn, biển báo...
        BR->>BR: tìm và kiểm chứng vị trí tạt đầu
        BR->>BE: POST /bridge/catalog (gzip)
        BE->>BE: kiểm tra contract, tính content_hash, lưu snapshot
        BR->>BE: catalog.sync.progress
        BE-->>FE: tiến độ (WebSocket)
    end
```

`content_hash` chỉ tính trên nội dung ổn định của map. ID actor của đèn giao thông bị bỏ ra khỏi hash, vì CARLA cấp ID mới mỗi lần mở map; nếu không, mỗi lần đồng bộ lại sinh thêm một snapshot trùng.

### Sinh test case (Test Case Builder)

1. Người dùng nhập mô tả, chọn map (1–20), đúng một xe ego, số test case (1–30, mặc định 10) và (tuỳ chọn) tác nhân, môi trường cho từng map.
2. Backend kiểm tra có key OpenAI dùng được (key cá nhân hoặc key hệ thống, [docs/23](../23-user-llm-key.md); không có ⇒ `409 LLM_KEY_REQUIRED`), rồi gọi `POST /v1/builder/run` của Agent một lần cho cả phiên.
3. Planner của Agent đánh giá mô tả (thiếu tác nhân hoặc tình huống ⇒ từ chối kèm câu hỏi gợi ý) và lập khung cho từng case: map, hành vi, loại xe, đường, thời tiết, ánh sáng.
4. Agent dựng từng case bằng LangGraph (3 case song song), kiểm tra bằng mô phỏng, chạy thử trên CARLA qua Bridge (ego không phản ứng phải va chạm), rồi lưu qua Backend. Backend lưu mỗi case xong thành test case `PENDING`, kèm trace CARLA làm bản xem trước.

### Chạy test case

1. Người dùng chọn test case đã duyệt trong Test Suite, chọn ADS điều khiển ego (không chọn = ego không phản ứng, hoặc `simple`; chế độ `SHARED` luôn `simple`), tạo phiên chạy.
2. Backend gửi `run.assign` cho Bridge qua WebSocket (shared bridge ở `SHARED`, Bridge đã pair ở `OWN`).
3. Bridge chuẩn hoá XOSC cho ScenarioRunner, chạy, đọc báo cáo JSON, gửi kết quả (PASS/FAIL theo va chạm của ego, số va chạm, thời lượng, TTC nhỏ nhất) và `trace.json` (vị trí mọi xe 10 lần mỗi giây) về để xem lại.

---

## 3.5 Ranh giới trách nhiệm giữa LLM và code

Đây là nguyên tắc kiến trúc quan trọng nhất của Agent:

| LLM làm | Code tất định làm |
|---|---|
| Planner: trích tác nhân, tình huống, bối cảnh từ mô tả (kèm câu trích nguyên văn); lập khung n case | Kiểm tra câu trích có thật trong mô tả; kiểm khung với dữ liệu map (loại xe, preset thời tiết, loại đường) và độ trải đều |
| Dựng case: tìm vị trí qua tool, chọn blueprint, đặt tác nhân theo làn tương đối và khoảng cách, hành động theo thời gian | Trả lời tool từ lane graph; mô phỏng động học với ego không phản ứng; tự chỉnh số khi chỉ sai số; xuất XML |
| Chấm mức nguy hiểm từ số đo | Chạy XOSC trên CARLA qua Bridge, yêu cầu va chạm |

LLM không bao giờ viết XML và không tự đặt toạ độ: vị trí là `road_id`/`lane_id`/`s` lấy từ kết quả tool, blueprint phải có trong catalog. Mọi thứ đi vào XOSC đều đã được code kiểm tra với snapshot. Chi tiết ở Chương 4.

---

## 3.6 Bảo mật và phân quyền

- Người dùng đăng nhập bằng email + mật khẩu (đăng ký và quên mật khẩu xác minh bằng mã 6 số gửi email) hoặc Google; phiên là JWT access token cộng refresh token. Quyền theo project: vai trò `ADMIN` / `MEMBER` cộng các trách nhiệm như tạo test case, duyệt test case ([docs/06](../06-auth-rbac-approval.md)).
- Bridge xác thực với Backend bằng device token, nhận được khi ghép với project bằng mã 6 số (shared bridge dùng token do quản trị viên cấp). Với Agent, Bridge dùng token ký HMAC bằng `BRIDGE_AGENT_SECRET`.
- Agent và Backend dùng chung `AGENT_API_KEY` theo cả hai chiều: Backend gọi Agent, và node `save` của Agent gọi lại `/api/v1/internal/agent/scenario-generations` của Backend.
- Key OpenAI cá nhân của người dùng được mã hoá trong DB và đi kèm request sinh; không bao giờ trả về client.

---

## Tóm tắt

- Backend là trung tâm. Bridge mở kết nối ra ngoài (tới Backend và Agent) để vượt NAT.
- Catalog snapshot là nguồn sự thật cho mọi quyết định sinh kịch bản; phần nặng được nén và dùng chung.
- LLM hiểu ngôn ngữ, lập khung và dựng kịch bản từ dữ liệu tool trả; code tất định kiểm tra, mô phỏng, xuất XML, và CARLA xác nhận lần cuối.
