---
title: "Quick Start"
description: "Chạy Scenario Forge và sinh test case đầu tiên"
weight: 1
---

# Quick Start

## 1. Cấu hình

```bash
cp .env.example .env
```

Trong `.env`:

- thay các giá trị `change-me…` / `replace-with…` của `DB_PASSWORD`, `JWT_SECRET`, `WORKER_SERVICE_TOKEN`, `AGENT_API_KEY`, `BRIDGE_AGENT_SECRET`;
- đặt `OPENAI_API_KEY` (key hệ thống). Để trống thì mỗi người dùng phải nhập key riêng ở **Cài đặt AI** ([docs/23](../../23-user-llm-key.md));
- đặt `AGENT_BRIDGE_WS_URL=ws://<IP LAN của máy chạy Compose>:8100/v1/bridge/ws` để Bridge trên máy CARLA kết nối được tới Agent;
- muốn tạo sẵn admin: bỏ comment `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD`, `INITIAL_PROJECT_*`.

## 2. Chạy

```bash
docker compose up --build
docker compose exec backend python -m app.seed   # tuỳ chọn: tạo admin + project theo INITIAL_*
```

Postgres khởi động, `migrate` chạy `alembic upgrade head`, sau đó Backend (`:8000`), Agent (`:8100`) và Frontend (`:3000`) chạy ở chế độ dev có reload. Mở `http://localhost:3000`, đăng nhập bằng admin vừa seed hoặc đăng ký ở `/register` (chưa có `RESEND_API_KEY` thì mã xác minh 6 số được in ra log Backend: `docker compose logs backend`).

## 3. Nối CARLA

Mở trang **Start up** của project và chọn chế độ runtime:

- `SHARED`: dùng máy CARLA mặc định của hệ thống, không cần cài gì. Chỉ có khi đã đăng ký shared bridge ([docs/22](../../22-shared-runtime.md)).
- `OWN`: CARLA trên máy của bạn (Ubuntu hoặc Windows):
  1. Chạy lệnh cài Bridge hiển thị trên trang Start up. Script cài CLI rồi chạy `setup-runner` (chọn CARLA 0.9.15 hoặc 0.9.16, tạo môi trường ScenarioRunner).
  2. Ghép Bridge với project bằng mã 6 số: `scenario-forge-bridge pair <mã>`.
  3. Mở CARLA (có cửa sổ), chạy `scenario-forge-bridge run`.
  4. Bấm **Đồng bộ dữ liệu CARLA** (hoặc `scenario-forge-bridge sync`). Bridge mở lần lượt từng map và gửi dữ liệu lên.

## 4. Sinh và chạy test case

1. Vào **Test Case Builder**, nhập mô tả có tác nhân và tình huống (ví dụ "xe máy tạt đầu ô tô trên khúc cua trời mưa"), chọn map, xe ego và số test case (mặc định 10).
2. Đợi phiên sinh xong; duyệt các test case muốn giữ. Mỗi case có bản xem trước từ lần chạy thử trên CARLA.
3. Trong **Test Suite**, chọn test case đã duyệt, chọn ADS, tạo phiên chạy; Bridge chạy ScenarioRunner và gửi kết quả cùng trace về để xem lại.

Hành vi cần làn kề cùng chiều (tạt đầu, vượt rồi tạt, lạng lách…) chỉ dựng được trên map có làn đó; planner chỉ đặt các hành vi này ở map và loại đường có làn kề.
