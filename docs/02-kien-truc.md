# 02 — Kiến trúc

Tài liệu này trả lời: hệ thống gồm những thành phần nào, thành phần nào gọi thành phần nào, qua giao thức gì, dữ liệu lưu ở đâu. Tài liệu cũng mô tả hai luồng chính (phiên sinh, phiên chạy) và hai chế độ CARLA (SHARED, OWN).

Nguồn code: [docker-compose.yml](../docker-compose.yml), [backend/app/main.py](../backend/app/main.py), [backend/app/modules/bridge/](../backend/app/modules/bridge/), [backend/app/modules/builder/service.py](../backend/app/modules/builder/service.py), [backend/app/modules/generation/agent_client.py](../backend/app/modules/generation/agent_client.py), [backend/app/modules/runtime/](../backend/app/modules/runtime/), [agent/app/api.py](../agent/app/api.py), [agent/app/bridges.py](../agent/app/bridges.py), [bridge/scenario_forge_bridge/](../bridge/scenario_forge_bridge/), [frontend/src/lib/api.ts](../frontend/src/lib/api.ts).

## Thành phần và cổng

| Thành phần | Thư mục | Công nghệ | Chạy ở đâu | Cổng |
|---|---|---|---|---|
| Frontend | `frontend/` | Next.js, `output: "standalone"` | Docker Compose, service `frontend` | 3000 |
| Backend | `backend/` | FastAPI, SQLAlchemy async | Docker Compose, service `backend` | 8000 |
| migrate | `backend/migrations/` | Alembic, chạy `alembic upgrade head` rồi thoát | Docker Compose, service `migrate` | — |
| agent | `agent/` | FastAPI + LangGraph, OpenAI SDK | Docker Compose, service `agent` | 8100 |
| PostgreSQL | — | image `pgvector/pgvector:pg17` | Docker Compose, service `postgres`, chỉ với profile `local-db` | `${POSTGRES_HOST_PORT:-5432}` → 5432 |
| Bridge | `bridge/` | CLI Python `scenario-forge-bridge` | Máy có CARLA, ngoài Docker Compose | Không mở cổng nào |
| CARLA + ScenarioRunner | ngoài repo | CARLA server; ScenarioRunner chạy trong Python riêng (`runner_python`) | Máy có CARLA | CARLA RPC 2000 (`DEFAULT_PORT` trong [carla_probe.py](../bridge/scenario_forge_bridge/carla_probe.py)) |
| OpenAI API | dịch vụ ngoài | Chat (agent), embedding và kiểm tra key (Backend) | Internet | HTTPS |
| Resend | dịch vụ ngoài | Gửi email mã xác minh và đặt lại mật khẩu ([mailer.py](../backend/app/shared/infrastructure/mailer.py)) | Internet | HTTPS |
| Google | dịch vụ ngoài | Backend lấy khóa công khai để kiểm tra token đăng nhập Google ([google.py](../backend/app/modules/identity/google.py)) | Internet | HTTPS |

Repo không có Redis, MinIO, Celery hay service worker riêng. `backend/requirements.txt` và `agent/requirements.txt` không có thư viện cho các dịch vụ đó.

## Sơ đồ thành phần

Mũi tên chỉ chiều mở kết nối. Nhãn ghi giao thức và đường dẫn.

```mermaid
flowchart LR
    BRW([Trình duyệt])

    subgraph SRV["Máy chủ · Docker Compose"]
        FE["Frontend<br/>Next.js :3000"]
        BE["Backend<br/>FastAPI :8000"]
        AG["agent<br/>LangGraph :8100"]
        MG["migrate<br/>Alembic"]
        DB[("PostgreSQL 17<br/>+ pgvector")]
    end

    subgraph CM["Máy có CARLA · sau NAT"]
        BR["Bridge<br/>scenario-forge-bridge"]
        SR["ScenarioRunner<br/>(Python riêng)"]
        CA["CARLA :2000"]
    end

    OAI["OpenAI API"]
    EXT["Resend · Google"]

    BRW -->|"HTTP: tải trang"| FE
    BRW -->|"HTTP REST + JWT<br/>/api/v1/..."| BE
    BRW -->|"WebSocket ?token=<br/>/api/v1/projects/{id}/bridges/events"| BE
    BE -->|"HTTP + X-API-Key<br/>POST /v1/builder/run (NDJSON)<br/>POST /v1/scenarios/generate"| AG
    AG -->|"HTTP + X-API-Key<br/>POST /api/v1/internal/agent/scenario-generations"| BE
    BE -->|"SQL, LISTEN/NOTIFY"| DB
    MG -->|"alembic upgrade head"| DB
    AG -->|"HTTPS: chat + tool call"| OAI
    BE -->|"HTTPS: embedding, kiểm tra key"| OAI
    BE -->|HTTPS| EXT
    BR -->|"WebSocket + device token<br/>/api/v1/bridge/ws"| BE
    BR -->|"HTTP + device token<br/>/api/v1/bridge/pair, /catalog, /runs/.../trace"| BE
    BR -->|"WebSocket + token ký HMAC<br/>/v1/bridge/ws"| AG
    BR -->|"subprocess scenario_runner.py"| SR
    SR --> CA
    BR -->|"đọc map, blueprint, waypoint"| CA
```

## Ai gọi ai

| Bên gọi | Bên nhận | Giao thức | Đường dẫn | Xác thực | Mục đích |
|---|---|---|---|---|---|
| Trình duyệt | Frontend | HTTP | `/` | — | Tải giao diện |
| Trình duyệt | Backend | HTTP REST | `NEXT_PUBLIC_API_BASE_URL` + `/...` | JWT access token | Mọi thao tác dữ liệu |
| Trình duyệt | Backend | WebSocket | `/api/v1/projects/{project_id}/bridges/events?token=` | JWT trong query (trình duyệt không đặt được header cho WebSocket) | Sự kiện Start up: ghép Bridge, Bridge online/offline, tiến độ đồng bộ catalog |
| Backend | agent | HTTP, response NDJSON | `POST /v1/builder/run` | header `X-API-Key` = `AGENT_API_KEY` | Chạy một phiên sinh |
| Backend | agent | HTTP | `POST /v1/scenarios/generate` | `X-API-Key` | Sinh một kịch bản đơn lẻ |
| agent | Backend | HTTP | `POST /api/v1/internal/agent/scenario-generations` | `X-API-Key` | Lưu kịch bản đã kiểm tra, nhận `generation_id` |
| Bridge | Backend | WebSocket | `/api/v1/bridge/ws` | `Authorization: Bearer <device token>` | Heartbeat, `run.assign`, kết quả job, tiến độ đồng bộ catalog |
| Bridge | Backend | HTTP | `POST /api/v1/bridge/pair`, `POST /api/v1/bridge/catalog`, `POST /api/v1/bridge/runs/{run_id}/cases/{test_case_id}/trace`, `DELETE /api/v1/bridge/connections/{uid}` | Device token | Ghép, tải catalog, tải trace, hủy ghép |
| Bridge | agent | WebSocket | `/v1/bridge/ws` | `Authorization: Bearer <bridge_uid>.<expires>.<hmac>` | Nhận `validate.request`, trả `validate.result` |
| Bridge | ScenarioRunner | subprocess | `<runner_python> scenario_runner.py --openscenario ...` | — | Chạy kịch bản trên CARLA |

Ghi chú:

- Trình duyệt gọi thẳng Backend. Next.js không proxy API: [next.config.ts](../frontend/next.config.ts) không có `rewrites`.
- Frontend theo dõi phiên sinh và phiên chạy bằng polling HTTP, không qua WebSocket. Chu kỳ: `POLL_MS = 4000` trong [session-screens.tsx](../frontend/src/features/agent-sessions/session-screens.tsx), `POLL_MS = 3000` trong [run-store.ts](../frontend/src/features/simulator-runs/run-store.ts).
- Backend có các endpoint `GET /api/v1/internal/agent/catalog/snapshots/{id}/...` trong [internal_router.py](../backend/app/modules/catalog/internal_router.py). Code agent hiện tại không gọi các endpoint này. agent nhận catalog đầy đủ trong `selected_snapshots` của request.
- Không có `AGENT_API_KEY` thì Backend bỏ qua kiểm tra key nội bộ khi `APP_ENV` là `development` hoặc `test` (`require_agent` trong [internal_router.py](../backend/app/modules/catalog/internal_router.py)).

## Kết nối WebSocket của Bridge

Bridge nằm cạnh CARLA, thường sau NAT. Không thành phần nào gọi được vào Bridge. Bridge tự mở hai socket đi ra.

| Socket | Bridge mở tới | Nội dung | Nguồn |
|---|---|---|---|
| Socket chính | Backend `/api/v1/bridge/ws` | `bridge.welcome`, `bridge.heartbeat` / `bridge.heartbeat.ack`, `catalog.sync.progress`, `catalog.sync.done`, `run.assign`, `run.accepted`, `run.rejected`, `job.started`, `job.completed`, `job.failed`, `run.completed`, `ack`, `error` | [router.py](../backend/app/modules/bridge/router.py), [runs.py](../backend/app/modules/bridge/runs.py) |
| Socket kiểm tra | agent `/v1/bridge/ws` | `agent.welcome`, `validate.request`, `validate.result` (kèm `trace_gz_b64`) | [agent/app/bridges.py](../agent/app/bridges.py), [agent_link.py](../bridge/scenario_forge_bridge/agent_link.py) |

Trình tự mở socket kiểm tra:

1. Bridge mở socket chính tới Backend bằng device token.
2. Backend gửi `bridge.welcome`. Nếu `AGENT_BRIDGE_WS_URL` và `BRIDGE_AGENT_SECRET` đều có giá trị, `bridge.welcome` chứa trường `agent: {ws_url, token}` (`agent_link` trong [service.py](../backend/app/modules/bridge/service.py)).
3. Backend ký token dạng `<bridge_uid>.<expires>.<hmac-sha256>` bằng `BRIDGE_AGENT_SECRET`. Token hết hạn sau `AGENT_BRIDGE_TOKEN_TTL_HOURS` (mặc định 24 giờ).
4. Bridge mở socket tới `ws_url` với token đó.
5. agent kiểm tra token bằng cùng `BRIDGE_AGENT_SECRET` (`verify_bridge_token`). Token sai hoặc hết hạn: agent đóng socket với mã 1008.

Hệ quả:

- `BRIDGE_AGENT_SECRET` của Backend và của agent PHẢI giống nhau. Khác nhau thì agent từ chối mọi Bridge.
- `AGENT_BRIDGE_WS_URL` PHẢI là địa chỉ mà máy CARLA truy cập được. Đây không phải địa chỉ nội bộ Docker.
- Cổng 8100 của agent được publish ra host vì Bridge kết nối thẳng vào agent (comment trong [docker-compose.yml](../docker-compose.yml)).

## Luồng phiên sinh

```mermaid
sequenceDiagram
    autonumber
    actor U as Người dùng
    participant FE as Frontend
    participant BE as Backend
    participant DB as PostgreSQL
    participant AG as agent
    participant OAI as OpenAI API
    participant BR as Bridge
    participant CA as CARLA + SR

    U->>FE: Nhập mô tả, chọn map, ego, form
    FE->>BE: POST /api/v1/projects/{pid}/builder-sessions
    BE->>DB: Lưu BuilderSession (GENERATING)
    BE-->>FE: 202 Accepted
    Note over BE: asyncio task chạy trong tiến trình Backend
    BE->>DB: Đọc catalog snapshot của từng map, API key LLM, Bridge kiểm tra
    BE->>AG: POST /v1/builder/run (catalog, form, validator_bridge_uid, llm)
    AG->>OAI: Planner: đọc mô tả
    AG-->>BE: NDJSON event plan (số case)
    loop Mỗi họ kịch bản, mỗi case
        AG->>OAI: Composer: đề xuất kịch bản (tool call)
        AG->>AG: Kiểm tra hình học, vật lý, t_avail; render XOSC
        AG->>BR: validate.request (XOSC, timeout_s)
        BR->>CA: scenario_runner.py với ego không phản ứng
        CA-->>BR: Kết quả, trace
        BR-->>AG: validate.result (collision, collision_with, trace_gz_b64)
        AG->>BE: POST /api/v1/internal/agent/scenario-generations
        BE->>DB: Lưu ScenarioGeneration, trace kiểm tra (artifact)
        BE-->>AG: generation_id
        AG-->>BE: NDJSON event case_done (generation_id)
        BE->>DB: Tạo TestCase PENDING, artifact XOSC, audit
    end
    AG-->>BE: NDJSON event done
    BE->>DB: Kết thúc BuilderSession
    loop Mỗi 4 s khi phiên còn GENERATING
        FE->>BE: GET /builder-sessions/{id} (hoặc danh sách /builder-sessions)
    end
```

Quy tắc theo code:

- agent gửi event `heartbeat` khi không có event nào trong `HEARTBEAT_S = 15.0` giây ([agent/app/service.py](../agent/app/service.py)). Backend đọc stream với timeout `AGENT_TIMEOUT_SECONDS` (mặc định 600 s).
- Bước kiểm tra trên CARLA phụ thuộc `AGENT2_CARLA_VALIDATION`: `off` bỏ qua; `optional` bỏ qua khi không có kết quả (Bridge vắng, CARLA tắt); `required` thì case thất bại ([agent/app/config.py](../agent/app/config.py)).
- agent chờ Bridge tối đa `AGENT2_CARLA_VALIDATION_TIMEOUT_S` (mặc định 120 s) cộng `WAIT_MARGIN_S = 60` giây ([agent/app/bridges.py](../agent/app/bridges.py)).
- Bridge kiểm tra là Bridge của project. Project SHARED dùng máy CARLA mặc định (`project_bridge_uid` trong [service.py](../backend/app/modules/bridge/service.py)).
- Backend kiểm tra `generation_id` thuộc đúng người dùng và đúng snapshot trước khi tạo test case (`save_case` trong [builder/service.py](../backend/app/modules/builder/service.py)).
- Chi tiết bên trong agent: [06](06-agent-sinh-kich-ban.md). Vòng đời test case: [08](08-vong-doi-test-case.md).

## Luồng phiên chạy

```mermaid
sequenceDiagram
    autonumber
    actor U as Người dùng
    participant FE as Frontend
    participant BE as Backend
    participant DB as PostgreSQL
    participant BR as Bridge
    participant CA as CARLA + SR

    U->>FE: Chọn test case đã duyệt, chọn ADS
    FE->>BE: POST /api/v1/projects/{pid}/simulator-runs
    BE->>DB: Khóa test case, tạo TestSuiteRun + RunJob (QUEUED), audit
    BE-->>FE: 202 Accepted
    BE->>BR: run.assign (mọi test case, XOSC inline, timeout_s, ads)
    BR-->>BE: run.accepted
    loop Mỗi test case, nhóm theo map
        BR-->>BE: job.started
        BR->>CA: scenario_runner.py --openscenario (ADS điều khiển ego)
        CA-->>BR: Tiêu chí, va chạm, trace
        BR-->>BE: job.completed (metrics) hoặc job.failed
        BE->>DB: Lưu RunResult, phán quyết
        BR->>BE: POST /api/v1/bridge/runs/{run_id}/cases/{id}/trace (gzip)
        BE->>DB: Lưu trace thành artifact TRACE
    end
    BR-->>BE: run.completed
    loop Mỗi 3 s khi phiên còn chạy
        FE->>BE: GET /simulator-runs/{run_id}
    end
```

Quy tắc theo code ([runs.py](../backend/app/modules/bridge/runs.py)):

- Cơ sở dữ liệu là nguồn sự thật. Job ở trạng thái `QUEUED` tới khi Bridge trả `run.accepted`.
- `maintenance_loop` chạy mỗi `MAINTENANCE_SECONDS = 15` giây. Vòng này gửi lại `run.assign` chưa được nhận sau `RESEND_AFTER = 20` giây, đánh `FAILED` / `TIMEOUT` cho job `RUNNING` quá `BRIDGE_JOB_TIMEOUT_SECONDS + 60` giây, và gửi phiên chạy SHARED kế tiếp.
- Khi Bridge kết nối lại, Backend gửi lại mọi phiên chạy còn job chưa xong (`dispatch_pending`).
- Mọi message từ Bridge là idempotent: gửi lại cùng message không đổi kết quả.
- Phán quyết: Bridge biết tác nhân gây sự cố thì Bridge tự phán quyết. Bridge cũ hoặc XOSC cũ thì Backend phán quyết theo số va chạm của `CollisionTest` ([verdict.py](../backend/app/modules/bridge/verdict.py)). Chi tiết: [07](07-bridge-va-chay-kich-ban.md).

## Máy CARLA mặc định (SHARED) và CARLA của người dùng (OWN)

Mỗi project dùng một chế độ tại một thời điểm (`Project.runtime_mode`, enum `RuntimeMode`). Project chưa chọn được lọc như OWN (`effective` trong [scope.py](../backend/app/modules/runtime/scope.py)).

| Tiêu chí | SHARED: máy CARLA mặc định | OWN: CARLA của người dùng |
|---|---|---|
| Máy CARLA | Một máy của hệ thống, `bridges.is_shared = true` | Máy của người dùng |
| Đăng ký Bridge | Quản trị viên chạy `python -m app.register_shared_bridge`, Bridge dùng `scenario-forge-bridge login --token` | Người dùng ghép bằng mã 6 số, mã sống 10 phút (`PAIR_CODE_TTL`) |
| Ghép với project | Không ghép. Bridge phục vụ mọi project SHARED | Một project dùng một Bridge. Ghép Bridge khác thì thay Bridge cũ |
| Catalog | Snapshot `source = DEFAULT` do máy mặc định tải lên (`sync --shared`) | Snapshot của project (`WORKER`, `IMPORT`) |
| Phiên bản CARLA ghi vào test case | `SHARED_CARLA_VERSION` (mặc định `0.9.15`) | Phiên bản của snapshot |
| ADS | Chỉ ADS có `shared: True`. Hiện chỉ có `simple`. Mặc định `SHARED_DEFAULT_ADS = "simple"` | Người dùng PHẢI chọn ADS. Hiện chỉ có `simple` |
| Hàng đợi | Một hàng đợi chung cho mọi project. Máy chạy một phiên chạy tại một thời điểm, cũ nhất trước | Theo Bridge của project |
| Giới hạn | Tối đa `SHARED_RUN_MAX_CASES` (mặc định 10) test case mỗi phiên chạy; tối đa `SHARED_RUNS_PER_USER_PER_HOUR` (mặc định 5) phiên chạy mỗi người mỗi giờ | Không có giới hạn này |
| Lỗi khi thiếu máy | `Conflict`: "Hệ thống chưa có máy CARLA mặc định" | `NotFound` khi không có kết nối Bridge |

Nguồn: [runs_router.py](../backend/app/modules/bridge/runs_router.py) (`create_simulator_run`), [runtime/service.py](../backend/app/modules/runtime/service.py), [bridge/schemas.py](../backend/app/modules/bridge/schemas.py) (`ADS_OPTIONS`), [backend/app/shared/config.py](../backend/app/shared/config.py).

Máy CARLA mặc định có mẫu systemd trong [bridge/scripts/systemd/](../bridge/scripts/systemd/): `carla.service` chạy CARLA không cửa sổ ở cổng 2000, `scenario-forge-bridge.service` chạy `scenario-forge-bridge run --exit-when-carla-down 120`.

## Dữ liệu lưu ở đâu

| Dữ liệu | Nơi lưu | Nguồn |
|---|---|---|
| Người dùng, project, test case, phiên sinh, phiên chạy, audit | Bảng PostgreSQL | [models.py](../backend/app/shared/infrastructure/models.py) |
| File XOSC, trace, file tải lên | Bảng `artifacts`, cột `content` kiểu `LargeBinary` (bytea) | `Artifact` trong [models.py](../backend/app/shared/infrastructure/models.py) |
| Waypoint và OpenDRIVE của map | Bảng `carla_map_data`, cột `waypoints_gz`, `opendrive_gz` (gzip, bytea). Hai snapshot có cùng nội dung dùng chung một dòng | `CarlaMapData` trong [models.py](../backend/app/shared/infrastructure/models.py) |
| Vector tìm kiếm | Cột `Vector(768)` (pgvector). Migration tạo extension `vector` và `pg_trgm` | [models.py](../backend/app/shared/infrastructure/models.py), [0001_baseline.py](../backend/migrations/versions/0001_baseline.py), [0013_builder_session_search.py](../backend/migrations/versions/0013_builder_session_search.py) |
| Sự kiện giữa các tiến trình Backend | PostgreSQL `LISTEN/NOTIFY`, kênh `scenario_forge_hub` | [hub.py](../backend/app/modules/bridge/hub.py) |
| Socket Bridge đang mở, trạng thái đồng bộ catalog | Bộ nhớ tiến trình Backend (`BridgeHub`) | [hub.py](../backend/app/modules/bridge/hub.py) |
| Socket Bridge kiểm tra kịch bản | Bộ nhớ tiến trình agent (`BridgeRegistry`) | [agent/app/api.py](../agent/app/api.py) |
| Cấu hình Bridge | `config.json` trong thư mục cấu hình người dùng (Ubuntu: `~/.config/scenario-forge-bridge/`). Biến `SF_BRIDGE_CONFIG_DIR` đổi thư mục | [bridge/scenario_forge_bridge/config.py](../bridge/scenario_forge_bridge/config.py) |
| Volume dữ liệu PostgreSQL | Volume Docker `postgres_data` (production: `p065_postgres_data`) | [docker-compose.yml](../docker-compose.yml), [deploy.yml](../.github/workflows/deploy.yml) |

agent không truy cập cơ sở dữ liệu. agent chỉ lưu kịch bản qua Backend.

## Quyết định kiến trúc

Mỗi quyết định chỉ ghi khi code hoặc comment có căn cứ.

### Bridge tự mở kết nối đi ra

- Decision: Bridge mở WebSocket tới Backend và tới agent. Không thành phần nào gọi vào Bridge.
- Evidence: docstring [agent/app/bridges.py](../agent/app/bridges.py): "The Bridge sits next to CARLA behind NAT and cannot be called, so it opens this socket itself".
- Trade-off: máy CARLA không cần mở cổng. Đổi lại, Backend và agent PHẢI có địa chỉ mà máy CARLA truy cập được. Cổng 8100 của agent phải publish ra ngoài.

### Kiểm tra kịch bản đi thẳng agent ⇄ Bridge

- Decision: XOSC và kết quả kiểm tra đi qua socket riêng giữa agent và Bridge, không qua Backend.
- Evidence: docstring [agent/app/bridges.py](../agent/app/bridges.py): "XOSC and result then go agent2 ⇄ Bridge without the Backend"; comment trong `bridge_socket` của [router.py](../backend/app/modules/bridge/router.py).
- Trade-off: Bridge giữ hai socket. Backend và agent PHẢI chia sẻ `BRIDGE_AGENT_SECRET`.

### agent không truy cập cơ sở dữ liệu

- Decision: agent nhận catalog trong request và lưu kịch bản qua endpoint nội bộ của Backend.
- Evidence: comment service `agent` trong [docker-compose.yml](../docker-compose.yml) ("no database access"); `_ready` trong [agent/app/api.py](../agent/app/api.py) trả 503 `BACKEND_NOT_CONFIGURED` khi thiếu `BACKEND_URL`.
- Trade-off: agent không sinh được khi không có Backend. Mọi ghi dữ liệu đi qua Backend.

### Chỉ dùng PostgreSQL cho dữ liệu, file và sự kiện

- Decision: artifact lưu dạng bytea; sự kiện giữa các tiến trình Backend đi qua `LISTEN/NOTIFY`; vector dùng pgvector.
- Evidence: `Artifact.content` kiểu `LargeBinary`; docstring [hub.py](../backend/app/modules/bridge/hub.py) ("relays the message to the other processes over Postgres LISTEN/NOTIFY").
- Trade-off: payload NOTIFY phải nhỏ hơn 8000 byte. Message lớn hơn `MAX_NOTIFY_BYTES = 7900` chỉ đến socket trong tiến trình hiện tại ([hub.py](../backend/app/modules/bridge/hub.py)).
- INFERENCE: file lưu trong bảng làm cơ sở dữ liệu lớn dần theo số XOSC và trace. Backup cơ sở dữ liệu gồm cả file.

### Cơ sở dữ liệu là nguồn sự thật của phiên chạy

- Decision: Backend gửi lại `run.assign` cho tới khi nhận `run.accepted`. Mọi message của Bridge là idempotent.
- Evidence: docstring [runs.py](../backend/app/modules/bridge/runs.py).
- Trade-off: Bridge có thể nhận một `run.assign` nhiều lần. Bridge khởi động lại không còn trạng thái thì chạy lại các test case chưa có kết quả (`dispatch_pending`).

### Phiên sinh chạy trong tiến trình Backend

- Decision: Backend chạy phiên sinh bằng `asyncio.create_task`, không qua hàng đợi.
- Evidence: `start_run` trong [builder/service.py](../backend/app/modules/builder/service.py); comment trong `lifespan` của [main.py](../backend/app/main.py): "sessions left GENERATING by a previous process can never finish".
- Trade-off: khởi động lại Backend làm hỏng phiên sinh đang chạy. Khi khởi động, `fail_interrupted_sessions` đánh lỗi các phiên này.

### agent chạy một worker

- Decision: agent chạy uvicorn `--workers 1`.
- Evidence: [agent/Dockerfile](../agent/Dockerfile); comment trong [agent/app/api.py](../agent/app/api.py): "one uvicorn worker holds them all".
- Trade-off: mọi socket Bridge nằm trong một tiến trình. INFERENCE: không tăng số worker agent được nếu không đổi `BridgeRegistry`.

### URL API đóng vào image Frontend

- Decision: `NEXT_PUBLIC_API_BASE_URL` là build arg của image Frontend. Trình duyệt gọi thẳng URL này.
- Evidence: [frontend/Dockerfile](../frontend/Dockerfile) (stage `builder`), [docker-compose.yml](../docker-compose.yml).
- Trade-off: đổi URL API thì PHẢI build lại image Frontend. Backend PHẢI liệt kê origin của Frontend trong `CORS_ORIGINS`.

## UNKNOWN

- UNKNOWN: cấu hình reverse proxy và TLS production. `.env.example` ghi "VPS behind Caddy" và các domain `api.c4-app-065.io.vn`, `bridge.c4-app-065.io.vn`. Repo không có file cấu hình Caddy.
- UNKNOWN: cách `bridge.c4-app-065.io.vn` chuyển tới cổng 8100 của agent.
- UNKNOWN: số tiến trình Backend chạy trong production. `start.sh` chạy uvicorn không có `--workers`.

Vận hành, biến môi trường và deploy: [09](09-van-hanh.md).
