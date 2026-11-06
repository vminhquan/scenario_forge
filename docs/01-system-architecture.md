# 01 — Kiến trúc hệ thống

Phạm vi: [00](00-scope-flow-b.md). Docker: [09](09-docker-deployment.md). Deploy production: [17](17-deploy-vps.md).

## 1. Thành phần

| Thành phần | Thư mục | Công nghệ | Chạy ở | Cổng |
|---|---|---|---|---|
| `frontend` | `frontend/` | Next.js 16 (`output: standalone`) | Compose | 3000 |
| `backend` | `backend/app` (module trong `app/modules/*`) | FastAPI, SQLAlchemy async | Compose | 8000 |
| `migrate` | `backend/migrations` | Alembic (`alembic upgrade head`), chạy một lần rồi thoát | Compose | — |
| `agent` | `agent/app` | FastAPI + LangGraph, OpenAI | Compose | 8100 |
| `postgres` | — | `pgvector/pgvector:pg17` (profile `local-db`) | Compose | 5432 |
| Bridge | `bridge/` | CLI Python `scenario-forge-bridge` | Máy có CARLA, **ngoài** Compose | — (chỉ kết nối ra) |
| CARLA + ScenarioRunner | — | CARLA 0.9.15 / 0.9.16 | Máy có CARLA | 2000 |

Không có MinIO, Redis, Celery hay service worker. Artifact (`.xosc`, trace…) lưu dạng bytes trong bảng `artifacts` của Postgres (`artifacts.content`, `LargeBinary`); tải qua `GET /projects/{pid}/artifacts/{id}/download`.

## 2. Sơ đồ

```mermaid
flowchart LR
    U([Trình duyệt]) -->|HTTP + JWT<br/>NEXT_PUBLIC_API_BASE_URL| B
    U --> F[frontend :3000]
    B[backend :8000] -->|HTTP, X-API-Key<br/>/v1/builder/run, /v1/scenarios/generate| A[agent :8100]
    A -->|HTTP, X-API-Key<br/>/api/v1/catalog/*, /scenario-generations| B
    B --- P[(Postgres + pgvector)]
    BR[Bridge<br/>máy CARLA] -->|WS /api/v1/bridge/ws<br/>+ HTTP /api/v1/bridge/*| B
    BR -->|WS /v1/bridge/ws<br/>token ký bằng BRIDGE_AGENT_SECRET| A
    BR --> C[CARLA + ScenarioRunner]
```

- Trình duyệt gọi thẳng Backend theo `NEXT_PUBLIC_API_BASE_URL` (giá trị đóng vào image lúc build). Next.js không proxy API.
- Agent không truy cập DB. Nó đọc catalog qua endpoint nội bộ `/api/v1/catalog/snapshots/{id}/…` và lưu kết quả qua `POST /api/v1/scenario-generations` (cả hai yêu cầu `AGENT_API_KEY`).
- Bridge không mở cổng: nó chủ động kết nối tới Backend và Agent.

## 3. Backend

Router dùng chung (prefix `/api/v1`): `identity` (auth), `project`, `bridge` (public, cho thiết bị), `catalog` nội bộ (cho Agent), `llm` (`/me/llm`).

Router theo project (`/api/v1/projects/{project_id}/…`): `testcase`, `decisions`, `search`, `testsuite`, `execution`, `storage`, `audit`, `dashboard`, `catalog`, `generation`, `odd`, `report`, `builder`, `bridge`, `simulator-runs`, `runtime`.

Tiến trình nền (trong `lifespan` của `app/main.py`):

| Tác vụ | Việc |
|---|---|
| `fail_interrupted_sessions` | Phiên Builder còn `GENERATING` từ tiến trình trước → đánh lỗi |
| `refresh_search_documents` + `embedding_loop` | Cập nhật văn bản tìm kiếm và embedding |
| `hub.start` | Giữ socket Bridge và socket sự kiện trang; relay giữa các tiến trình backend bằng Postgres `LISTEN/NOTIFY` (kênh `scenario_forge_hub`) |
| `maintenance_loop` | Gửi lại `run.assign` chưa được nhận, đánh job quá hạn, phát run SHARED kế tiếp |

Health: `GET /health/live`, `GET /health/ready`.

## 4. Agent

Endpoint: `POST /v1/builder/run` (một phiên Builder, stream), `POST /v1/scenarios/generate` (một kịch bản), `WS /v1/bridge/ws`, `GET /health`.

```mermaid
flowchart LR
    S([prompt]) --> PL[planner<br/>viết case_plan]
    PL --> L[llm]
    L <--> T[tools<br/>đọc lane graph / catalog]
    L -->|submit_scenario| X[build_xosc<br/>kiểm tra + chạy thử CARLA]
    X -->|có lỗi| L
    X -->|hợp lệ| SV[save<br/>ghi qua Backend]
```

- Planner (`app/llm/planner.py`) viết `target_count` case plan một lần; graph (`app/graph.py`, `planned_case_v3`) dựng từng case.
- `build_xosc`: kiểm tra hình học, vật lý, plan; rồi gửi `validate.request` tới Bridge của project, ego vô tri phải va chạm. `AGENT2_CARLA_VALIDATION` = `off` / `optional` / `required`.
- Key/model: key cá nhân của user nếu có, không thì key hệ thống ([23](23-user-llm-key.md)).

Chi tiết: [19](19-agent-sinh-kich-ban.md).

## 5. Bridge

| Lệnh | Việc |
|---|---|
| `pair <mã 6 số>` | Ghép máy với project bằng OTP (sống 10 phút, dùng 1 lần) → nhận device token |
| `login --token … --server …` | Dùng token có sẵn (máy CARLA mặc định) |
| `setup-runner` | Tạo Python riêng + ScenarioRunner theo bản CARLA |
| `run` | Giữ WS tới Backend, heartbeat, nhận `run.assign`, chạy ScenarioRunner |
| `sync` (`--shared`) | Đồng bộ catalog CARLA lên Backend (`POST /api/v1/bridge/catalog`) |
| `status`, `check-carla`, `unpair`, `config` | Tiện ích |

Khi Bridge nối WS, Backend gửi `bridge.welcome`; nếu cấu hình `AGENT_BRIDGE_WS_URL` + `BRIDGE_AGENT_SECRET`, welcome có `agent: {ws_url, token}` để Bridge mở kênh riêng tới Agent.

Cài đặt: [bridge/README.md](../bridge/README.md). Giao thức chạy: [21](21-simulator-runner-bridge.md).

## 6. Hai chế độ runtime

| | `SHARED` | `OWN` |
|---|---|---|
| CARLA | Máy mặc định của hệ thống (`bridges.is_shared = true`) | Máy của người dùng |
| Đăng ký | Admin hệ thống: `python -m app.register_shared_bridge` | Người dùng pair OTP |
| Catalog | Snapshot `DEFAULT` (`sync --shared`) | Snapshot của project |
| ADS | Luôn `simple` | Chọn (hiện chỉ `simple`) |
| Giới hạn | `SHARED_RUN_MAX_CASES` (10), `SHARED_RUNS_PER_USER_PER_HOUR` (5), FIFO toàn cục | — |

Chi tiết: [22](22-shared-runtime.md).

## 7. Luồng dữ liệu chính

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant BE as Backend
    participant AG as Agent
    participant BR as Bridge
    FE->>BE: Builder: mô tả + map + ego
    BE->>AG: POST /v1/builder/run
    AG->>BE: đọc catalog (internal)
    AG->>BR: validate.request (XOSC)
    BR-->>AG: validate.result (+ trace)
    AG->>BE: POST /scenario-generations
    BE-->>FE: test case PENDING
    FE->>BE: Phê duyệt → thêm vào suite → POST /simulator-runs
    BE->>BR: run.assign (khoá test case)
    BR-->>BE: job.started / job.completed / run.completed
    BR->>BE: POST trace
    BE-->>FE: Pass / Fail / Error, Replay
```

## 8. Quy tắc

- Mọi thay đổi dữ liệu đi qua Backend (RBAC + audit).
- Test case không version, khoá khi vào phiên chạy ([20](20-kich-ban-khong-version.md)).
- Lỗi hạ tầng (CARLA tắt, timeout, lệch hash XOSC) tách khỏi lỗi kịch bản.
