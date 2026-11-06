# Architecture Diagram — Scenario Forge

Sơ đồ hệ thống và mô tả thành phần (Deliverable #3). Chi tiết kỹ thuật: [01 — Kiến trúc hệ thống](01-system-architecture.md).

## 1. Sơ đồ hệ thống

```mermaid
flowchart LR
    subgraph USER["Người dùng"]
        BRW([Trình duyệt<br/>Creator · Reviewer · Admin])
    end

    subgraph VPS["VPS của team · Docker Compose"]
        FE["Frontend<br/>Next.js 16 · :3000"]
        BE["Backend<br/>FastAPI · :8000"]
        AG["Agent<br/>LangGraph · :8100"]
        DB[("PostgreSQL 17<br/>+ pgvector")]
        MG["migrate<br/>Alembic"]
    end

    subgraph CARLA_HOST["Máy có CARLA · người dùng hoặc máy mặc định"]
        BR["Bridge CLI<br/>scenario-forge-bridge"]
        SR["ScenarioRunner"]
        CA["CARLA 0.9.15 / 0.9.16"]
    end

    subgraph EXT["Dịch vụ ngoài"]
        OAI["OpenAI<br/>gpt-4o-mini · text-embedding-3-small"]
        GG["Google Sign-In"]
        RS["Resend<br/>email OTP"]
    end

    BRW -->|tải trang| FE
    BRW -->|REST + JWT · WS sự kiện| BE
    BE -->|"POST /v1/builder/run (X-API-Key)"| AG
    AG -->|"đọc catalog · lưu kịch bản (X-API-Key)"| BE
    BE --- DB
    MG -->|alembic upgrade head| DB
    AG -->|chat + tool call| OAI
    BE -->|embedding cho tìm kiếm| OAI
    BE -->|xác thực token| GG
    BE -->|gửi mã email| RS
    BR -->|"WS /api/v1/bridge/ws + HTTP (device token)"| BE
    BR -->|"WS /v1/bridge/ws (kiểm tra kịch bản)"| AG
    BR -->|chạy XOSC| SR
    SR --> CA
    BR -->|đọc map, waypoint, blueprint| CA
```

Mũi tên chỉ chiều mở kết nối. Bridge luôn **chủ động kết nối ra**, nên máy CARLA không cần mở cổng vào.

## 2. Mô tả thành phần

| Thành phần | Trách nhiệm | Công nghệ | Mã nguồn |
|---|---|---|---|
| Frontend | Start up (ghép Bridge, đồng bộ map), Tổng quan, Test Case Builder, duyệt, Test Suite, Simulator Runner, Replay, Phân quyền, Cài đặt AI | Next.js 16, TypeScript | `frontend/` |
| Backend | API trung tâm: auth (mật khẩu, Google, OTP email), RBAC, project, catalog snapshot, test case, duyệt, suite, phiên chạy, audit, search, dashboard; giữ WebSocket của Bridge | FastAPI, SQLAlchemy async, Alembic | `backend/app/modules/*` |
| Agent | Sinh kịch bản: planner viết case plan → LangGraph gọi LLM + tool đọc lane graph → kiểm tra hình học / vật lý → xuất `.xosc` → chạy thử trên CARLA qua Bridge | LangGraph, OpenAI | `agent/app` |
| PostgreSQL | Toàn bộ dữ liệu, kể cả artifact (`.xosc`, trace) dạng bytes và vector embedding 768 chiều | PostgreSQL 17, pgvector | `backend/migrations` |
| Bridge | Ghép project bằng OTP 6 số, đồng bộ catalog mọi map, chạy ScenarioRunner, ghi `trace.json`, gửi kết quả | Python CLI | `bridge/` |
| CARLA + ScenarioRunner | Mô phỏng và chấm PASS/FAIL theo tiêu chí (`CollisionTest`…) | CARLA 0.9.15 / 0.9.16 | ngoài repo |

## 3. Luồng chính

```mermaid
sequenceDiagram
    autonumber
    actor C as Creator
    participant FE as Frontend
    participant BE as Backend
    participant AG as Agent
    participant BR as Bridge
    participant CA as CARLA
    C->>FE: Mô tả tình huống, chọn map + xe ego
    FE->>BE: Tạo phiên Builder
    BE->>AG: POST /v1/builder/run
    AG->>BE: Đọc catalog map đã đồng bộ
    AG->>BR: validate.request (XOSC)
    BR->>CA: Chạy thử với ego vô tri
    BR-->>AG: validate.result + trace
    AG->>BE: Lưu kịch bản (PENDING)
    actor R as Reviewer
    R->>FE: Phê duyệt, đưa vào Test Suite
    FE->>BE: POST /simulator-runs
    BE->>BR: run.assign (khoá test case)
    BR->>CA: ScenarioRunner từng case
    BR-->>BE: job.completed · run.completed · trace
    BE-->>FE: PASS / FAIL / ERROR, va chạm, TTC, Replay
```

## 4. Quyết định thiết kế

| Quyết định | Lý do |
|---|---|
| Bridge chạy ở máy có CARLA, kết nối ra ngoài | CARLA cần GPU và nằm trong mạng của khách hàng; không phải mở cổng hay VPN |
| Thêm máy CARLA mặc định (chế độ `SHARED`) | Người chưa có CARLA vẫn sinh và chạy được kịch bản |
| Agent là workflow LangGraph có kiểm soát, không phải agent tự do | LLM chỉ làm phần ngôn ngữ; vị trí, hình học, vật lý, schema do code kiểm tra, sai thì lặp có giới hạn rồi sửa bằng tính toán |
| Kịch bản đặt trên waypoint thật của map đã đồng bộ | Tránh toạ độ "đoán" rơi vào lề hoặc làn không cho đổi |
| Chỉ dùng Postgres (không MinIO, Redis) | Ít service để vận hành; pgvector cho tìm kiếm, `LISTEN/NOTIFY` để chuyển sự kiện giữa các tiến trình backend |
| Test case không version, khoá khi vào phiên chạy | Đơn giản hoá luồng duyệt mà vẫn giữ kết quả chạy đúng với nội dung đã chạy |
| Người dùng tự nhập key OpenAI | Chi phí LLM theo người dùng; hệ thống có thể tắt key chung |
| Deploy bằng GitHub Actions trên VPS | Postgres gói free của Render không chịu được dữ liệu map CARLA |
