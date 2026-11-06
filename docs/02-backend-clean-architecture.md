# 02 — Backend FastAPI

Backend là một app FastAPI ở `backend/app`. Chia theo module nghiệp vụ (`app/modules/<module>`), dùng chung `app/shared`. Không có MinIO, Redis, worker riêng: mọi dữ liệu và artifact (XOSC, trace) nằm trong PostgreSQL.

## Cấu trúc thư mục

```text
backend/
├── app/
│   ├── main.py                    # tạo FastAPI app, middleware, error handler, đăng ký router
│   ├── seed.py                    # bootstrap dữ liệu dev (chạy tay)
│   ├── seed_test_suite.py         # mock test case APPROVED cho Test Suite (dev)
│   ├── register_shared_bridge.py  # đăng ký máy CARLA mặc định (docs/22)
│   ├── modules/<module>/          # router.py, schemas.py, service.py (tùy module)
│   └── shared/
│       ├── config.py              # Settings (pydantic-settings, đọc .env)
│       ├── domain/                # errors.py, policies.py (RBAC, rule trạng thái), text.py
│       ├── application/           # rỗng
│       └── infrastructure/        # db.py, models.py (toàn bộ ORM), audit.py, security.py, mailer.py, http.py
├── migrations/                    # Alembic: versions/0001_baseline … 0017_user_llm_credentials
├── tests/unit/
├── alembic.ini, start.sh, Dockerfile, requirements.txt, pyproject.toml
```

## Module

| Module | Prefix (sau `/api/v1`) | Trách nhiệm |
|---|---|---|
| `identity` | `/auth/*` | Đăng ký (mã 6 số qua email), đăng nhập, Google sign-in, refresh, đổi/quên mật khẩu, `/auth/me`. `dependencies.py`: `current_user`, `current_principal`, `require(permission)`. |
| `project` | `/projects` | CRUD project, rời project, thành viên, role, responsibility. |
| `llm` | `/me/llm` | OpenAI key và model riêng của người dùng, mã hóa Fernet ([23](23-user-llm-key.md)). |
| `testcase` | `/test-cases`, `/test-case-decisions` | Test case phẳng, sửa tại chỗ, duyệt/từ chối/undo, discard/restore, lock, XOSC, validation trace ([20](20-kich-ban-khong-version.md)). |
| `testsuite` | `/test-suites`, `/suite-runs` | Suite, item, reorder, export, tạo run, xem run/job. Logic nằm trong router (không có `service.py`). |
| `execution` | `/run-jobs`, `/run-results` | Đọc job/result, hủy job. |
| `bridge` | `/bridges`, `/simulator-runs`; public `/bridge/*` | Pair OTP, sync catalog, socket Bridge, giao run, nhận kết quả/trace, chấm verdict theo CollisionTest ([21](21-simulator-runner-bridge.md)). `hub.py`: relay WebSocket giữa các process qua Postgres `LISTEN/NOTIFY`. |
| `runtime` | `/runtime` | Chế độ `SHARED`/`OWN`, lọc dữ liệu theo chế độ (`scope.py`) ([22](22-shared-runtime.md)). |
| `catalog` | `/carla-catalog`; `/internal/agent/*` | Snapshot CARLA (catalog.v1/v2), import/upload, metadata options, lanes. `internal_router` trả tool cho agent2, xác thực `X-API-Key`. |
| `generation` | `/scenario-generations` | Gọi agent2 sinh/refine kịch bản (`agent_client.py`), map kết quả sang 5 trường test case. |
| `builder` | `/builder-sessions` | Phiên Test Case Builder: agent2 chạy cả phiên nền, mỗi `case_done` lưu thành test case `PENDING` ([19](19-agent-sinh-kich-ban.md)). |
| `odd` | `/odd-profile` | Khai báo ODD, kiểm tra ODD so với CARLA, planner chia N case theo ODD. |
| `search` | `/rag-search` | Tìm kiếm thư viện: pgvector + keyword. Vòng nền embedding cho case `APPROVED` ([13](13-rag-search-filter.md)). |
| `report` | `/reports/generation` | Báo cáo sinh kịch bản: tỷ lệ hợp lệ, lý do lỗi, coverage ODD, chi phí LLM. |
| `dashboard` | `/dashboard/summary` | Đếm việc cần làm của người dùng. |
| `storage` | `/artifacts/{id}/download` | Tải artifact. Nội dung đọc từ cột `artifacts.content` trong Postgres. |
| `audit` | `/audit-logs` | Đọc audit log. Ghi log qua `shared/infrastructure/audit.py`. |

`modules/review/` chỉ là thư mục rỗng, không có code.

## Đăng ký router (`main.py`)

| Nhóm | Router | Prefix |
|---|---|---|
| Ngoài project | `auth`, `project`, `bridge_public`, `catalog_internal`, `llm` | `/api/v1` |
| Trong project | `testcase`, `decisions`, `rag_search`, `testsuite`, `suite_runs`, `execution`, `storage`, `audit`, `dashboard`, `catalog`, `generation`, `odd`, `report`, `builder`, `bridge`, `simulator_runs`, `runtime` | `/api/v1/projects/{project_id}` + `Depends(project_path_param)` |

Ngoài ra: `/health/live`, `/health/ready` (không prefix).

`lifespan` khi khởi động:

1. `fail_interrupted_sessions()` — phiên Builder còn `GENERATING` của process cũ chuyển lỗi.
2. `refresh_search_documents()` — cập nhật text tìm kiếm.
3. `hub.start()` + task `maintenance_loop` (Simulator Runner) + task `embedding_loop`.

## Layering thực tế

Không có tách `domain/application/infrastructure` trong từng module. Mỗi module phẳng:

| File | Vai trò |
|---|---|
| `router.py` | HTTP: parse request, `Depends(require(...))`, `Depends(get_session)`. Nhiều router query SQLAlchemy trực tiếp. |
| `schemas.py` | Pydantic request/response. |
| `service.py` và file khác | Logic nghiệp vụ, truy vấn DB. Một số file là hàm thuần không I/O: `generation/mapping.py`, `odd/planner.py`, `report/service.py`, `bridge/verdict.py`. |

Phần dùng chung:

| Vị trí | Nội dung |
|---|---|
| `shared/domain/errors.py` | `DomainError` và lớp con (`NotFound` 404, `Unauthorized` 401, `Forbidden` 403, `Conflict` 409, `ValidationFailed` 422, `TooManyRequests` 429, `MailUnavailable`/`StorageUnavailable`/`AgentUnavailable` 503, `GenerationRejected` 422, `CatalogUnavailable` 409). |
| `shared/domain/policies.py` | Bảng quyền theo role/responsibility, `ensure_can_decide`, `ensure_editable`, `ensure_suite_eligible`… ([06](06-auth-rbac-approval.md)). |
| `shared/infrastructure/models.py` | Toàn bộ ORM model và enum, một `Base` ([04](04-database-design.md)). |
| `shared/infrastructure/db.py` | Async engine (`asyncpg`), `SessionFactory`, `get_session`. |
| `shared/infrastructure/security.py` | Hash mật khẩu, JWT access token, refresh token (lưu hash). |

## Quy tắc phụ thuộc

- Module được import `shared/*` và `identity.dependencies`.
- Module có import lẫn nhau khi cần (ví dụ `bridge` gọi `catalog`, `runtime`, `testcase`, `execution`; `builder` gọi `generation`, `llm`, `testcase`). Không có quy tắc cấm.
- `shared/domain/policies.py` import enum từ `shared/infrastructure/models.py`. Domain chưa độc lập khỏi ORM.
- Router, service không `raise HTTPException` cho lỗi nghiệp vụ; dùng `DomainError`.
- `generation/agent_client.py` có `AgentPort` (Protocol) cho agent2.

## Lỗi và request id

- `DomainError` → JSON `{"error": {"code", "message", "details", "request_id"}}` với `status_code` của lớp lỗi.
- `IntegrityError` → 409 `CONFLICT`.
- Middleware gán `X-Request-ID` (lấy từ header, cắt 64 ký tự, hoặc sinh mới), trả lại trong response, dùng cho audit.

## Xác thực

| Bên gọi | Cách |
|---|---|
| Người dùng (REST) | `Authorization: Bearer <access JWT>`. Quyền đọc lại từ DB mỗi request. Project lấy từ path, nếu không có thì từ token. |
| Trình duyệt (WebSocket `/projects/{pid}/bridges/events`) | `?token=<access JWT>`. |
| Bridge | `Authorization: Bearer <device token>`. |
| agent2 → `/internal/agent/*` | `X-API-Key` = `AGENT_API_KEY` (bỏ qua ở `development`/`test` nếu chưa đặt). |

## Cấu hình (`shared/config.py`)

Đọc từ biến môi trường và `.env`. Nhóm chính:

| Nhóm | Biến |
|---|---|
| Chung | `APP_ENV`, `API_PREFIX` (`/api/v1`), `DATABASE_URL`, `CORS_ORIGINS` |
| Auth | `JWT_SECRET`, `JWT_ACCESS_TTL_MINUTES` (15), `JWT_REFRESH_TTL_DAYS` (7), `GOOGLE_CLIENT_ID`, `RESEND_API_KEY`, `MAIL_FROM` |
| agent2 | `AGENT_SERVICE_URL`, `AGENT_API_KEY`, `AGENT_TIMEOUT_SECONDS`, `AGENT_BRIDGE_WS_URL`, `BRIDGE_AGENT_SECRET`, `AGENT2_MODEL_NAME` |
| LLM/RAG | `OPENAI_API_KEY`, `SYSTEM_LLM_ENABLED`, `LLM_KEY_ENCRYPTION_SECRET`, `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIM` (bắt buộc 768) |
| Run | `BRIDGE_JOB_TIMEOUT_SECONDS`, `SHARED_RUN_MAX_CASES`, `SHARED_RUNS_PER_USER_PER_HOUR`, `MAX_TRACE_BYTES` |
| Giới hạn | `MAX_XOSC_SIZE_BYTES`, `MAX_CATALOG_UPLOAD_BYTES` |

- `DATABASE_URL` dạng `postgres://`/`postgresql://` tự đổi sang `postgresql+asyncpg://`.
- Ngoài `development`/`test`: `JWT_SECRET` và `WORKER_SERVICE_TOKEN` không được để giá trị mặc định. `WORKER_SERVICE_TOKEN` chỉ còn được kiểm ở đây, không module nào dùng.

## Migration

- Alembic, `migrations/env.py` dùng `Base.metadata`, URL bỏ `+asyncpg`.
- Chuỗi hiện tại: `0001_baseline` → `0017_user_llm_credentials`.
- `migrations/legacy/` giữ chuỗi cũ 0001–0007, không còn load. `legacy_bridge.py` chuyển DB đang ở `0006`/`0007` cũ sang `0001_baseline`; DB ở 0001–0005 cũ bị từ chối.
- Chạy: `alembic upgrade head`. `start.sh` tự chạy khi `RUN_MIGRATIONS=1`, sau đó `uvicorn app.main:app` cổng `${PORT:-8000}`.

## Test

`backend/tests/unit/` (pytest, `asyncio_mode = auto`): policies, bridge, builder, catalog/generation, email codes, report, library search, ODD planner, runtime scope, LLM key, validation trace, agent tools. Xem [10](10-testing-and-acceptance.md).
