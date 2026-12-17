# 09 — Vận hành

Tài liệu này trả lời: chạy hệ thống trên máy local thế nào, cấu hình biến môi trường nào, chạy migration và seed ra sao, dùng script quản trị nào, deploy lên VPS bằng GitHub Actions thế nào, kiểm tra sức khỏe và quay lui ra sao.

Nguồn code: [docker-compose.yml](../docker-compose.yml), [docker-compose.override.yml](../docker-compose.override.yml), [.env.example](../.env.example), [backend/Dockerfile](../backend/Dockerfile), [backend/start.sh](../backend/start.sh), [agent/Dockerfile](../agent/Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile), [.github/workflows/](../.github/workflows/), [backend/app/shared/config.py](../backend/app/shared/config.py), [agent/app/config.py](../agent/app/config.py), [bridge/scenario_forge_bridge/config.py](../bridge/scenario_forge_bridge/config.py), [backend/app/seed.py](../backend/app/seed.py), [backend/app/seed_test_suite.py](../backend/app/seed_test_suite.py), [backend/app/purge_behaviour.py](../backend/app/purge_behaviour.py), [backend/app/register_shared_bridge.py](../backend/app/register_shared_bridge.py).

Kiến trúc và cổng: [02](02-kien-truc.md).

## Service trong Docker Compose

| Service | Build / image | Cổng host | Chờ service nào | Health check trong Compose |
|---|---|---|---|---|
| `frontend` | `./frontend`, build arg `NEXT_PUBLIC_API_BASE_URL` | 3000 | `backend` healthy | Không có |
| `backend` | `./backend`, `env_file: .env` | 8000 | `migrate` chạy xong thành công | `GET http://localhost:8000/health/ready`, 10 s / lần, timeout 3 s, 10 lần |
| `migrate` | `./backend`, `env_file: .env` | — | `postgres` healthy (`required: false`) | Không có. `restart: "no"` |
| `agent` | `./agent`. Không có `env_file` | 8100 | Không chờ service nào | `GET http://localhost:8100/health`, 10 s / lần, timeout 3 s, 10 lần |
| `postgres` | `pgvector/pgvector:pg17`, chỉ với profile `local-db` | `${POSTGRES_HOST_PORT:-5432}` | — | `pg_isready -U scenario -d scenario_forge`, 5 s / lần, timeout 3 s, 20 lần |

Thứ tự khởi động:

```mermaid
flowchart LR
    P["postgres<br/>(profile local-db)"] -->|healthy| M["migrate<br/>alembic upgrade head"]
    M -->|completed| B["backend :8000"]
    B -->|healthy| F["frontend :3000"]
    A["agent :8100"]
```

Quy tắc theo file Compose:

- `agent` không đọc `.env` qua `env_file`. `agent` chỉ nhận các biến liệt kê trong khối `environment` của nó. Compose vẫn lấy giá trị cho các biến đó từ `.env` ở thư mục gốc.
- `backend` luôn nhận `AGENT_SERVICE_URL=http://agent:8100` từ Compose. Giá trị này thắng giá trị trong `.env`.
- `agent` luôn nhận `BACKEND_URL=http://backend:8000` từ Compose.
- Không có `DATABASE_URL` thì `backend` và `migrate` dùng `postgresql+asyncpg://scenario:${DB_PASSWORD}@postgres:5432/scenario_forge`.
- Bridge không chạy trong Compose. Cài Bridge: [bridge/README.md](../bridge/README.md), [07](07-bridge-va-chay-kich-ban.md).

## Chạy local bằng Docker Compose

### Hai chế độ

| Lệnh | File được nạp | Hành vi |
|---|---|---|
| `docker compose up --build` | `docker-compose.yml` + `docker-compose.override.yml` (tự nạp) | Chế độ dev: mount source vào container. `frontend` chạy `next dev` (stage `dev`). `backend` và `agent` chạy `uvicorn --reload --reload-dir app` |
| `docker compose -f docker-compose.yml up --build` | Chỉ `docker-compose.yml` | Image production: `frontend` chạy `node server.js` (stage `runner`), `backend` chạy `start.sh` |

Override dev mount các thư mục sau:

| Service | Mount |
|---|---|
| `frontend` | `./frontend:/app`; volume ẩn danh `/app/node_modules`, `/app/.next` |
| `backend`, `migrate` | `./backend/app`, `./backend/migrations`, `./backend/alembic.ini` |
| `agent` | `./agent/app`, `./agent/knowledge` |

### Các bước

1. Tạo file cấu hình:

   ```bash
   cp .env.example .env
   ```

2. Sửa `.env`. Thay mọi giá trị `replace-with-...` và `change-me-...`. Tối thiểu: `DB_PASSWORD`, `JWT_SECRET` (ít nhất 32 ký tự), `WORKER_SERVICE_TOKEN` (ít nhất 16 ký tự), `AGENT_API_KEY`, `BRIDGE_AGENT_SECRET`.
3. Đặt `OPENAI_API_KEY` nếu muốn dùng key hệ thống. Không đặt thì mỗi người dùng PHẢI nhập key riêng trong Cài đặt AI ([03](03-backend.md)).
4. Giữ `COMPOSE_PROFILES=local-db` và không đặt `DATABASE_URL` để dùng PostgreSQL trong Compose.
5. Khởi động:

   ```bash
   docker compose up --build
   ```

6. Tạo tài khoản quản trị đầu tiên: xem mục [Seed dữ liệu](#seed-dữ-liệu).
7. Mở các địa chỉ trong bảng dưới.

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| Backend OpenAPI | http://localhost:8000/docs |
| Backend health | http://localhost:8000/health/ready |
| agent health | http://localhost:8100/health |
| PostgreSQL | `localhost:${POSTGRES_HOST_PORT}` (`.env.example`: 5432) |

`.env.example` đặt `POSTGRES_HOST_PORT=5432`. Máy đã có PostgreSQL ở cổng 5432 thì đổi giá trị này (ví dụ 5433).

### Khi thay đổi code

| Thay đổi | Lệnh (chế độ dev) |
|---|---|
| Code trong `frontend/`, `backend/app/`, `agent/app/` | Không cần lệnh. Service tự reload |
| Thêm file migration | `docker compose run --rm migrate` |
| `backend/requirements.txt` hoặc `agent/requirements.txt` | `docker compose up -d --build backend migrate agent` |
| `frontend/package.json` | `docker compose up -d --build -V frontend` |

Nguồn: comment trong [docker-compose.override.yml](../docker-compose.override.yml) và [README.md](../README.md).

### Nối Bridge với stack local

1. Đặt `AGENT_BRIDGE_WS_URL=ws://<IP LAN của máy chạy Compose>:8100/v1/bridge/ws`. Đổi giá trị khi IP LAN đổi (comment trong `.env.example`).
2. Đặt cùng một `BRIDGE_AGENT_SECRET` cho Backend và agent. Cả hai đọc biến này từ `.env`.
3. `NEXT_PUBLIC_API_BASE_URL` là giá trị `--server` trong lệnh ghép Bridge mà giao diện hiển thị (comment trong `.env.example`).

INFERENCE: Bridge chạy trên máy khác thì `http://localhost:8000/api/v1` không trỏ tới máy chạy Compose. Khi đó truyền `--server http://<IP LAN>:8000/api/v1` cho lệnh `pair`.

### Dừng

```bash
docker compose down
```

> **CẢNH BÁO:** `docker compose down -v` xóa volume `postgres_data`. Hậu quả: mất toàn bộ dữ liệu, gồm người dùng, test case, file XOSC, trace và catalog CARLA. Artifact lưu trong PostgreSQL, nên không còn bản nào ngoài volume này.

## Biến môi trường

Backend đọc biến qua `pydantic-settings`. Tên biến là tên trường viết hoa ([config.py](../backend/app/shared/config.py)). agent đọc biến qua `validation_alias` ([agent/app/config.py](../agent/app/config.py)).

Cột "Mặc định" là giá trị trong code khi biến không được đặt. Cột ".env.example" là giá trị mẫu.

### Ứng dụng và xác thực

| Biến | Service | Ý nghĩa | Mặc định | .env.example |
|---|---|---|---|---|
| `APP_ENV` | backend | `development` hoặc `test` nới các kiểm tra bảo mật (xem dưới). Compose cũng truyền biến này cho agent, nhưng code agent không đọc | `development` | `development` |
| `API_PREFIX` | backend | Tiền tố mọi router | `/api/v1` | `/api/v1` |
| `CORS_ORIGINS` | backend | Danh sách origin, phân cách bằng dấu phẩy | `http://localhost:3000` | `http://localhost:3000` |
| `JWT_SECRET` | backend | Khóa ký JWT. Ít nhất 32 ký tự. Cũng là nguồn khóa mã hóa API key người dùng khi `LLM_KEY_ENCRYPTION_SECRET` trống | `development-only-change-before-production-123456` | placeholder |
| `JWT_ACCESS_TTL_MINUTES` | backend | Thời hạn access token (phút) | 15 | 15 |
| `JWT_REFRESH_TTL_DAYS` | backend | Thời hạn refresh token (ngày) | 7 | 7 |
| `WORKER_SERVICE_TOKEN` | backend | Ít nhất 16 ký tự. Code chỉ kiểm tra biến này trong validator của `Settings` | `development-worker-token-change-me` | placeholder |
| `GOOGLE_CLIENT_ID` | backend | Client ID OAuth 2.0 của Google. Trống thì giao diện ẩn nút đăng nhập Google | `""` | trống |
| `RESEND_API_KEY` | backend | Key gửi email qua Resend | không có | trống |
| `MAIL_FROM` | backend | Địa chỉ gửi email. PHẢI dùng domain đã xác minh trên Resend | `Scenario Forge <onboarding@resend.dev>` | như mặc định |
| `LLM_KEY_ENCRYPTION_SECRET` | backend | Khóa mã hóa API key OpenAI của người dùng | `""` (dùng `JWT_SECRET`) | không có |

Backend từ chối khởi động khi:

- `APP_ENV` khác `development` và `test`, và `JWT_SECRET` hoặc `WORKER_SERVICE_TOKEN` còn bắt đầu bằng `development-`.
- `EMBEDDING_DIM` khác 768. Cột vector trong migration có kích thước 768.

Không có `RESEND_API_KEY`: khi `APP_ENV` là `development` hoặc `test`, Backend ghi nội dung email (kèm mã) vào log. Môi trường khác trả lỗi 503 `MAIL_UNAVAILABLE` ([mailer.py](../backend/app/shared/infrastructure/mailer.py)).

### Cơ sở dữ liệu và Compose

| Biến | Service | Ý nghĩa | Mặc định | .env.example |
|---|---|---|---|---|
| `COMPOSE_PROFILES` | docker compose | `local-db` bật service `postgres` | không có | `local-db` |
| `DB_PASSWORD` | postgres, backend, migrate | Mật khẩu user `scenario` | Compose không có mặc định | placeholder |
| `POSTGRES_HOST_PORT` | postgres | Cổng host của PostgreSQL | 5432 | 5432 |
| `DATABASE_URL` | backend, migrate | URL cơ sở dữ liệu ngoài. URL `postgres://` hoặc `postgresql://` được đổi sang `postgresql+asyncpg://` | Compose: `postgresql+asyncpg://scenario:${DB_PASSWORD}@postgres:5432/scenario_forge` | không đặt |
| `COMPOSE_PROJECT_NAME` | docker compose | Tên project Compose. Workflow production đặt `p065` | tên thư mục | không có |

### OpenAI, embedding và chi phí

| Biến | Service | Ý nghĩa | Mặc định | .env.example |
|---|---|---|---|---|
| `OPENAI_API_KEY` | backend, agent | Key OpenAI của hệ thống | không có | trống |
| `SYSTEM_LLM_ENABLED` | backend | Hệ thống có cho dùng key chung không. Không đặt: bật khi có `OPENAI_API_KEY`. Workflow deploy tự ghi biến này | không đặt | không có |
| `AGENT_MODEL_NAME` | agent, backend | Model của key hệ thống. Backend hiển thị trong Cài đặt AI | `gpt-4o-mini` | `gpt-4o-mini` |
| `AGENT2_*` (tên cũ) | agent, backend | Tên trước khi đổi agent2 → agent. `docker-compose.yml` và Backend vẫn đọc khi thiếu tên `AGENT_*` tương ứng. NÊN đổi sang `AGENT_*` trong `.env` và secret `ENV_FILE` | — | — |
| `EMBEDDING_PROVIDER` | backend | `openai` bật embedding. Giá trị khác tắt embedding | `disabled` | `openai` |
| `EMBEDDING_MODEL` | backend | Model embedding | `text-embedding-3-small` | như mặc định |
| `EMBEDDING_DIM` | backend | PHẢI là 768 | 768 | 768 |
| `EMBEDDING_REQUEST_TIMEOUT_SECONDS` | backend | Timeout gọi embedding (giây) | 15.0 | 15 |
| `RAG_DATA_SOURCE` | backend | PHẢI là `postgres`. Giá trị khác làm API tìm kiếm trả lỗi | `postgres` | `postgres` |
| `LLM_PRICE_INPUT_PER_MTOK` | backend | Giá USD / 1 triệu token đầu vào cho báo cáo chi phí | 0.15 | 2.50 |
| `LLM_PRICE_OUTPUT_PER_MTOK` | backend | Giá USD / 1 triệu token đầu ra | 0.60 | 10.00 |

Embedding chỉ chạy khi `EMBEDDING_PROVIDER=openai` và key hệ thống đang bật (`system_llm_on`) ([embedding.py](../backend/app/modules/search/embedding.py)).

### Backend ⇄ agent ⇄ Bridge

| Biến | Service | Ý nghĩa | Mặc định | .env.example |
|---|---|---|---|---|
| `AGENT_API_KEY` | backend, agent | Header `X-API-Key` giữa Backend và agent. Hai bên PHẢI giống nhau | `""` / không có | placeholder |
| `AGENT_SERVICE_URL` | backend | URL agent. Compose ép `http://agent:8100`. Trống thì API sinh trả 503 | `http://localhost:8100` | không có |
| `AGENT_TIMEOUT_SECONDS` | backend | Timeout đọc stream từ agent (giây) | 600.0 | không có |
| `BACKEND_URL` | agent | URL Backend cho bước lưu. Compose ép `http://backend:8000`. Thiếu thì agent trả 503 `BACKEND_NOT_CONFIGURED` | không có | không có |
| `BRIDGE_AGENT_SECRET` | backend, agent | Khóa HMAC ký và kiểm tra token Bridge → agent. Trống thì không Bridge nào nối được agent | `""` | placeholder |
| `AGENT_BRIDGE_WS_URL` | backend | Địa chỉ agent mà máy CARLA truy cập được, gửi cho Bridge trong `bridge.welcome` | `""` | `ws://<lan-ip-of-this-machine>:8100/v1/bridge/ws` |
| `AGENT_BRIDGE_TOKEN_TTL_HOURS` | backend | Thời hạn token Bridge → agent (giờ) | 24 | không có |
| `AGENT_CARLA_VALIDATION` | agent | `off` / `optional` / `required`: kiểm tra kịch bản trên CARLA | `optional` | `optional` |
| `AGENT_CARLA_VALIDATION_TIMEOUT_S` | agent | Giới hạn một lần chạy kiểm tra (giây) | 120 | không có |
| `AGENT_LOG_LEVEL` | agent | `INFO`: mọi lượt LLM, tool call, kết quả. `DEBUG`: thêm system prompt và XOSC | `INFO` | không có |
| `AGENT_LOG_MAX_CHARS` | agent | Độ dài tối đa của một giá trị trong log. 0 = không cắt | 4000 | không có |

### Phiên chạy, máy CARLA mặc định, giới hạn kích thước

| Biến | Service | Ý nghĩa | Mặc định |
|---|---|---|---|
| `BRIDGE_JOB_TIMEOUT_SECONDS` | backend | Giới hạn mỗi test case, gửi trong `run.assign`. Job `RUNNING` quá giá trị này + 60 s bị đánh `TIMEOUT` | 300 |
| `SHARED_CARLA_VERSION` | backend | Phiên bản CARLA của máy mặc định | `0.9.15` |
| `SHARED_RUN_MAX_CASES` | backend | Số test case tối đa mỗi phiên chạy trên máy mặc định | 10 |
| `SHARED_RUNS_PER_USER_PER_HOUR` | backend | Số phiên chạy tối đa mỗi người mỗi giờ trên máy mặc định | 5 |
| `MAX_TRACE_BYTES` | backend | Kích thước tối đa một trace | 20 MiB |
| `MAX_XOSC_SIZE_BYTES` | backend | Kích thước tối đa một file XOSC | 10 MiB |
| `MAX_CATALOG_UPLOAD_BYTES` | backend | Kích thước tối đa một catalog tải lên | 50 MiB |

`.env.example` không có các biến trong bảng này.

### Tài khoản khách

| Biến | Service | Ý nghĩa | Mặc định | .env.example |
|---|---|---|---|---|
| `GUEST_ENABLED` | backend | Bật "Dùng thử không cần đăng nhập" | `true` | `true` |
| `GUEST_LLM_QUOTA` | backend | Số lượt sinh bằng key hệ thống của một khách | 5 | 5 |
| `GUEST_RETENTION_DAYS` | backend | Số ngày không có phiên đăng nhập trước khi khách bị `SUSPENDED` và project bị xóa mềm | 7 | 7 |
| `GUEST_CREATIONS_PER_IP_PER_HOUR` | backend | Số khách tạo mới mỗi IP mỗi giờ. Bỏ qua khi `APP_ENV` là `development` / `test`. 0 = tắt | 3 | 3 |

Backend quét khách hết hạn mỗi `CLEANUP_SECONDS = 3600` giây ([guest.py](../backend/app/modules/identity/guest.py)).

### Frontend, seed, AI log, tiến trình

| Biến | Service | Ý nghĩa | Mặc định |
|---|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | frontend (build arg; runtime trong chế độ dev) | URL API trình duyệt gọi. Đóng vào image lúc build | `http://localhost:8000/api/v1` |
| `INITIAL_ADMIN_EMAIL` | `app.seed` | Email quản trị viên đầu tiên. Bắt buộc khi chạy seed | không có |
| `INITIAL_ADMIN_PASSWORD` | `app.seed` | Mật khẩu quản trị viên đầu tiên. Bắt buộc khi chạy seed | không có |
| `INITIAL_ADMIN_DISPLAY_NAME` | `app.seed` | Tên hiển thị | `Scenario Forge Admin` |
| `INITIAL_PROJECT_NAME` | `app.seed` | Tên project đầu tiên | `Scenario Forge` |
| `INITIAL_PROJECT_CODE` | `app.seed` | Mã project đầu tiên | `DEFAULT` |
| `AI_LOG_SERVER`, `AI_LOG_API_KEY`, `AI_LOG_DIR` | `scripts/submit_log.py`, `scripts/sync_ai_log.py` | Gửi log prompt AI lên máy chủ chấm điểm | `AI_LOG_DIR=.ai-log` |
| `RUN_MIGRATIONS` | backend (`start.sh`) | `1`: chạy `alembic upgrade head` trước khi phục vụ. Compose không dùng | `0` |
| `PORT` | backend, agent (Dockerfile) | Cổng uvicorn | backend 8000, agent 8100 |

### Bridge (máy có CARLA)

| Biến | Ý nghĩa |
|---|---|
| `SF_BRIDGE_CONFIG_DIR` | Đổi thư mục chứa `config.json` của Bridge |
| `SF_BRIDGE_TOKEN_STORE` | `file`: lưu device token trong file thay vì keyring. Mẫu systemd của máy mặc định dùng giá trị này |

Cấu hình khác của Bridge (server, CARLA host/port, runner) nằm trong `config.json`, không phải biến môi trường ([config.py](../bridge/scenario_forge_bridge/config.py)).

## Migration

- Công cụ: Alembic. URL lấy từ `DATABASE_URL` qua `get_settings()`, bỏ `+asyncpg` ([migrations/env.py](../backend/migrations/env.py)).
- Service `migrate` chạy `alembic upgrade head` mỗi lần `docker compose up`. `backend` chỉ khởi động khi `migrate` thoát thành công.
- Revision mới nhất: `0020_agent_generation_mode`. Danh sách migration: [04](04-co-so-du-lieu.md).

| Việc | Lệnh |
|---|---|
| Áp migration mới | `docker compose run --rm migrate` |
| Xem log migration | `docker compose logs migrate` |
| Hạ migration | `docker compose run --rm migrate alembic downgrade <revision>` |

> **CẢNH BÁO:** hạ migration có thể làm mất dữ liệu hoặc không chạy được. Sao lưu cơ sở dữ liệu trước khi hạ.
>
> - `0007_flat_test_cases`: `downgrade` raise `NotImplementedError`. Không hạ qua revision này được.
> - `0016_shared_runtime`: giá trị enum `TRACE` ở lại vì PostgreSQL không xóa được giá trị enum.
> - `0019_invalid_verdict`: `downgrade` đổi mọi phán quyết `INVALID` thành `ERROR`. Thông tin `INVALID` mất vĩnh viễn.

## Seed dữ liệu

### Tài khoản quản trị và project đầu tiên

1. Đặt `INITIAL_ADMIN_EMAIL` và `INITIAL_ADMIN_PASSWORD` trong `.env`. Có thể đặt thêm `INITIAL_ADMIN_DISPLAY_NAME`, `INITIAL_PROJECT_NAME`, `INITIAL_PROJECT_CODE`.
2. Chạy:

   ```bash
   docker compose exec backend python -m app.seed
   ```

Script [seed.py](../backend/app/seed.py):

- Tạo user `ACTIVE` nếu email chưa có. User đã có thì giữ nguyên, kể cả mật khẩu.
- Tạo project theo `INITIAL_PROJECT_CODE` nếu chưa có.
- Gán user vai trò `ADMIN` trong project, với `OWNER_DEFAULT_RESPONSIBILITIES`.
- Chạy lại không tạo bản trùng.

Thiếu `INITIAL_ADMIN_EMAIL` hoặc `INITIAL_ADMIN_PASSWORD` thì script dừng với `KeyError`. Có thể bỏ qua seed và đăng ký tài khoản tại `/register` (comment trong `.env.example`).

INFERENCE: `backend` đọc `.env` lúc container khởi động. Thêm biến `INITIAL_*` sau đó thì phải tạo lại container `backend` trước khi chạy seed.

### Test case mẫu (chỉ development)

```bash
docker compose exec backend python -m app.seed_test_suite [PROJECT_CODE]
```

Script [seed_test_suite.py](../backend/app/seed_test_suite.py) thêm 24 test case `APPROVED` với `scenario_input = {"source": "SEED"}`. Chạy lại bỏ qua tiêu đề đã có.

> **CẢNH BÁO:** không truyền `PROJECT_CODE` thì script thêm dữ liệu giả vào mọi project `ACTIVE`. Không chạy script này trên production.

Test case mẫu không có file XOSC. Backend bỏ qua test case không có XOSC khi tạo phiên chạy (lý do `NO_XOSC` trong [runs_router.py](../backend/app/modules/bridge/runs_router.py)).

## Script quản trị

### Đăng ký máy CARLA mặc định: `register_shared_bridge`

```bash
docker compose exec backend python -m app.register_shared_bridge --name "Máy CARLA mặc định"
```

Script [register_shared_bridge.py](../backend/app/register_shared_bridge.py):

1. Tìm Bridge `is_shared = true` chưa bị thu hồi.
2. Đã có và không có `--rotate`: in thông báo, không đổi gì.
3. Chưa có: tạo Bridge `is_shared = true` với token mới.
4. Đã có và có `--rotate`: thay hash token, đặt lại tên theo `--name`.
5. Thu hồi mọi `BridgeConnection` còn hiệu lực của Bridge đó. Máy từng là Bridge OWN của project nào thì rời project đó.
6. Ghi audit `bridge.shared.register` hoặc `bridge.shared.rotate`.
7. In device token một lần.

Sau đó, trên máy CARLA mặc định:

```bash
scenario-forge-bridge login --token <device-token> --server https://<api>/api/v1
scenario-forge-bridge setup-runner --carla <version> --carla-root /opt/carla
scenario-forge-bridge sync --shared
scenario-forge-bridge run
```

Nguồn lệnh: docstring script và [scenario-forge-bridge.service](../bridge/scripts/systemd/scenario-forge-bridge.service). Mẫu systemd: [bridge/scripts/systemd/](../bridge/scripts/systemd/).

> **CẢNH BÁO:** `--rotate` cấp token mới. Token cũ không dùng được nữa. Hậu quả: máy CARLA mặc định không xác thực được tới khi chạy lại `login --token <token mới>`. Trong thời gian đó, mọi project SHARED không chạy và không kiểm tra kịch bản trên CARLA được.

`--rotate` không truyền `--name` thì tên Bridge bị đặt lại thành giá trị mặc định `Máy CARLA mặc định`.

Token chỉ in ra một lần. Backend chỉ lưu hash của token.

### Xóa test case của một hành vi: `purge_behaviour`

Script [purge_behaviour.py](../backend/app/purge_behaviour.py) xóa test case có `scenario_input.test_spec.test_scenario.behaviour` bằng giá trị cho trước.

1. Chạy thử (mặc định, không xóa gì):

   ```bash
   docker compose exec backend python -m app.purge_behaviour --behaviour rear_approach
   ```

   Script in `DRY RUN`, danh sách test case và số bản ghi sẽ bị xóa.
2. Kiểm tra danh sách.
3. Sao lưu cơ sở dữ liệu.
4. Xóa thật:

   > **CẢNH BÁO:** `--apply` xóa vĩnh viễn trong một transaction. Hậu quả: mất các test case khớp, cùng run job, run result, suite item, quyết định duyệt, liên kết tag, tài liệu tìm kiếm, artifact XOSC và artifact của kết quả chạy. Không có lệnh hoàn tác.

   ```bash
   docker compose exec backend python -m app.purge_behaviour --behaviour rear_approach --apply
   ```

Dữ liệu được giữ lại:

| Dữ liệu | Xử lý |
|---|---|
| `ScenarioGeneration` đã được nhận thành test case | Giữ dòng, xóa liên kết `accepted_test_case_id` |
| Artifact còn được test case hoặc kết quả chạy khác dùng | Giữ |
| Audit log, phiên sinh | Giữ |
| `TestSuiteRun` | Giữ dòng và bộ đếm |

### Script trong `scripts/`

Các script trong [scripts/](../scripts/) không nằm trong luồng Compose hay deploy.

| Script | Việc (theo docstring) |
|---|---|
| `submit_log.py`, `sync_ai_log.py`, `log_hook.py`, `log_manual.py`, `setup_hooks.sh`, `setup_hooks.ps1` | Ghi và gửi log prompt AI (`AI_LOG_*`) |
| `switch_carla_map.py`, `test_carla_steps.py`, `verify_local_maps.py`, `smoke_closed_loop.py`, `local_demo.py` | Thử nghiệm trực tiếp với CARLA |

UNKNOWN: các script còn lại (`calibrate_metrics.py`, `verify_phase1.py`, `reconcile_local_verdicts.py`, `compare_no_rag.py`, `demo_live_carla_workflow.py`...) còn chạy được với code hiện tại hay không. [scripts/setup.sh](../scripts/setup.sh) gọi `uvicorn src.main:app` và tạo `data/chroma`. Repo không có các đường dẫn này.

## Deploy lên VPS bằng GitHub Actions

### Workflow

| File | Trigger | Runner | Việc |
|---|---|---|---|
| [ci.yml](../.github/workflows/ci.yml) | `push` vào `main`, mọi `pull_request`, `workflow_dispatch` | `ubuntu-latest` | Lint, test, build từng thành phần. Không cần secret. Chi tiết: [10](10-kiem-thu.md) |
| [deploy.yml](../.github/workflows/deploy.yml) | `push` vào `main`, `workflow_dispatch` | `[self-hosted, team-65]` | Build và khởi động stack production |
| [openai-switch.yml](../.github/workflows/openai-switch.yml) | `workflow_dispatch` | `[self-hosted, team-65]` | Bật / tắt key OpenAI hệ thống, không build lại |

Đặc điểm chung của `deploy.yml` và `openai-switch.yml`:

- `concurrency.group: deploy-team-65`, `cancel-in-progress: false`. Hai workflow xếp hàng, không hủy nhau.
- `COMPOSE_PROJECT_NAME: p065`. Container có tên `p065-<service>-1`. Volume dữ liệu là `p065_postgres_data`.
- Lệnh Compose: `docker compose -f docker-compose.yml`. Production không nạp `docker-compose.override.yml`.

`deploy.yml` không phụ thuộc `ci.yml`. Deploy chạy cả khi CI thất bại.

### Secret và biến cần có

Đặt tại Settings → Secrets and variables → Actions.

| Loại | Tên | Dùng ở | Ý nghĩa |
|---|---|---|---|
| Secret | `ENV_FILE` | deploy, openai-switch | Toàn bộ nội dung `.env` production. Trống thì workflow dừng |
| Variable | `OPENAI_ENABLED` | deploy, openai-switch | `true` bật key OpenAI hệ thống. Giá trị khác hoặc không đặt thì tắt |

`ENV_FILE` PHẢI thỏa các điều kiện sau. Sai thì bước "Check database settings" dừng deploy:

| Điều kiện | Thông báo lỗi |
|---|---|
| Không có dòng `DATABASE_URL=` | `ENV_FILE sets DATABASE_URL (external DB)...` |
| Có `COMPOSE_PROFILES=...local-db...` | `ENV_FILE must set COMPOSE_PROFILES=local-db...` |
| Có `DB_PASSWORD=` khác rỗng | `ENV_FILE must set DB_PASSWORD...` |

`ENV_FILE` NÊN có thêm, theo code:

- `APP_ENV` khác `development`, cùng `JWT_SECRET` và `WORKER_SERVICE_TOKEN` không bắt đầu bằng `development-`.
- `RESEND_API_KEY`. Thiếu thì đăng ký và đặt lại mật khẩu trả 503 ngoài `development`.
- `AGENT_API_KEY`, `BRIDGE_AGENT_SECRET`, `AGENT_BRIDGE_WS_URL`, `CORS_ORIGINS`, `NEXT_PUBLIC_API_BASE_URL`. `.env.example` ghi giá trị production mẫu `https://api.c4-app-065.io.vn/api/v1` và `wss://bridge.c4-app-065.io.vn/v1/bridge/ws`.

### Các bước của `deploy.yml`

1. `actions/checkout@v4` lấy ref vừa push hoặc ref chọn khi chạy tay.
2. Ghi `ENV_FILE` ra `.env`, `chmod 600`.
3. Xóa mọi dòng `SYSTEM_LLM_ENABLED=`. Thêm `SYSTEM_LLM_ENABLED=true` khi `OPENAI_ENABLED` là `true`, ngược lại `false`.
4. `OPENAI_ENABLED` khác `true`: đặt `OPENAI_API_KEY=` rỗng trong `.env`.
5. Kiểm tra cấu hình cơ sở dữ liệu (bảng trên).
6. `docker compose -f docker-compose.yml up -d --build --remove-orphans`.
7. Health check: tối đa 40 lần, cách nhau 5 s. Cả ba URL phải trả 2xx:
   - `http://localhost:8000/health/ready`
   - `http://localhost:8100/health`
   - `http://localhost:3000`
8. Health check thất bại: in `ps`, in `logs --tail=150 migrate backend agent frontend`, job thất bại.
9. Luôn in `ps`. Thành công thì chạy `docker image prune -f`.

Job có `timeout-minutes: 40`.

Thay đổi `ENV_FILE` không tự deploy. Chạy lại Deploy để áp dụng. `NEXT_PUBLIC_API_BASE_URL` đóng vào image Frontend, nên đổi giá trị này PHẢI chạy Deploy.

### Bật / tắt key OpenAI hệ thống: `openai-switch.yml`

1. Đặt variable `OPENAI_ENABLED` thành `true` hoặc `false`.
2. Actions → **OpenAI switch** → Run workflow.

Workflow:

1. Không checkout. Workflow dùng `docker-compose.yml` và image của lần deploy trước trong workspace của runner. Không có `docker-compose.yml` thì dừng với `No deploy found ... Run the Deploy workflow first.`
2. Ghi lại `.env` từ `ENV_FILE` như bước 2–4 của Deploy.
3. Tạo lại hai container: `docker compose -f docker-compose.yml up -d --no-build --no-deps --force-recreate agent backend`.
4. Health check: tối đa 24 lần, cách nhau 5 s, chỉ trên `http://localhost:8100/health`. Workflow báo `OpenAI ON` hoặc `OpenAI OFF` theo `docker exec p065-agent-1 printenv OPENAI_API_KEY`.

Hệ quả:

- Deploy sau đó đọc cùng `OPENAI_ENABLED`, nên trạng thái được giữ.
- Workflow ghi lại toàn bộ `.env` từ `ENV_FILE`. Mọi thay đổi khác trong `ENV_FILE` cũng áp dụng cho `agent` và `backend` lúc này. `frontend` không được build lại.
- Health check không kiểm tra `backend`.
- Tắt key hệ thống: người dùng PHẢI nhập API key riêng trong Cài đặt AI để sinh kịch bản; tìm kiếm không tạo embedding ([03](03-backend.md)).

### Kiểm tra trên VPS

Chạy trong workspace của runner. UNKNOWN: đường dẫn workspace trên VPS.

```bash
export COMPOSE_PROJECT_NAME=p065
docker compose -f docker-compose.yml ps
curl -fsS http://localhost:8000/health/ready
curl -fsS http://localhost:8100/health
curl -fsS -o /dev/null -w '%{http_code}\n' http://localhost:3000
docker compose -f docker-compose.yml logs --tail=200 -f backend agent
docker compose -f docker-compose.yml logs migrate
```

Không đặt `COMPOSE_PROJECT_NAME=p065` thì Compose lấy tên thư mục và không thấy các container đã deploy.

Lệnh quản trị trên production dùng cùng tiền tố:

```bash
docker compose -f docker-compose.yml exec backend python -m app.seed
docker compose -f docker-compose.yml exec backend python -m app.register_shared_bridge --name "Máy CARLA mặc định"
```

## Health check

| Endpoint | Service | Trả về | Kiểm tra gì |
|---|---|---|---|
| `GET /health/live` | backend | `{"status": "ok"}` | Tiến trình trả lời HTTP |
| `GET /health/ready` | backend | `{"status": "ready"}` | Tiến trình trả lời HTTP. Endpoint không truy vấn cơ sở dữ liệu |
| `GET /health` | agent | `{"status": "ok", "model": <AGENT_MODEL_NAME>}` | Tiến trình trả lời HTTP. Endpoint không gọi OpenAI hay Backend |
| `GET /` | frontend | Trang HTML | Next.js trả lời |

Nguồn: [backend/app/main.py](../backend/app/main.py), [agent/app/api.py](../agent/app/api.py).

INFERENCE: health check xanh không chứng minh Backend kết nối được cơ sở dữ liệu hay agent gọi được OpenAI. Kiểm tra thêm bằng log `migrate` và `backend`.

## Quay lui (rollback)

Workflow không có bước rollback.

| Cách | Làm |
|---|---|
| Revert code | `git revert <commit>` trên `main`, push. Deploy chạy với code đã revert |
| Deploy ref cũ | Actions → **Deploy** → Run workflow, chọn branch hoặc tag cũ. Bước checkout lấy ref được chọn |

> **CẢNH BÁO:** quay lui code không hạ migration. Service `migrate` chỉ chạy `alembic upgrade head`. Code cũ chạy trên schema mới có thể lỗi. Hạ schema phải chạy `alembic downgrade` bằng tay, sau khi sao lưu, và có các giới hạn ở mục [Migration](#migration).

### Sao lưu

Repo không có script sao lưu. Artifact (XOSC, trace) nằm trong PostgreSQL, nên bản dump cơ sở dữ liệu gồm cả file. Lệnh mẫu dùng tên user và database trong Compose:

```bash
docker compose -f docker-compose.yml exec -T postgres pg_dump -U scenario scenario_forge | gzip > backup.sql.gz
```

> **CẢNH BÁO:** không chạy `docker compose -f docker-compose.yml down -v` trên VPS. Hậu quả: xóa volume `p065_postgres_data` và mất toàn bộ dữ liệu production.

UNKNOWN: lịch sao lưu tự động trên VPS.

## UNKNOWN

- UNKNOWN: cấu hình reverse proxy và TLS trên VPS. `.env.example` nhắc Caddy. Repo không có file cấu hình Caddy.
- UNKNOWN: đường dẫn workspace của self-hosted runner trên VPS.
- UNKNOWN: lịch sao lưu cơ sở dữ liệu production.
- UNKNOWN: mục đích hiện tại của `WORKER_SERVICE_TOKEN`. Code chỉ kiểm tra độ dài và giá trị mặc định.
