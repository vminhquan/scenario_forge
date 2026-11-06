# 09 — Docker Compose

Kiến trúc: [01](01-system-architecture.md). Deploy production: [17](17-deploy-vps.md).

## 1. Service

| Service | Build / image | Cổng host | Phụ thuộc | Ghi chú |
|---|---|---|---|---|
| `frontend` | `./frontend` (build arg `NEXT_PUBLIC_API_BASE_URL`) | 3000 | `backend` healthy | Production: stage `runner`, `node server.js` |
| `backend` | `./backend`, `env_file: .env` | 8000 | `migrate` xong | `AGENT_SERVICE_URL=http://agent:8100`. Health `/health/ready` |
| `migrate` | `./backend`, `env_file: .env` | — | `postgres` healthy (`required: false`) | `alembic upgrade head`, `restart: "no"` |
| `agent` | `./agent` | 8100 | — | Không đọc `.env` qua `env_file`; chỉ nhận các biến liệt kê trong `environment`. Health `/health` |
| `postgres` | `pgvector/pgvector:pg17` | `${POSTGRES_HOST_PORT:-5432}` | — | Chỉ chạy với profile `local-db`. Volume `postgres_data` |

Cổng 8100 của Agent được publish (không chỉ expose) vì Bridge trên máy CARLA kết nối thẳng `ws://<host>:8100/v1/bridge/ws`.

Không có MinIO, Redis, worker. Bridge không chạy trong Compose ([bridge/README.md](../bridge/README.md)).

## 2. Database

| Cách | Cấu hình `.env` |
|---|---|
| Postgres trong Compose (mặc định) | `COMPOSE_PROFILES=local-db`, `DB_PASSWORD=…`, **không** đặt `DATABASE_URL` |
| DB ngoài | `DATABASE_URL=postgresql+asyncpg://…`, bỏ `COMPOSE_PROFILES` |

Khi không đặt `DATABASE_URL`, `backend` và `migrate` dùng `postgresql+asyncpg://scenario:${DB_PASSWORD}@postgres:5432/scenario_forge`.

Production bắt buộc dùng Postgres trong Compose ([17](17-deploy-vps.md)).

## 3. Dev và production

| File | Khi nào nạp | Việc |
|---|---|---|
| `docker-compose.yml` | Luôn | Image production |
| `docker-compose.override.yml` | `docker compose up` tự nạp | `frontend` build target `dev` (`next dev`), mount `./frontend`; `backend`, `agent` chạy `uvicorn --reload`, mount `app/` (và `migrations/`, `alembic.ini`, `knowledge/`) |

| Việc | Lệnh |
|---|---|
| Chạy dev | `docker compose up --build` |
| Chạy image production | `docker compose -f docker-compose.yml up --build` |
| Migration mới | `docker compose run --rm migrate` |
| Đổi `requirements.txt` | `docker compose up -d --build backend migrate agent` |
| Đổi `frontend/package.json` | `docker compose up -d --build -V frontend` |
| Seed admin + project đầu tiên | `docker compose exec backend python -m app.seed` (đọc `INITIAL_*`) |
| Đăng ký máy CARLA mặc định | `docker compose exec backend python -m app.register_shared_bridge --name "Máy CARLA mặc định"` |
| Log | `docker compose logs -f backend agent` |
| Dừng, giữ dữ liệu | `docker compose down` (không thêm `-v`) |

## 4. Biến môi trường (`.env.example`)

| Nhóm | Biến | Dùng bởi |
|---|---|---|
| App | `APP_ENV`, `API_PREFIX`, `CORS_ORIGINS` | backend (`APP_ENV` cả agent) |
| Auth | `JWT_SECRET` (≥ 32 ký tự), `JWT_ACCESS_TTL_MINUTES`, `JWT_REFRESH_TTL_DAYS`, `WORKER_SERVICE_TOKEN` (≥ 16 ký tự) | backend |
| Service | `AGENT_API_KEY` | backend + agent (`X-API-Key`) |
| DB | `COMPOSE_PROFILES`, `DB_PASSWORD`, `POSTGRES_HOST_PORT`, (`DATABASE_URL`) | compose, backend, migrate |
| OpenAI | `OPENAI_API_KEY`, `AGENT2_MODEL_NAME` | backend (embedding) + agent |
| Embedding | `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `EMBEDDING_REQUEST_TIMEOUT_SECONDS`, `RAG_DATA_SOURCE` | backend |
| Chi phí | `LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK` | backend (báo cáo) |
| Bridge ⇄ Agent | `BRIDGE_AGENT_SECRET`, `AGENT_BRIDGE_WS_URL`, `AGENT2_CARLA_VALIDATION` | backend + agent |
| Frontend | `NEXT_PUBLIC_API_BASE_URL` | build frontend; cũng là `--server` trong lệnh pair hiện trên UI |
| Email | `RESEND_API_KEY`, `MAIL_FROM` | backend |
| Google | `GOOGLE_CLIENT_ID` (trống = ẩn nút) | backend |
| Seed | `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD`, `INITIAL_PROJECT_NAME`, `INITIAL_PROJECT_CODE` | `app.seed` |
| AI log | `AI_LOG_SERVER`, `AI_LOG_API_KEY`, `AI_LOG_DIR` | `scripts/` |

Biến không có trong `.env.example` nhưng backend đọc (`app/shared/config.py`): `SYSTEM_LLM_ENABLED`, `LLM_KEY_ENCRYPTION_SECRET` ([23](23-user-llm-key.md)), `SHARED_RUN_MAX_CASES`, `SHARED_RUNS_PER_USER_PER_HOUR` ([22](22-shared-runtime.md)), `BRIDGE_JOB_TIMEOUT_SECONDS`, `MAX_TRACE_BYTES`, `MAX_XOSC_SIZE_BYTES`, `AGENT_TIMEOUT_SECONDS`, `AGENT_BRIDGE_TOKEN_TTL_HOURS`.

Agent nhận thêm (mặc định trong compose): `AGENT2_LOG_LEVEL` (`INFO`), `AGENT2_LOG_MAX_CHARS` (4000), `AGENT2_CARLA_VALIDATION_TIMEOUT_S` (120).

Backend từ chối khởi động khi:

- `APP_ENV` khác `development`/`test` mà `JWT_SECRET` hoặc `WORKER_SERVICE_TOKEN` còn mặc định `development-…`;
- `EMBEDDING_DIM` khác 768 (cột `vector(768)`).

## 5. Nối Bridge khi chạy local

- `AGENT_BRIDGE_WS_URL=ws://<IP LAN của máy chạy Compose>:8100/v1/bridge/ws` (đổi khi IP đổi).
- `BRIDGE_AGENT_SECRET` trống → không Bridge nào nối được Agent; kiểm tra CARLA khi sinh bị bỏ qua (`optional`) hoặc lỗi (`required`).
- `NEXT_PUBLIC_API_BASE_URL` phải là địa chỉ máy CARLA truy cập được, vì Bridge dùng nó làm `--server`.

## 6. Địa chỉ local

| | URL |
|---|---|
| Frontend | http://localhost:3000 |
| OpenAPI | http://localhost:8000/docs |
| Backend health | http://localhost:8000/health/ready |
| Agent health | http://localhost:8100/health |
