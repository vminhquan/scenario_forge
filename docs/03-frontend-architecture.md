# 03 — Frontend Next.js

Frontend ở `frontend/`, Next.js 16.3.6 (App Router), React 19.2.8, Tailwind CSS 4, `motion` cho landing page. Không có TanStack Query, React Hook Form, Zod.

> `frontend/AGENTS.md`: bản Next.js này có breaking change so với tài liệu cũ. Đọc `node_modules/next/dist/docs/` trước khi sửa code.

Frontend không quyết định quyền. UI chỉ ẩn/hiện theo `permissions` Backend trả; Backend luôn kiểm lại ([06](06-auth-rbac-approval.md)).

## Cấu trúc thư mục

```text
frontend/src/
├── app/                  # route (page.tsx mỏng, chỉ render screen trong features/)
├── features/             # màn hình và store theo nghiệp vụ
├── lib/api.ts            # type API + client fetch (`api.*`)
├── lib/zip.ts
└── shared/
    ├── auth/session-context.tsx   # SessionProvider, useSession, can()
    └── ui/               # app-shell, project-route-guard, components, filters, modal, toast, icons, project-path
```

## Route

| Route | Screen | Ghi chú |
|---|---|---|
| `/` | — | Chưa đăng nhập → `/landing-page`. Đã đăng nhập → `/projects/{id}/dashboard` của project đang chọn, hoặc `/projects`. |
| `/landing-page` | `features/landing` `LandingPage` | Trang giới thiệu công khai. |
| `/login`, `/register` | `console/auth-screen` `AuthScreen` | Nhóm `(public)`. Có Google sign-in. |
| `/forgot-password` | `ForgotPasswordScreen` | Nhận `?email=`. |
| `/projects` | `projects/project-screens` `ProjectsScreen` | Danh sách project. |
| `/projects/{pid}` | — | Redirect → `/dashboard`. |
| `/projects/{pid}/start-up` | `startup/startup-screen` | Chọn runtime `SHARED`/`OWN`, pair Bridge OTP, sync catalog ([21](21-simulator-runner-bridge.md), [22](22-shared-runtime.md)). |
| `/projects/{pid}/dashboard` | `console/dashboard` `DashboardScreen` | Tổng quan. |
| `/projects/{pid}/test-case-builder` | `agent-sessions` `AgentSessionListScreen` | Danh sách phiên Builder. |
| `/projects/{pid}/test-case-builder/create` | `AgentSessionCreateScreen` | Tạo phiên ([19](19-agent-sinh-kich-ban.md)). |
| `/projects/{pid}/test-case-builder/{id}` | `AgentSessionDetailScreen` | Kết quả phiên, duyệt. Poll 4 s khi phiên còn chạy. |
| `/projects/{pid}/test-cases` | — | Redirect → `/test-suite`. |
| `/projects/{pid}/test-cases/{id}` | `console/screens` `TestCaseDetailScreen` | Chi tiết test case. |
| `/projects/{pid}/test-cases/{id}/versions/{vid}` | — | Redirect → chi tiết case. Không còn version ([20](20-kich-ban-khong-version.md)). |
| `/projects/{pid}/test-suite` | `test-suite` `ApprovedTestSuiteScreen` | Thư viện case `APPROVED` và suite. |
| `/projects/{pid}/simulator-runs` | `simulator-runs` `SimRunListScreen` | Danh sách run. |
| `/projects/{pid}/simulator-runs/{id}` | `SimRunDetailScreen` | Chi tiết run. Poll 3 s khi run chưa xong. |
| `/projects/{pid}/simulator-runs/{id}/cases/{caseId}` | `SimRunCaseScreen` | Kết quả một case, replay (`run-replay.tsx`). |
| `/projects/{pid}/users` | `projects/project-screens` `ProjectUsersScreen` | Thành viên, role, responsibility ([16](16-phan-quyen-va-man-hinh.md)). |

Layout:

- `app/layout.tsx`: `SessionProvider` + `Toaster`, `lang="vi"`.
- `(protected)/layout.tsx`: `ProtectedShell` (thanh điều hướng). Chưa có session → `/login`.
- `(protected)/projects/[projectId]/layout.tsx`: `ProjectRouteGuard`. Project trên URL khác project đang chọn → gọi `selectProject`. Không phải thành viên → `/projects`.

Menu trong project (`shared/ui/app-shell.tsx`): Start up, Tổng quan, Test Case Builder, Test Suite, Simulator Runner (quyền `testcase:read`), Phân quyền (`member:read`). Nút Cài đặt AI mở `llm-settings-dialog` ([23](23-user-llm-key.md)).

## features/

| Thư mục | Nội dung |
|---|---|
| `account` | Dialog tài khoản. |
| `agent-sessions` | Builder: form tạo phiên (`composer`), chọn map/ego/option (`map-options`), các screen. |
| `console` | Auth screen, Google button, dashboard, chi tiết test case, metadata fields, XOSC preview. |
| `generation` | Chọn nguồn catalog, import catalog, scene preview. |
| `landing` | Landing page (Hero, Pipeline, DemoRun, DemoTabs, Metrics, Team, Cta), `landing.css`. |
| `llm-settings` | Store, dialog, thông báo thiếu key. |
| `projects` | Danh sách project, thành viên, menu thao tác project. |
| `simulator-runs` | Screen run, replay, `run-store.ts`. |
| `startup` | Start up screen, `bridge-store`, `runtime-store`, `project-events`. |
| `test-suite` | Test Suite screen. |

## Gọi API

- `lib/api.ts`: `API_BASE = NEXT_PUBLIC_API_BASE_URL` (mặc định `http://localhost:8000/api/v1`). Gọi thẳng Backend từ trình duyệt, không proxy qua Next.js.
- `request()` gắn `Authorization: Bearer <access_token>`, parse lỗi `{"error": {code, message}}` thành `ApiError(message, status, code)`.
- Path thuộc project (`/test-cases`, `/test-suites`, `/simulator-runs`, `/bridges`, …) tự thêm `/projects/{pid}`; `pid` lấy từ URL trang, nếu không có thì từ JWT. Runtime gọi thẳng `/projects/{pid}/runtime`.
- WebSocket: một socket mỗi project `/projects/{pid}/bridges/events?token=…` (`startup/project-events.ts`), dùng chung cho sự kiện Bridge, `runtime.changed`, `shared.status`. Tự reconnect.

## State

- Không có thư viện state. Màn hình load dữ liệu bằng `useEffect` + `api.*`.
- Store dạng hook + cache cấp module: `llm-store`, `bridge-store`, `runtime-store`, `run-store`.
- Realtime: WebSocket project cho Start up; polling cho Builder (4 s) và Simulator Runner (3 s).

## Xác thực trên web

| Mục | Cách làm |
|---|---|
| Lưu session | `localStorage["scenario-forge.session"]`: access token, refresh token, user, projects, active project. |
| Access token | JWT 15 phút. Gần hết hạn → `api.refresh` (khi load trang, khi focus, theo timer). |
| Refresh token | Gửi trong body, rotate mỗi lần refresh. Tab khác đã refresh thì dùng session mới từ `localStorage`. |
| Nhiều tab | Nghe sự kiện `storage` để đồng bộ. |
| Chọn project | `POST /auth/select-project` → token mới chứa `project_id`. |
| Quyền | `can(permission)` đọc `active_project.permissions` do Backend trả. |

Refresh token đang nằm trong `localStorage`, không phải cookie HttpOnly.

## Build

- `next.config.ts`: `output: "standalone"`, header `Referrer-Policy` (cho Google sign-in).
- `Dockerfile` nhận `ARG NEXT_PUBLIC_API_BASE_URL` lúc build. Triển khai xem [09](09-docker-deployment.md).
- `public/bridge/`: script cài Bridge (`install.sh`, `install.ps1`) và file wheel. `public/landing/`: font, logo, media của landing page.
