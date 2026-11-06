---
title: "DevOps và Triển khai"
weight: 7
---

# Chương 7: DevOps và Triển khai

Scenario Forge chạy ở hai nơi: phần web (Frontend, Backend, Agent, Postgres) chạy bằng Docker Compose ở máy dev và trên VPS của team ở môi trường thật; Bridge được cài trên máy có CARLA của người dùng. Chương này mô tả cả hai, cùng các bài học vận hành.

---

## 7.1 Docker Compose: một file cho image, một file cho dev

| File | Dùng khi | Nội dung |
|---|---|---|
| `docker-compose.yml` | luôn được nạp | image build từ Dockerfile, biến môi trường, health check, thứ tự khởi động |
| `docker-compose.override.yml` | tự nạp khi chạy `docker compose up` | chế độ dev: mount code `frontend/`, `backend/app`, `backend/migrations`, `agent/app`, `agent/knowledge` vào container; `next dev` và `uvicorn --reload` |

Muốn chạy đúng image như production thì bỏ file override: `docker compose -f docker-compose.yml up --build`.

Các service và thứ tự khởi động:

```mermaid
flowchart LR
    PG[(postgres<br/>pgvector)] -->|healthy| M[migrate<br/>alembic upgrade head]
    M -->|xong| BE[backend :8000]
    BE -->|healthy| FE[frontend :3000]
    AG[agent :8100<br/>Bridge WebSocket] --- BE
```

- `migrate` chạy một lần: `alembic upgrade head`.
- Backend gọi Agent qua `http://agent:8100`, Agent gọi ngược Backend qua `http://backend:8000`. Cổng 8100 mở ra ngoài cho Bridge (`/v1/bridge/ws`).
- Sửa code thì tự reload. Chỉ build lại khi đổi `requirements.txt` hoặc `package.json`.

---

## 7.2 Biến môi trường

Toàn bộ cấu hình nằm trong `.env` (không commit; có `.env.example` làm mẫu). Các biến quan trọng:

| Biến | Dùng ở | Ghi chú |
|---|---|---|
| `JWT_SECRET`, `WORKER_SERVICE_TOKEN` | Backend | ngoài development phải đặt giá trị thật, nếu không Backend từ chối khởi động |
| `DB_PASSWORD` | Postgres, Backend | mật khẩu container Postgres (profile `local-db`) |
| `OPENAI_API_KEY`, `SYSTEM_LLM_ENABLED` | Agent, Backend | key hệ thống; tắt thì người dùng phải dùng key riêng ([docs/23](../23-user-llm-key.md)). Không có key nào: Backend trả `409 LLM_KEY_REQUIRED`; Agent được gọi mà thiếu key trả `OPENAI_NOT_CONFIGURED` |
| `AGENT_API_KEY` | Backend và Agent | phải giống nhau ở cả hai, dùng cho cả hai chiều gọi |
| `AGENT_SERVICE_URL` / `BACKEND_URL` | Backend / Agent | địa chỉ để hai bên gọi nhau |
| `BRIDGE_AGENT_SECRET`, `AGENT_BRIDGE_WS_URL` | Backend và Agent / Backend | ký token và URL Bridge dùng để mở WebSocket tới Agent; secret trống thì không Bridge nào kết nối được |
| `AGENT2_CARLA_VALIDATION` | Agent | `off` / `optional` (mặc định) / `required`: kiểm kịch bản trên CARLA qua Bridge |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend | nạp lúc build, đổi giá trị thì phải build lại |

---

## 7.3 Deploy lên VPS bằng GitHub Actions

Render không còn dùng. Production là Docker Compose trên VPS của team:

- `deploy.yml` chạy khi push vào `main` (hoặc chạy tay) trên self-hosted runner `[self-hosted, team-65]`.
- Runner ghi `.env` từ secret `ENV_FILE`, chạy `docker compose -f docker-compose.yml up -d --build --remove-orphans`, rồi chờ `/health/ready` (Backend), `/health` (Agent) và trang chủ Frontend.
- `COMPOSE_PROJECT_NAME=p065` cố định nên volume Postgres giữ nguyên qua các lần deploy. `ENV_FILE` phải bật `COMPOSE_PROFILES=local-db` và không được đặt `DATABASE_URL`.
- `openai-switch.yml` bật/tắt key OpenAI hệ thống (biến `OPENAI_ENABLED`) mà không sửa `ENV_FILE`.

Chi tiết: [docs/17-deploy-vps.md](../17-deploy-vps.md).

---

## 7.4 Bài học vận hành

| Sự cố | Nguyên nhân | Cách xử lý |
|---|---|---|
| Đồng bộ Town04 báo HTTP 500; log Postgres ghi `database system was not properly shut down` | Một lệnh INSERT kèm khoảng 10 MB JSONB và 3.4 MB XML làm Postgres gói free (thời còn dùng Render) hết bộ nhớ và khởi động lại | Tách waypoint và OpenDRIVE ra bảng riêng, nén gzip, lưu một lần (Chương 5). Mỗi lần ghi còn dưới 1 MB |
| Backend báo `Name or service not known` khi kết nối DB | Hệ quả của việc trên: Postgres đang khởi động lại | Như trên. Bài học phụ: health check `/health/ready` không kiểm tra DB nên vẫn báo khoẻ |
| Sinh kịch bản lỗi `401` | `AGENT_API_KEY` của Backend và Agent lệch nhau sau khi chỉnh môi trường | Đặt lại cùng giá trị ở cả hai service |
| Sinh kịch bản lỗi `503 OPENAI_NOT_CONFIGURED` | Thiếu `OPENAI_API_KEY`, hoặc `OPENAI_ENABLED` khác `true` nên workflow xoá key | Thêm key vào `ENV_FILE` và bật `OPENAI_ENABLED`, hoặc người dùng nhập key riêng (docs/23) |
| Trang web báo "This page couldn't load" ngay sau deploy | Tab còn chạy mã JS của bản build cũ | Tải lại trang; trang `error.tsx` nhận diện và hướng dẫn trường hợp này |

---

## 7.5 Phân phối Bridge

Bridge là gói Python cài trên máy có CARLA:

- Script `install.sh` / `install.ps1` (Frontend phục vụ ở `/bridge/`) cài Bridge bằng `uv tool install` từ file wheel đặt cạnh script (`frontend/public/bridge/scenario_forge_bridge-<version>-py3-none-any.whl`; `SF_BRIDGE_SOURCE` đổi nguồn, ví dụ `git+…`), rồi chạy `setup-runner`. Muốn người dùng có bản mới thì phải build wheel mới, cập nhật tên wheel trong script và deploy Frontend.
- CLI chạy trên Python ≥ 3.10 bất kỳ và không import `carla`. Mọi lệnh tới CARLA (đọc catalog: `carla_catalog.py`, `cut_in_sites.py`, `map_facts.py`; ScenarioRunner; ghi trace; camera) chạy trong môi trường runner do `setup-runner` tạo (Python 3.8 với 0.9.15, 3.10 với 0.9.16), nên code đọc CARLA chỉ dùng thư viện chuẩn và cú pháp tương thích Python 3.8.
- Máy CARLA mặc định (chế độ `SHARED`) đăng ký bằng `python -m app.register_shared_bridge` trên Backend, rồi `scenario-forge-bridge login --token …`, `sync --shared`, `run` ([docs/22](../22-shared-runtime.md)).
- Có thể đóng gói thành file chạy đơn bằng PyInstaller (`bridge/scripts/build.sh`, `build.ps1`). PyInstaller không build chéo hệ điều hành, nên mỗi hệ điều hành phải build trên chính nó.
- Kiểm tra phiên bản đang cài: `scenario-forge-bridge --version`.

---

## 7.6 Quy trình git và AI log

- Làm việc trên nhánh cá nhân (ví dụ `vminhquan`), mở PR vào `main` theo mẫu `.github/PULL_REQUEST_TEMPLATE.md`. Nội dung `docs/guide/**` cần book-maintainers duyệt.
- Repo dùng hook ghi lại prompt AI: hook của Claude Code ghi vào `.ai-log/session.jsonl`, hook `pre-push` gửi log lên máy chủ chấm điểm rồi chuyển phần đã gửi vào `.ai-log/archive/`. Nội dung log không được commit.
- GitHub Actions: `ci.yml` chạy lint + test + build cho mỗi push vào `main` và mỗi PR; `deploy.yml` deploy lên VPS (Chương 8).

---

## Tóm tắt

- Compose tách file image và file dev; production deploy lên VPS bằng GitHub Actions self-hosted runner.
- Trên gói free, giới hạn bộ nhớ của Postgres quyết định cách lưu dữ liệu lớn.
- Bridge được cài từ wheel do Frontend phục vụ bằng `uv`, và code đọc CARLA phải tương thích Python 3.8.
