---
title: "Phát triển API với FastAPI"
weight: 5
---

# Chương 5: Phát triển API với FastAPI

Backend (`backend/`) là trung tâm của Scenario Forge: lưu mọi dữ liệu, xác thực người dùng và Bridge, điều phối Agent và các phiên chạy. Chương này mô tả cách tổ chức code và các kỹ thuật chính.

---

## 5.1 Modular monolith

Một ứng dụng FastAPI duy nhất, chia theo nghiệp vụ:

```
backend/app/
├── main.py                 # tạo app, gắn router, middleware, health check
├── shared/
│   ├── config.py           # Settings (pydantic-settings, đọc từ env)
│   ├── domain/             # lỗi nghiệp vụ, chính sách phân quyền
│   └── infrastructure/     # DB session, model SQLAlchemy, bảo mật, audit, HTTP
└── modules/
    ├── identity/  project/          # đăng nhập (mật khẩu, Google, mã email), thành viên, quyền
    ├── llm/                         # key OpenAI cá nhân (Cài đặt AI)
    ├── catalog/                     # snapshot CARLA, contract, endpoint nội bộ cho Agent
    ├── generation/  builder/        # gọi Agent, Test Case Builder
    ├── testcase/  testsuite/  execution/
    ├── bridge/  runtime/            # ghép Bridge, WebSocket hub, phiên chạy; chế độ SHARED/OWN
    └── search/  storage/  audit/  report/  dashboard/  odd/
```

Mỗi module thường có `router.py` (HTTP), `schemas.py` (Pydantic vào/ra) và `service.py` (nghiệp vụ). Router mỏng, service chứa logic, model dùng chung nằm ở `shared/infrastructure/models.py`.

Chọn monolith thay vì nhiều microservice vì nhóm nhỏ, các nghiệp vụ dùng chung một database, và chỉ cần tách những phần có lý do rõ ràng (Agent tách ra vì dùng LLM và có vòng đời riêng; Bridge chạy trên máy người dùng).

---

## 5.2 Định tuyến theo project

- Endpoint không thuộc project nào: đăng nhập, danh sách project, endpoint của Bridge, endpoint nội bộ cho Agent, key OpenAI cá nhân (`/me/llm`). Gắn ở `/api/v1/...`.
- Mọi thứ khác thuộc một project: `/api/v1/projects/{project_id}/...`. Khi xác thực, `project_id` trong đường dẫn quyết định request thuộc project nào; vai trò và trách nhiệm của người dùng trong project được đọc lại ở mỗi request, nên admin đổi quyền là có hiệu lực ngay, không chờ token hết hạn.

Quyền được khai báo ngay trên endpoint bằng dependency, ví dụ `Depends(require("testcase:read"))`. Vai trò (`ADMIN`, `MEMBER`) và trách nhiệm (tạo, duyệt, tự duyệt test case) được ánh xạ thành quyền trong `shared/domain/policies.py`.

---

## 5.3 Dữ liệu và migration

- SQLAlchemy 2 dạng async với driver `asyncpg`; Postgres 17 có pgvector.
- Alembic quản lý schema (`backend/migrations/versions/0001…0017`). Docker Compose chạy migration bằng service `migrate`; `start.sh` vẫn hỗ trợ `RUN_MIGRATIONS=1` cho môi trường không có bước migrate riêng.
- Cột lớn khai báo `deferred` (ví dụ JSON catalog, OpenDRIVE) để các truy vấn danh sách không kéo theo vài MB dữ liệu.
- File XOSC và artifact lưu trong Postgres, không dùng object storage riêng ở giai đoạn này.

---

## 5.4 Contract bằng Pydantic

Dữ liệu Bridge gửi lên (catalog snapshot) được kiểm tra bằng Pydantic contract trước khi lưu (`modules/catalog/contract.py`). Một số kỹ thuật:

- **Tương thích ngược:** contract nhận cả `catalog.v1` và `catalog.v2`. Trường thêm sau được bỏ khỏi `content_hash` khi vắng, để snapshot cũ giữ nguyên hash.
- **Hash nội dung để chống trùng:** cùng nội dung map thì cùng hash, gửi lại không tạo snapshot mới. Các giá trị thay đổi theo mỗi lần chạy CARLA (ID actor) bị loại khỏi hash.
- **Kiểm tra toàn vẹn:** OpenDRIVE gửi kèm phải khớp `opendrive_hash`.

---

## 5.5 Lưu dữ liệu lớn: `carla_map_data`

Waypoint và OpenDRIVE chiếm hơn 90% dung lượng một snapshot. Chúng được tách khỏi dòng snapshot:

- nén gzip, lưu dạng `bytea` trong bảng `carla_map_data`, khoá theo hash nội dung;
- chèn bằng `INSERT … ON CONFLICT DO NOTHING`, nên các map trùng dữ liệu (`Town04` và `Town04_Opt`, hoặc hai project cùng một CARLA) dùng chung một dòng;
- khi cần catalog đầy đủ (gửi cho Agent), Backend giải nén và gắn lại waypoint vào đối tượng đã tải, không ghi ngược vào DB.

Kết quả đo: dữ liệu ghi xuống DB cho mỗi snapshot Town03 giảm từ khoảng 8.6 MB xuống khoảng 0.4 MB; giải nén thêm chưa tới 1 ms.

---

## 5.6 Gọi Agent và xử lý lỗi

`modules/generation/agent_client.py` là adapter HTTP tới Agent:

- gửi `X-API-Key`, timeout dài (sinh kịch bản có LLM);
- gửi kèm key và model OpenAI sẽ dùng: key cá nhân của người dùng, hoặc key hệ thống khi `SYSTEM_LLM_ENABLED` bật; không có key nào ⇒ `409 LLM_KEY_REQUIRED` trước khi gọi Agent ([docs/23](../23-user-llm-key.md));
- chuyển lỗi của Agent thành lỗi nghiệp vụ: `422` thành `GenerationRejected` kèm mã lý do (ví dụ `PROMPT_INCOMPLETE`, `UNSUPPORTED_REQUIREMENT`), lỗi mạng hoặc `5xx` thành `AgentUnavailable`.

Lỗi nghiệp vụ (`shared/domain/errors.py`) mang sẵn HTTP status và mã lỗi; một exception handler chung trả JSON thống nhất cho Frontend.

Test Case Builder chạy nền bằng `asyncio`: Backend gọi `POST /v1/builder/run` của Agent một lần cho cả phiên và đọc luồng sự kiện NDJSON. Planner của Agent chọn map cho từng case; Agent dựng 3 case song song, một case lỗi không làm dừng các case khác. Backend chỉ ghi lại: mỗi `case_done` thành test case `PENDING` qua `save_generation_as_case`, mỗi `case_failed` thành một lỗi của phiên.

---

## 5.7 Realtime: WebSocket và Postgres LISTEN/NOTIFY

Bridge và các trang theo dõi (Start up, kết quả chạy) giữ WebSocket tới Backend. Khi có nhiều tiến trình Backend, tin nhắn được phát qua kênh Postgres `LISTEN/NOTIFY` để tiến trình nào giữ socket đích cũng nhận được. Tin quá 8000 byte (giới hạn của `NOTIFY`) chỉ được giao trong tiến trình hiện tại.

---

## 5.8 Endpoint nội bộ cho Agent

`modules/catalog/internal_router.py`, xác thực bằng `AGENT_API_KEY` (bỏ qua chỉ khi chạy development và chưa đặt key), không có trong OpenAPI:

- `POST /api/v1/internal/agent/scenario-generations`: node `save` của Agent lưu XOSC, kế hoạch, số đo và trace CARLA (lưu thành artifact `TRACE`). Đây là route duy nhất code Agent hiện gọi.
- `GET .../catalog/snapshots/{id}/summary`, `cut-in-sites`, `cut-in-sites/{site_id}/{section}`, `vehicles`, `weather-presets`: route đọc nhẹ cho tool thế hệ trước. Chỉ đọc các khoá nhẹ của JSON catalog, không đụng waypoint. Tool hiện tại của Agent đọc lane graph trong bộ nhớ (Chương 4).

---

## Tóm tắt

- Modular monolith: mỗi nghiệp vụ một module với router, schema và service.
- Pydantic contract cùng hash nội dung giúp tương thích ngược và chống trùng.
- Dữ liệu lớn được nén, tách bảng và dùng chung; truy vấn danh sách chỉ đọc phần nhẹ.
